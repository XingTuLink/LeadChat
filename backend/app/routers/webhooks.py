"""Webhook 投递记录查询（管理端，v0.6.4）

本期只提供只读查询接口，为 v0.9 Conversation Trace 的后台页面打底。
"""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.webhook import WebhookDelivery
from app.routers.auth import verify_admin
from app.schemas.webhook import WebhookDeliveryListResponse, WebhookDeliveryOut

router = APIRouter(
    prefix="/api/webhooks",
    tags=["webhooks"],
    dependencies=[Depends(verify_admin)],
)


@router.get("/deliveries", response_model=WebhookDeliveryListResponse)
async def list_deliveries(
    page: int = 1,
    page_size: int = 20,
    assistant_id: str | None = None,
    event: str | None = None,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """投递记录列表（新→旧），可按助手 / 事件 / 状态过滤"""
    page = max(1, page)
    page_size = min(max(1, page_size), 100)

    stmt = select(WebhookDelivery)
    count_stmt = select(func.count()).select_from(WebhookDelivery)
    if assistant_id:
        stmt = stmt.where(WebhookDelivery.assistant_id == assistant_id)
        count_stmt = count_stmt.where(WebhookDelivery.assistant_id == assistant_id)
    if event:
        stmt = stmt.where(WebhookDelivery.event == event)
        count_stmt = count_stmt.where(WebhookDelivery.event == event)
    if status:
        stmt = stmt.where(WebhookDelivery.status == status)
        count_stmt = count_stmt.where(WebhookDelivery.status == status)

    total = (await db.execute(count_stmt)).scalar() or 0
    rows = list(
        (
            await db.execute(
                stmt.order_by(WebhookDelivery.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return {"deliveries": [WebhookDeliveryOut.model_validate(r) for r in rows], "total": total}
