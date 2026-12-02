"""IM 渠道接入数据模型（v0.7.9）

四张表各自职责单一：
- ChannelConfig  渠道配置（非密配置明文存 JSON，密钥加密存 secrets_enc）
- InboundDedup   入站去重，主键即平台消息唯一键，重复回调只回答一次
- IMSession      外部会话 → 内部 conversation_id 映射，保证同一会话上下文连续
- ChannelLog     入站/出站投递日志，失败可追溯
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ChannelConfig(Base):
    """单个渠道账号的配置。P0 每个渠道只有一个 default 账号，账号维度为后续多实例预留。"""

    __tablename__ = "channel_configs"

    channel: Mapped[str] = mapped_column(String(32), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    display_name: Mapped[str | None] = mapped_column(String(100), default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # 该渠道消息交给哪个助手回答；为空时使用默认助手
    assistant_id: Mapped[str | None] = mapped_column(String(32), default=None)
    # 非密钥配置（corp_id / agent_id / allowed_senders 等），JSON 文本
    config_json: Mapped[str | None] = mapped_column(Text, default=None)
    # 密钥配置（secret / token / encoding_aes_key 等），AES-GCM 加密后的 JSON 文本
    secrets_enc: Mapped[str | None] = mapped_column(Text, default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now
    )


class InboundDedup(Base):
    """入站消息去重表：以数据库唯一键为准，插入成功才继续处理。"""

    __tablename__ = "inbound_dedup"

    channel: Mapped[str] = mapped_column(String(32), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    # processing / done / failed
    status: Mapped[str] = mapped_column(String(16), default="processing", index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)


class IMSession(Base):
    """外部会话映射：(channel, account_id, external_chat_id) → conversation_id"""

    __tablename__ = "im_sessions"
    __table_args__ = (
        UniqueConstraint(
            "channel", "account_id", "external_chat_id", name="uq_im_session_external"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String(32), index=True)
    account_id: Mapped[str] = mapped_column(String(64), default="default")
    external_chat_id: Mapped[str] = mapped_column(String(128), index=True)
    sender_id: Mapped[str | None] = mapped_column(String(128), default=None)
    conversation_id: Mapped[str] = mapped_column(String(36), index=True)
    assistant_id: Mapped[str | None] = mapped_column(String(32), default=None)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, index=True
    )


class ChannelLog(Base):
    """渠道收发日志：失败原因脱敏后落库，供后台排查。"""

    __tablename__ = "channel_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String(32), index=True)
    account_id: Mapped[str] = mapped_column(String(64), default="default")
    # in / out
    direction: Mapped[str] = mapped_column(String(8), default="in")
    # success / failed / skipped
    status: Mapped[str] = mapped_column(String(16), default="success", index=True)
    # inbound / outbound / webhook / health / test
    event: Mapped[str] = mapped_column(String(24), default="inbound")
    error_type: Mapped[str | None] = mapped_column(String(64), default=None)
    message: Mapped[str | None] = mapped_column(Text, default=None)
    message_id: Mapped[str | None] = mapped_column(String(128), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
