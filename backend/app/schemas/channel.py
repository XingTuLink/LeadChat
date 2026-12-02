"""IM 渠道管理相关 Schema"""
from typing import Any

from pydantic import BaseModel, Field


class ChannelSaveRequest(BaseModel):
    """保存渠道配置：config 只含非密钥字段，secrets 只含密钥字段。"""

    display_name: str | None = None
    assistant_id: str | None = None
    enabled: bool | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, Any] = Field(default_factory=dict)


class ChannelTestRequest(BaseModel):
    external_chat_id: str = Field(min_length=1, max_length=128)
    text: str = Field(default="这是一条来自 LeadChat 的测试消息", max_length=2000)
