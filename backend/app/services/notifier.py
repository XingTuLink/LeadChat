"""消息通知服务：助手级企业微信推送

触发事件（v0.7.2，按助手配置）：
- conversation.first_message：访客在本对话首次提问
- data.collected：业务数据收齐落库

投递在业务事务提交后异步执行（create_task），带重试，任何失败都不影响对话主链路。
企业微信复用「渠道接入 → 企业微信」自建应用发送。
"""
import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from app.services import assistant_store

logger = logging.getLogger("leadchat.notifier")

# 与 Webhook 保持一致的投递策略：首发 + 3 次重试，退避 1s / 4s / 10s
MAX_ATTEMPTS = 4
RETRY_BACKOFF = (1, 4, 10)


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
    """返回 (消息主题, 纯文本正文, Markdown 正文)"""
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


async def _send_wecom_notification(recipients: list[str], text: str) -> None:
    """复用「渠道接入 → 企业微信」自建应用发送应用消息；空收件人 = 应用可见范围全员。"""
    from app.channels import manager
    from app.channels.base import OutboundMessage

    adapter = await manager.get_or_create("wecom")
    if adapter is None:
        raise RuntimeError("企业微信渠道未配置，请先在「渠道接入」完成企业微信配置")
    # 企业微信应用消息支持用 | 分隔多个接收成员，一次请求投递
    await adapter.send_text(
        OutboundMessage(
            channel="wecom",
            account_id="default",
            external_chat_id="|".join(recipients) if recipients else "@all",
            text=text,
        )
    )


async def _deliver(channel_cfg: dict, text: str, assistant_id: str) -> None:
    """企业微信投递（含重试），异常只记日志"""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            await _send_wecom_notification(channel_cfg.get("to") or [], text)
            logger.info("通知已发送 assistant=%s", assistant_id)
            return
        except Exception as e:  # noqa: BLE001  投递失败不得影响对话主链路
            logger.warning(
                "通知发送失败（第 %d/%d 次）: %s", attempt, MAX_ATTEMPTS, e
            )
            if attempt >= MAX_ATTEMPTS:
                logger.error("通知最终发送失败 assistant=%s", assistant_id)
                return
            await asyncio.sleep(RETRY_BACKOFF[attempt - 1])


def schedule_emit(
    assistant, event: str, conversation_id: str | None, data: dict[str, Any] | None = None
) -> None:
    """业务事务提交后调用：按助手配置创建异步投递任务。"""
    cfg = assistant_store.get_notification_config(assistant)
    if not _subscribed(cfg, event):
        return
    wecom_cfg = cfg.get("wecom") or {}
    if not wecom_cfg.get("enabled"):
        return

    assistant_id = getattr(assistant, "id", "default")
    _, text, _ = build_message(
        getattr(assistant, "name", "") or "LeadChat", event, conversation_id, data or {}
    )
    try:
        asyncio.create_task(_deliver(wecom_cfg, text, assistant_id))
    except RuntimeError:
        # 无事件循环（脚本/测试环境）：放弃异步投递，调用方无感知
        logger.debug("无运行中的事件循环，跳过通知: %s", event)


async def emit_event(
    assistant, event: str, conversation_id: str | None, data: dict[str, Any] | None = None
) -> None:
    """便捷封装：订阅匹配时调度各渠道异步投递，立即返回"""
    schedule_emit(assistant, event, conversation_id, data)
