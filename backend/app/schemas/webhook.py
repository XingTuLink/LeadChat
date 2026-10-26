"""Webhook 投递记录 Schema（管理端查询，v0.6.4）"""
from datetime import datetime

from pydantic import BaseModel


class WebhookDeliveryOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    event_id: str
    event: str
    assistant_id: str
    conversation_id: str | None = None
    target_url: str
    status: str            # pending / success / failed
    attempts: int
    http_status: int | None = None
    error: str | None = None
    delivered_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class WebhookDeliveryListResponse(BaseModel):
    deliveries: list[WebhookDeliveryOut]
    total: int
