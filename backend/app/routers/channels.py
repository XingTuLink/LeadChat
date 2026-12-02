"""IM 渠道管理接口 + 平台回调入口

管理接口需要管理端令牌；回调入口是公开地址，依靠适配器验签鉴权。
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels import manager
from app.channels.base import (
    ChannelError,
    ChannelNotReadyError,
    OutboundMessage,
    WebhookRequest,
    WebhookVerificationError,
)
from app.database import get_db
from app.models.channel import ChannelLog
from app.routers.auth import verify_admin
from app.schemas.channel import ChannelSaveRequest, ChannelTestRequest
from app.services import channel_store, im_dispatch, im_session

logger = logging.getLogger("leadchat.channels")

router = APIRouter(prefix="/api/channels", tags=["channels"])
sessions_router = APIRouter(
    prefix="/api/im-sessions", tags=["im-sessions"], dependencies=[Depends(verify_admin)]
)


# ---------------------------------------------------------------- 渠道管理

@router.get("", dependencies=[Depends(verify_admin)])
async def list_channels(db: AsyncSession = Depends(get_db)):
    return {"channels": await channel_store.list_public(db)}


@router.get("/{channel}", dependencies=[Depends(verify_admin)])
async def get_channel(channel: str, db: AsyncSession = Depends(get_db)):
    item = await channel_store.get_public(db, channel)
    if item is None:
        raise HTTPException(status_code=404, detail="渠道不存在")
    return item


@router.put("/{channel}", dependencies=[Depends(verify_admin)])
async def save_channel(
    channel: str, body: ChannelSaveRequest, db: AsyncSession = Depends(get_db)
):
    try:
        item = await channel_store.save_config(db, channel, body.model_dump(exclude_unset=True))
    except KeyError:
        raise HTTPException(status_code=404, detail="渠道不存在")
    await manager.invalidate(channel)
    return item


@router.post("/{channel}/enable", dependencies=[Depends(verify_admin)])
async def enable_channel(channel: str, db: AsyncSession = Depends(get_db)):
    item = await channel_store.set_enabled(db, channel, True)
    await manager.invalidate(channel)
    return item


@router.post("/{channel}/disable", dependencies=[Depends(verify_admin)])
async def disable_channel(channel: str, db: AsyncSession = Depends(get_db)):
    item = await channel_store.set_enabled(db, channel, False)
    await manager.invalidate(channel)
    return item


@router.get("/{channel}/health", dependencies=[Depends(verify_admin)])
async def channel_health(channel: str, db: AsyncSession = Depends(get_db)):
    public = await channel_store.get_public(db, channel)
    if public is None:
        raise HTTPException(status_code=404, detail="渠道不存在")
    runtime = await channel_store.get_runtime(db, channel)
    if runtime is None:
        return {"channel": channel, "status": "unconfigured", "detail": "尚未保存配置",
                "enabled": False, "configured": False}
    adapter = await manager.get_or_create(channel, "default")
    if adapter is None:
        return {"channel": channel, "status": "unsupported", "detail": "该渠道适配器尚未实现",
                "enabled": bool(runtime.get("enabled")), "configured": public["configured"]}
    health = await adapter.health()
    return {
        "channel": channel,
        "enabled": bool(runtime.get("enabled")),
        "configured": public["configured"],
        **health,
    }


@router.post("/{channel}/test", dependencies=[Depends(verify_admin)])
async def test_channel(
    channel: str, body: ChannelTestRequest, db: AsyncSession = Depends(get_db)
):
    public = await channel_store.get_public(db, channel)
    if public is None:
        raise HTTPException(status_code=404, detail="渠道不存在")
    adapter = await manager.get_or_create(channel, "default")
    if adapter is None:
        raise HTTPException(status_code=400, detail="渠道尚未配置或暂未实现")

    out = OutboundMessage(
        channel=channel,
        account_id="default",
        external_chat_id=body.external_chat_id,
        text=body.text,
        reply_to=None,
    )
    try:
        result = await adapter.send_text(out)
    except ChannelError as e:
        await channel_store.add_log(
            db,
            channel=channel,
            direction="out",
            status="failed",
            event="test",
            error_type=e.code,
            message=str(e),
        )
        raise HTTPException(status_code=400, detail=f"{e.code}: {e}")
    await channel_store.add_log(
        db, channel=channel, direction="out", status="success", event="test",
        message=body.text[:200],
    )
    return {"success": bool(result.ok), "message_id": result.message_id}


@router.get("/{channel}/logs", dependencies=[Depends(verify_admin)])
async def list_channel_logs(
    channel: str,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    stmt = select(ChannelLog).where(ChannelLog.channel == channel)
    count_stmt = select(func.count()).select_from(ChannelLog).where(ChannelLog.channel == channel)
    if status:
        stmt = stmt.where(ChannelLog.status == status)
        count_stmt = count_stmt.where(ChannelLog.status == status)
    total = (await db.execute(count_stmt)).scalar() or 0
    rows = list(
        (
            await db.execute(
                stmt.order_by(ChannelLog.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars().all()
    )
    return {
        "logs": [
            {
                "id": row.id,
                "direction": row.direction,
                "status": row.status,
                "event": row.event,
                "error_type": row.error_type,
                "message": row.message,
                "message_id": row.message_id,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ],
        "total": total,
    }


# ---------------------------------------------------------------- 外部会话映射

@sessions_router.get("")
async def list_im_sessions(
    page: int = 1,
    page_size: int = 20,
    channel: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    rows, total = await im_session.list_sessions(
        db, page=page, page_size=page_size, channel=channel
    )
    return {"sessions": [im_session.to_dict(r) for r in rows], "total": total}


@sessions_router.delete("/{session_id}")
async def reset_im_session(session_id: int, db: AsyncSession = Depends(get_db)):
    if not await im_session.delete_by_id(db, session_id):
        raise HTTPException(status_code=404, detail="会话映射不存在")
    return {"success": True}


# ---------------------------------------------------------------- 平台回调（公开）

def _to_webhook_request(request: Request, body: bytes) -> WebhookRequest:
    return WebhookRequest(
        method=request.method,
        query=dict(request.query_params),
        headers={k.lower(): v for k, v in request.headers.items()},
        body=body,
    )


@router.get("/{channel}/webhook/{account_id}", include_in_schema=False)
@router.post("/{channel}/webhook/{account_id}", include_in_schema=False)
async def channel_webhook(channel: str, account_id: str, request: Request):
    """平台回调统一入口：验签 → 解析 → 立即应答 → 后台异步处理。"""
    adapter = await manager.get_or_create(channel, account_id)
    if adapter is None:
        raise HTTPException(status_code=404, detail="渠道不存在或尚未配置")

    body = await request.body()
    req = _to_webhook_request(request, body)
    try:
        challenge = await adapter.verify_webhook(req)
        if challenge is not None:
            return Response(
                content=challenge.body,
                status_code=challenge.status_code,
                media_type=challenge.media_type,
            )
        messages = await adapter.parse_inbound(req)
    except WebhookVerificationError:
        raise HTTPException(status_code=403, detail="回调验签失败")
    except ChannelNotReadyError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception:  # noqa: BLE001
        logger.exception("渠道回调解析失败: %s/%s", channel, account_id)
        raise HTTPException(status_code=400, detail="回调解析失败")

    for message in messages:
        asyncio.create_task(im_dispatch.handle_inbound(message))

    ack = adapter.ack()
    return Response(content=ack.body, status_code=ack.status_code, media_type=ack.media_type)
