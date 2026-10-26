"""Webhook 事件投递记录（v0.6.4）

每次按助手配置向外投递事件都留痕一行：pending → success / failed。
- 失败按指数退避重试（attempts 记录已尝试次数）；
- 进程重启中断的 pending 记录在启动时恢复重投；
- 投递明细页面暂不提供，先为 v0.9 Conversation Trace 打底。
"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 事件信封 ID（evt_ 前缀 + uuid hex），同时写入投递载荷，供接入方幂等去重
    event_id: Mapped[str] = mapped_column(String(40), index=True)
    # conversation.created / conversation.first_message / data.collected / conversation.closed
    event: Mapped[str] = mapped_column(String(48), index=True)
    assistant_id: Mapped[str] = mapped_column(String(32), index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), default=None, index=True)
    target_url: Mapped[str] = mapped_column(String(500))
    payload_json: Mapped[str] = mapped_column(Text)
    # pending / success / failed
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)
