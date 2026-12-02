"""API 路由聚合"""
from app.routers import (
    assistants,
    auth,
    channels,
    chat,
    collected_data,
    config,
    knowledge,
    models,
    webhooks,
)

__all__ = [
    "assistants",
    "auth",
    "channels",
    "chat",
    "collected_data",
    "config",
    "knowledge",
    "models",
    "webhooks",
]
