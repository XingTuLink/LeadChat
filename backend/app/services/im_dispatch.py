"""IM 入站分发：去重 → 访问控制 → 会话映射 → 现有问答核心 → 原渠道回复

适配器只产出入站消息；本模块不感知任何平台 SDK 细节。
"""
from __future__ import annotations

import logging

from sqlalchemy.exc import IntegrityError

from app.channels import manager
from app.channels.base import (
    ChannelError,
    ChannelNotReadyError,
    InboundMessage,
    OutboundMessage,
)
from app.database import AsyncSessionLocal
from app.models.channel import InboundDedup
from app.models.conversation import Conversation
from app.services import channel_store, chat_engine, im_session

logger = logging.getLogger("leadchat.im")


async def handle_inbound(message: InboundMessage) -> None:
    """后台任务入口：任何异常都只记录日志，不影响平台回调的同步应答。"""
    try:
        await _handle(message)
    except Exception as e:  # noqa: BLE001
        logger.exception("IM 入站处理异常: %s", e)
        await _mark(message, "failed", error=str(e))
        await _log(
            message,
            status="failed",
            event="inbound",
            error_type=type(e).__name__,
            text=str(e),
        )


async def _handle(message: InboundMessage) -> None:
    async with AsyncSessionLocal() as session:
        runtime = await channel_store.get_runtime(
            session, message.channel, message.account_id
        )

    if runtime is None:
        await _log(message, status="skipped", text="渠道未配置，忽略消息")
        return

    secrets = list((runtime.get("secrets") or {}).values())
    if not runtime.get("enabled"):
        await _log(message, status="skipped", text="渠道已停用，忽略消息", secret_values=secrets)
        return

    # 先落库认领：重复回调在此被唯一键拦下，保证只回答一次
    if not await _claim(message):
        return

    if not _allowed(runtime.get("config") or {}, message):
        await _mark(message, "done")
        await _log(message, status="skipped", text="发送者不在白名单内", secret_values=secrets)
        return

    text = (message.text or "").strip()
    if not text:
        await _mark(message, "done")
        return

    try:
        conversation_id = await _resolve_conversation(message)
        result = await chat_engine.process_message(
            conversation_id=conversation_id,
            message=text,
            visitor_id=f"im:{message.channel}:{message.sender_id}"[:64],
            assistant_id=runtime.get("assistant_id") or None,
        )
        new_conversation_id = result.get("conversation_id") or conversation_id

        if new_conversation_id:
            async with AsyncSessionLocal() as session:
                await im_session.bind(
                    session,
                    channel=message.channel,
                    account_id=message.account_id,
                    external_chat_id=message.external_chat_id,
                    conversation_id=new_conversation_id,
                    sender_id=message.sender_id,
                    assistant_id=runtime.get("assistant_id"),
                )

        reply = (result.get("reply") or "").strip()
        if not reply:
            await _mark(message, "done", conversation_id=new_conversation_id)
            await _log(message, status="skipped", text="问答未返回内容", secret_values=secrets)
            return

        adapter = await manager.get_or_create(message.channel, message.account_id)
        if adapter is None:
            raise ChannelNotReadyError("渠道适配器不可用")

        out = OutboundMessage(
            channel=message.channel,
            account_id=message.account_id,
            external_chat_id=message.external_chat_id,
            text=reply,
            reply_to=message.message_id,
        )
        try:
            await adapter.send_text(out)
        except ChannelError as e:
            await _mark(message, "failed", conversation_id=new_conversation_id, error=str(e))
            await _log(
                message, direction="out", status="failed", event="outbound",
                error_type=e.code, text=str(e), secret_values=secrets,
            )
            await _record_error(runtime, e)
            return

        await _mark(message, "done", conversation_id=new_conversation_id)
        await _log(
            message, direction="out", status="success", event="outbound",
            text=reply[:200], secret_values=secrets,
        )
        async with AsyncSessionLocal() as session:
            await channel_store.touch_message(
                session, message.channel, message.account_id
            )
    except Exception as e:  # noqa: BLE001
        logger.exception("IM 消息处理失败: %s", e)
        await _mark(message, "failed", error=str(e))
        await _log(
            message, status="failed", event="inbound",
            error_type=type(e).__name__, text=str(e), secret_values=secrets,
        )
        await _record_error(runtime, e)


# ---------------------------------------------------------------- 内部工具

async def _claim(message: InboundMessage) -> bool:
    """插入去重记录；主键冲突说明平台重复回调，直接忽略。"""
    async with AsyncSessionLocal() as session:
        session.add(
            InboundDedup(
                channel=message.channel,
                account_id=message.account_id,
                message_id=message.message_id,
                status="processing",
            )
        )
        try:
            await session.commit()
            return True
        except IntegrityError:
            await session.rollback()
            logger.debug(
                "重复回调已忽略: %s/%s/%s",
                message.channel, message.account_id, message.message_id,
            )
            return False


async def _mark(
    message: InboundMessage,
    status: str,
    conversation_id: str | None = None,
    error: str | None = None,
) -> None:
    async with AsyncSessionLocal() as session:
        row = await session.get(
            InboundDedup, (message.channel, message.account_id, message.message_id)
        )
        if row is None:
            return
        row.status = status
        if conversation_id:
            row.conversation_id = conversation_id
        if error:
            row.error = error[:500]
        await session.commit()


def _allowed(config: dict, message: InboundMessage) -> bool:
    raw = str(config.get("allowed_senders") or "").strip()
    if not raw:
        return True
    allowed = {item.strip() for item in raw.replace("，", ",").split(",") if item.strip()}
    return message.sender_id in allowed or message.external_chat_id in allowed


async def _resolve_conversation(message: InboundMessage) -> str | None:
    async with AsyncSessionLocal() as session:
        row = await im_session.get(
            session, message.channel, message.account_id, message.external_chat_id
        )
        if row is None:
            return None
        conv = await session.get(Conversation, row.conversation_id)
        if conv is None or conv.status == "closed":
            return None
        return conv.id


async def _log(
    message: InboundMessage,
    *,
    direction: str = "in",
    status: str = "success",
    event: str = "inbound",
    error_type: str | None = None,
    text: str | None = None,
    secret_values: list[str] | None = None,
) -> None:
    try:
        async with AsyncSessionLocal() as session:
            await channel_store.add_log(
                session,
                channel=message.channel,
                account_id=message.account_id,
                direction=direction,
                status=status,
                event=event,
                error_type=error_type,
                message=text,
                message_id=message.message_id,
                secret_values=secret_values or (),
            )
    except Exception:  # noqa: BLE001  日志失败不得影响主链路
        logger.warning("渠道日志写入失败", exc_info=True)


async def _record_error(runtime: dict, exc: Exception) -> None:
    try:
        async with AsyncSessionLocal() as session:
            await channel_store.record_error(
                session,
                runtime["channel"],
                runtime["account_id"],
                f"{type(exc).__name__}: {exc}",
            )
    except Exception:  # noqa: BLE001
        logger.warning("渠道错误状态写入失败", exc_info=True)
