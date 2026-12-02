"""企业微信自建应用适配器（HTTP 回调模式）

覆盖：
- 回调 URL 校验（GET echostr 验签 + AES-CBC 解密）
- 入站消息验签、解密、XML 解析（P0 只处理文本消息）
- 主动发送文本（避免被动回复 5 秒时限）
- access_token 缓存与错误分类
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
import xml.etree.ElementTree as ET

import httpx
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.channels.base import (
    ChannelAdapter,
    ChannelNotReadyError,
    DeliveryRejectedError,
    InboundMessage,
    OutboundMessage,
    RateLimitedError,
    SendResult,
    TransientError,
    WebhookRequest,
    WebhookResponse,
    WebhookVerificationError,
)

API_BASE = "https://qyapi.weixin.qq.com"
REQUEST_TIMEOUT = 10


def _xml_text(root: ET.Element, tag: str) -> str:
    node = root.find(tag)
    return (node.text or "").strip() if node is not None and node.text else ""


class WeComAdapter(ChannelAdapter):
    channel = "wecom"
    display_name = "企业微信"
    mode = "webhook"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._token: str | None = None
        self._token_expires: float = 0.0

    # ---------------------------------------------------------------- 配置

    def required_keys(self) -> list[str]:
        return ["corp_id", "agent_id", "secret", "token", "encoding_aes_key"]

    def _value(self, key: str) -> str:
        return str(self.config.get(key) or "").strip()

    # ---------------------------------------------------------------- 加解密

    def _aes_key(self) -> bytes:
        raw = self._value("encoding_aes_key")
        if not raw:
            raise ChannelNotReadyError("未配置 EncodingAESKey")
        try:
            key = base64.b64decode(raw + "=")
        except Exception as e:  # noqa: BLE001
            raise ChannelNotReadyError("EncodingAESKey 格式错误") from e
        if len(key) != 32:
            raise ChannelNotReadyError("EncodingAESKey 长度错误（应为 43 位）")
        return key

    def _decrypt(self, encrypted: str) -> str:
        key = self._aes_key()
        try:
            data = base64.b64decode(encrypted)
            decryptor = Cipher(algorithms.AES(key), modes.CBC(key[:16])).decryptor()
            padded = decryptor.update(data) + decryptor.finalize()
        except Exception as e:  # noqa: BLE001
            raise WebhookVerificationError("回调内容解密失败") from e

        if not padded:
            raise WebhookVerificationError("回调内容为空")
        pad = padded[-1]
        content = padded[:-pad] if 1 <= pad <= 32 else padded
        if len(content) < 20:
            raise WebhookVerificationError("回调内容长度异常")

        msg_len = int.from_bytes(content[16:20], "big")
        body = content[20:20 + msg_len]
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError as e:
            raise WebhookVerificationError("回调内容编码异常") from e

    def _verify_signature(self, query: dict[str, str], encrypt: str) -> bool:
        token = self._value("token")
        if not token:
            raise ChannelNotReadyError("未配置回调 Token")
        signature = query.get("msg_signature") or query.get("signature") or ""
        timestamp = query.get("timestamp") or ""
        nonce = query.get("nonce") or ""
        if not signature:
            return False
        expected = hashlib.sha1(
            "".join(sorted([token, timestamp, nonce, encrypt])).encode("utf-8")
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    # ---------------------------------------------------------------- 入站

    async def verify_webhook(self, request: WebhookRequest) -> WebhookResponse | None:
        """GET 回调 URL 校验：验证签名并解密 echostr 后原样返回。"""
        if request.method.upper() != "GET":
            return None
        echostr = request.query.get("echostr") or ""
        if not echostr:
            return None
        if not self._verify_signature(request.query, echostr):
            return WebhookResponse(403, "invalid signature")
        try:
            plain = self._decrypt(echostr)
        except WebhookVerificationError:
            return WebhookResponse(403, "decrypt failed")
        return WebhookResponse(200, plain)

    async def parse_inbound(self, request: WebhookRequest) -> list[InboundMessage]:
        if request.method.upper() != "POST":
            return []
        try:
            outer = ET.fromstring((request.body or b"").decode("utf-8"))
        except (ET.ParseError, UnicodeDecodeError):
            return []

        encrypt = _xml_text(outer, "Encrypt")
        if not encrypt:
            return []
        if not self._verify_signature(request.query, encrypt):
            raise WebhookVerificationError("签名校验失败")

        plain = self._decrypt(encrypt)
        try:
            message = ET.fromstring(plain)
        except ET.ParseError as e:
            raise WebhookVerificationError("消息体解析失败") from e

        # P0 只处理文本消息；图片/语音/事件等直接忽略（返回空表示已确认收到）
        if _xml_text(message, "MsgType") != "text":
            return []

        sender = _xml_text(message, "FromUserName")
        content = _xml_text(message, "Content")
        if not sender or not content:
            return []

        msg_id = _xml_text(message, "MsgId")
        try:
            timestamp = int(_xml_text(message, "CreateTime") or 0)
        except ValueError:
            timestamp = 0
        if not msg_id:
            msg_id = hashlib.sha256(
                f"wecom:{self.account_id}:{sender}:{timestamp}:{content}".encode("utf-8")
            ).hexdigest()[:32]

        return [
            InboundMessage(
                channel=self.channel,
                account_id=self.account_id,
                external_chat_id=sender,
                sender_id=sender,
                message_id=msg_id,
                text=content.strip(),
                timestamp=timestamp,
            )
        ]

    # ---------------------------------------------------------------- 出站

    async def _access_token(self) -> str:
        now = time.monotonic()
        if self._token and now < self._token_expires:
            return self._token

        corp_id = self._value("corp_id")
        secret = self._value("secret")
        if not corp_id or not secret:
            raise ChannelNotReadyError("未配置 CorpID 或应用 Secret")

        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(
                    f"{API_BASE}/cgi-bin/gettoken",
                    params={"corpid": corp_id, "corpsecret": secret},
                )
        except Exception as e:  # noqa: BLE001  网络异常按可重试处理
            raise TransientError(f"获取 access_token 失败：{type(e).__name__}") from e

        try:
            data = resp.json()
        except Exception as e:  # noqa: BLE001
            raise TransientError(f"获取 access_token 失败（HTTP {resp.status_code}）") from e

        errcode = int(data.get("errcode") or 0)
        if errcode != 0:
            errmsg = str(data.get("errmsg") or "")
            if errcode in (40001, 40013, 40125):
                raise ChannelNotReadyError(f"企业微信鉴权失败：{errmsg}")
            raise TransientError(f"获取 access_token 失败：{errmsg or errcode}")

        self._token = str(data.get("access_token") or "")
        expires = int(data.get("expires_in") or 7200)
        self._token_expires = now + max(60, expires - 120)
        return self._token

    async def send_text(self, out: OutboundMessage) -> SendResult:
        agent_id = self._value("agent_id")
        if not agent_id.isdigit():
            raise ChannelNotReadyError("AgentId 必须是数字")

        token = await self._access_token()
        payload = {
            "touser": out.external_chat_id,
            "msgtype": "text",
            "agentid": int(agent_id),
            "text": {"content": out.text[:2048]},
            "safe": 0,
            # 0 = 不做重复消息检查，避免相同回答被平台拦截
            "duplicate_check_interval": 0,
        }
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.post(
                    f"{API_BASE}/cgi-bin/message/send",
                    params={"access_token": token},
                    json=payload,
                )
        except Exception as e:  # noqa: BLE001
            raise TransientError(f"发送失败：{type(e).__name__}") from e

        if resp.status_code >= 500:
            raise TransientError(f"企业微信服务异常（HTTP {resp.status_code}）")

        try:
            data = resp.json()
        except Exception as e:  # noqa: BLE001
            raise TransientError(f"发送响应解析失败（HTTP {resp.status_code}）") from e

        errcode = int(data.get("errcode") or 0)
        if errcode == 0:
            return SendResult(ok=True, message_id=str(data.get("msgid") or "") or None)

        errmsg = str(data.get("errmsg") or "")
        if errcode in (40014, 42001):
            self._token = None
            self._token_expires = 0.0
            raise ChannelNotReadyError(f"access_token 失效：{errmsg}")
        if errcode == 45009:
            raise RateLimitedError(f"发送频率超限：{errmsg}")
        if errcode in (40003, 81013, 48002, 60020):
            raise DeliveryRejectedError(f"平台拒绝发送：{errmsg or errcode}")
        raise DeliveryRejectedError(f"发送失败：{errmsg or errcode}")

    async def stop(self) -> None:
        self._token = None
        self._token_expires = 0.0
