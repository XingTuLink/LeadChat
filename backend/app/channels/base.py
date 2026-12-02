"""渠道适配器统一接口与消息模型

适配器只负责平台差异：验签、解密、报文解析、发送、错误分类。
禁止在适配器内调用模型、检索知识库或拼 Prompt——这些属于现有问答核心。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


# ---------------------------------------------------------------- 统一消息模型

@dataclass(slots=True)
class Attachment:
    type: str = "file"          # image / file / voice / video
    url: str | None = None
    media_id: str | None = None
    filename: str | None = None
    mime: str | None = None
    size: int | None = None


@dataclass(slots=True)
class InboundMessage:
    """平台入站消息，统一字段与命名，问答核心只认这个结构。"""

    channel: str
    account_id: str
    external_chat_id: str
    sender_id: str
    message_id: str
    text: str
    timestamp: int = 0
    attachments: list[Attachment] = field(default_factory=list)
    is_group: bool = False
    raw: dict | None = None


@dataclass(slots=True)
class OutboundMessage:
    """统一出站消息。"""

    channel: str
    account_id: str
    external_chat_id: str
    text: str
    reply_to: str | None = None
    attachments: list[Attachment] = field(default_factory=list)


@dataclass(slots=True)
class SendResult:
    ok: bool = True
    message_id: str | None = None
    detail: str | None = None


# ---------------------------------------------------------------- Webhook 抽象

@dataclass(slots=True)
class WebhookRequest:
    method: str
    query: dict[str, str]
    headers: dict[str, str]
    body: bytes


@dataclass(slots=True)
class WebhookResponse:
    status_code: int = 200
    body: str = "success"
    media_type: str = "text/plain"


# ---------------------------------------------------------------- 错误分类

class ChannelError(Exception):
    """渠道错误基类；子类用于 manager / dispatch 判断是否重试。"""

    code = "channel_error"


class ChannelNotReadyError(ChannelError):
    code = "not_ready"


class DeliveryRejectedError(ChannelError):
    code = "rejected"


class RateLimitedError(ChannelError):
    code = "rate_limited"


class TransientError(ChannelError):
    code = "transient"


class WebhookVerificationError(ChannelError):
    code = "verify_failed"


# ---------------------------------------------------------------- 适配器接口

class ChannelAdapter(ABC):
    """渠道适配器接口。

    必须实现 send_text；其余方法有合理默认值，新增渠道时按需覆盖。
    """

    channel: str = ""
    display_name: str = ""
    mode: str = "webhook"  # webhook / websocket

    def __init__(
        self,
        account_id: str = "default",
        config: dict | None = None,
        secrets: dict | None = None,
        display_name: str | None = None,
    ) -> None:
        self.account_id = account_id or "default"
        # config 为「非密配置 + 已解密密钥」的合并视图，适配器直接按 key 取用
        self.config: dict = config or {}
        self.secrets: dict = secrets or {}
        if display_name:
            self.display_name = display_name

    # ---- 生命周期 ----
    async def start(self) -> None:  # noqa: D401  长连接渠道在此建连
        """启动连接；HTTP 回调型渠道默认无需处理。"""

    async def stop(self) -> None:
        """释放连接与缓存。"""

    async def health(self) -> dict:
        """健康状态：默认只检查必填配置是否齐全，不发起网络请求。"""
        missing = [
            key for key in self.required_keys()
            if not str(self.config.get(key) or "").strip()
        ]
        if missing:
            return {"status": "incomplete", "detail": "缺少配置：" + "、".join(missing)}
        return {"status": "configured", "detail": "配置完整"}

    def required_keys(self) -> list[str]:
        return []

    # ---- 入站 ----
    async def verify_webhook(self, request: WebhookRequest) -> WebhookResponse | None:
        """验签 / challenge 校验；返回 WebhookResponse 表示直接响应，不进入解析。"""
        return None

    async def parse_inbound(self, request: WebhookRequest) -> list[InboundMessage]:
        """把平台回调解析为统一入站消息；一个回调可含多条。"""
        return []

    def ack(self) -> WebhookResponse:
        """平台要求的同步应答体（如企微的 success）。"""
        return WebhookResponse(200, "success")

    # ---- 出站 ----
    @abstractmethod
    async def send_text(self, out: OutboundMessage) -> SendResult:
        """发送文本回复。"""

    async def send_media(self, out: OutboundMessage, media: Attachment) -> SendResult:
        raise DeliveryRejectedError("该渠道暂不支持发送媒体文件")
