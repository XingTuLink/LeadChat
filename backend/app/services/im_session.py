"""外部会话映射：(channel, account_id, external_chat_id) → conversation_id

同一外部会话复用同一个内部 conversation_id，保证 IM 侧多轮上下文连续；
删除映射后，下一条消息会新建对话。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.channel import IMSession


async def get(
    session: AsyncSession, channel: str, account_id: str, external_chat_id: str
) -> IMSession | None:
    return (
        await session.execute(
            select(IMSession).where(
                IMSession.channel == channel,
                IMSession.account_id == account_id,
                IMSession.external_chat_id == external_chat_id,
            )
        )
    ).scalars().first()


async def bind(
    session: AsyncSession,
    *,
    channel: str,
    account_id: str,
    external_chat_id: str,
    conversation_id: str,
    sender_id: str | None = None,
    assistant_id: str | None = None,
) -> IMSession:
    """写入/更新映射；并发首次写入触发唯一约束时回退为更新。"""
    row = await get(session, channel, account_id, external_chat_id)
    if row is None:
        row = IMSession(
            channel=channel,
            account_id=account_id,
            external_chat_id=external_chat_id,
            sender_id=sender_id,
            conversation_id=conversation_id,
            assistant_id=assistant_id,
            message_count=1,
            last_active_at=datetime.now(),
        )
        session.add(row)
        try:
            await session.commit()
            return row
        except IntegrityError:
            await session.rollback()
            row = await get(session, channel, account_id, external_chat_id)

    if row is not None:
        row.conversation_id = conversation_id
        row.sender_id = sender_id or row.sender_id
        row.assistant_id = assistant_id or row.assistant_id
        row.message_count = (row.message_count or 0) + 1
        row.last_active_at = datetime.now()
        await session.commit()
    return row  # type: ignore[return-value]


async def list_sessions(
    session: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    channel: str | None = None,
) -> tuple[list[IMSession], int]:
    stmt = select(IMSession)
    count_stmt = select(func.count()).select_from(IMSession)
    if channel:
        stmt = stmt.where(IMSession.channel == channel)
        count_stmt = count_stmt.where(IMSession.channel == channel)
    total = (await session.execute(count_stmt)).scalar() or 0
    rows = list(
        (
            await session.execute(
                stmt.order_by(IMSession.last_active_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return rows, total


async def delete_by_id(session: AsyncSession, session_id: int) -> bool:
    row = await session.get(IMSession, session_id)
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True


def to_dict(row: IMSession) -> dict:
    return {
        "id": row.id,
        "channel": row.channel,
        "account_id": row.account_id,
        "external_chat_id": row.external_chat_id,
        "sender_id": row.sender_id or "",
        "conversation_id": row.conversation_id,
        "assistant_id": row.assistant_id,
        "message_count": row.message_count or 0,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_active_at": row.last_active_at.isoformat() if row.last_active_at else None,
    }
