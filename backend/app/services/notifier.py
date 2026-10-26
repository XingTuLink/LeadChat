"""消息通知服务：助手级邮件 / 企业微信 / 钉钉推送

触发事件（v0.7.2，按助手配置）：
- conversation.first_message：访客在本对话首次提问
- data.collected：业务数据收齐落库

投递在业务事务提交后异步执行（create_task），带重试与超时，任何失败都不影响对话主链路。
SMTP 账号是全局配置（环境变量）；收件人、企微/钉钉机器人地址按助手配置。
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import smtplib
import time
import urllib.parse
from datetime import datetime
from email.message import EmailMessage
from typing import Any

import httpx

from app.config import settings
from app.services import assistant_store

logger = logging.getLogger("leadchat.notifier")

# 与 Webhook 保持一致的投递策略：首发 + 3 次重试，退避 1s / 4s / 10s
MAX_ATTEMPTS = 4
RETRY_BACKOFF = (1, 4, 10)
REQUEST_TIMEOUT_SECONDS = 10
# 企微 / 钉钉机器人单条消息有长度限制，超长内容截断后再发
ROBOT_CONTENT_MAX = 3500


def _subscribed(cfg: dict, event: str) -> bool:
    if not cfg.get("enabled"):
        return False
    events = cfg.get("events") or []
    return event in events or not events  # 空列表 = 两项事件都订阅


def _truncate(value: Any, limit: int = 300) -> str:
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(value)
    text = text.replace("\r", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_message(
    assistant_name: str, event: str, conversation_id: str | None, data: dict
) -> tuple[str, str, str]:
    """返回 (邮件主题, 纯文本正文, Markdown 正文)"""
    name = assistant_name or "LeadChat"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    visitor_id = data.get("visitor_id")
    message = data.get("message")
    payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}

    if event == "conversation.first_message":
        subject = f"[LeadChat] {name}：新访客提问"
        headline = f"助手「{name}」收到新的访客提问"
    elif event == "data.collected":
        data_type = data.get("data_type") or "custom"
        subject = f"[LeadChat] {name}：采集到 {data_type} 数据"
        headline = f"助手「{name}」采集到业务数据（{data_type}）"
    else:
        subject = f"[LeadChat] {name}：{event}"
        headline = f"助手「{name}」触发事件：{event}"

    lines = [f"时间：{now}"]
    if conversation_id:
        lines.append(f"对话：{conversation_id}")
    if visitor_id:
        lines.append(f"访客：{visitor_id}")
    if message:
        lines.append(f"问题：{_truncate(message, 500)}")
    if payload:
        lines.append("字段：")
        for key, value in list(payload.items())[:20]:
            lines.append(f"- {key}：{_truncate(value)}")

    text = headline + "\n\n" + "\n".join(lines)
    markdown = f"**{headline}**\n\n" + "\n".join(f"> {line}" for line in lines)
    return subject.replace("\n", " "), text, markdown


def _send_email_sync(recipients: list[str], subject: str, body: str) -> None:
    host = settings.smtp_host.strip()
    if not host:
        raise RuntimeError("未配置 SMTP_HOST")
    from_addr = settings.smtp_from.strip() or settings.smtp_user.strip()
    if not from_addr:
        raise RuntimeError("未配置 SMTP_FROM 或 SMTP_USER")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)

    if settings.smtp_ssl:
        server = smtplib.SMTP_SSL(host, settings.smtp_port, timeout=REQUEST_TIMEOUT_SECONDS)
    else:
        server = smtplib.SMTP(host, settings.smtp_port, timeout=REQUEST_TIMEOUT_SECONDS)
    try:
        if settings.smtp_tls and not settings.smtp_ssl:
            server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:  # noqa: BLE001  关闭连接失败不影响发送结果
            pass


def _check_robot_response(resp: httpx.Response, channel: str) -> None:
    """企微 / 钉钉机器人可能返回 HTTP 200 但 errcode != 0"""
    if not 200 <= resp.status_code < 300:
        raise RuntimeError(f"{channel} HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        body = resp.json()
    except ValueError:
        return
    errcode = body.get("errcode")
    if errcode not in (None, 0):
        raise RuntimeError(f"{channel} errcode={errcode}: {body.get('errmsg', '')}")


async def _send_wecom(webhook_url: str, markdown: str) -> None:
    payload = {"msgtype": "markdown", "markdown": {"content": markdown}}
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        resp = await client.post(webhook_url, json=payload)
    _check_robot_response(resp, "企业微信")


def _dingtalk_url(webhook_url: str, secret: str) -> str:
    """钉钉加签：timestamp + HMAC-SHA256(secret) 作为 query 参数"""
    secret = (secret or "").strip()
    if not secret:
        return webhook_url
    timestamp = str(round(time.time() * 1000))
    digest = hmac.new(
        secret.encode("utf-8"), f"{timestamp}\n{secret}".encode("utf-8"), hashlib.sha256
    ).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(digest))
    sep = "&" if "?" in webhook_url else "?"
    return f"{webhook_url}{sep}timestamp={timestamp}&sign={sign}"


async def _send_dingtalk(webhook_url: str, secret: str, title: str, markdown: str) -> None:
    payload = {"msgtype": "markdown", "markdown": {"title": title, "text": markdown}}
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        resp = await client.post(_dingtalk_url(webhook_url, secret), json=payload)
    _check_robot_response(resp, "钉钉")


async def _deliver(
    channel: str,
    channel_cfg: dict,
    subject: str,
    text: str,
    markdown: str,
    assistant_id: str,
) -> None:
    """单渠道投递（含重试），异常只记日志"""
    if len(markdown) > ROBOT_CONTENT_MAX:
        markdown = markdown[: ROBOT_CONTENT_MAX - 1] + "…"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            if channel == "email":
                await asyncio.to_thread(
                    _send_email_sync, channel_cfg.get("to") or [], subject, text
                )
            elif channel == "wecom":
                await _send_wecom(channel_cfg.get("webhook_url") or "", markdown)
            elif channel == "dingtalk":
                await _send_dingtalk(
                    channel_cfg.get("webhook_url") or "",
                    channel_cfg.get("secret") or "",
                    subject,
                    markdown,
                )
            else:
                return
            logger.info("通知已发送 channel=%s assistant=%s", channel, assistant_id)
            return
        except Exception as e:  # noqa: BLE001  单个渠道失败不得影响其它渠道
            logger.warning(
                "通知发送失败（渠道 %s，第 %d/%d 次）: %s",
                channel, attempt, MAX_ATTEMPTS, e,
            )
            if attempt >= MAX_ATTEMPTS:
                logger.error("通知最终发送失败 channel=%s assistant=%s", channel, assistant_id)
                return
            await asyncio.sleep(RETRY_BACKOFF[attempt - 1])


def schedule_emit(
    assistant, event: str, conversation_id: str | None, data: dict[str, Any] | None = None
) -> None:
    """业务事务提交后调用：按助手配置为每个启用的渠道创建异步投递任务。"""
    cfg = assistant_store.get_notification_config(assistant)
    if not _subscribed(cfg, event):
        return

    assistant_id = getattr(assistant, "id", "default")
    subject, text, markdown = build_message(
        getattr(assistant, "name", "") or "LeadChat", event, conversation_id, data or {}
    )

    channels: list[tuple[str, dict]] = []
    for channel in ("email", "wecom", "dingtalk"):
        channel_cfg = cfg.get(channel) or {}
        if not channel_cfg.get("enabled"):
            continue
        if channel == "email" and not settings.smtp_host.strip():
            logger.warning("助手 %s 启用了邮件通知，但未配置 SMTP_HOST，已跳过", assistant_id)
            continue
        channels.append((channel, channel_cfg))

    for channel, channel_cfg in channels:
        try:
            asyncio.create_task(
                _deliver(channel, channel_cfg, subject, text, markdown, assistant_id)
            )
        except RuntimeError:
            # 无事件循环（脚本/测试环境）：放弃异步投递，调用方无感知
            logger.debug("无运行中的事件循环，跳过通知: %s/%s", channel, event)


async def emit_event(
    assistant, event: str, conversation_id: str | None, data: dict[str, Any] | None = None
) -> None:
    """便捷封装：订阅匹配时调度各渠道异步投递，立即返回"""
    schedule_emit(assistant, event, conversation_id, data)
