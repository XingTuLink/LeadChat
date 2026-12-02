"""渠道生命周期管理器

- 按 (channel, account_id) 缓存适配器实例；
- 配置保存后调用 invalidate()，下次请求自动用新配置重建；
- 应用启动时 start_all() 拉起已启用渠道（为后续 WebSocket 长连接渠道预留）。
"""
import logging

from app.channels import registry
from app.channels.base import ChannelAdapter
from app.database import AsyncSessionLocal

logger = logging.getLogger("leadchat.channels")

_instances: dict[tuple[str, str], ChannelAdapter] = {}


async def get_or_create(channel: str, account_id: str = "default") -> ChannelAdapter | None:
    """取适配器实例；渠道未配置/未实现返回 None。"""
    from app.services import channel_store

    key = (channel, account_id)
    cached = _instances.get(key)
    if cached is not None:
        return cached

    cls = registry.get(channel)
    if cls is None:
        return None

    async with AsyncSessionLocal() as session:
        runtime = await channel_store.get_runtime(session, channel, account_id)
    if runtime is None:
        return None

    adapter = cls(
        account_id=account_id,
        config=runtime["config"],
        secrets=runtime["secrets"],
        display_name=runtime.get("display_name"),
    )
    _instances[key] = adapter
    return adapter


async def invalidate(channel: str, account_id: str = "default") -> None:
    adapter = _instances.pop((channel, account_id), None)
    if adapter is not None:
        try:
            await adapter.stop()
        except Exception:  # noqa: BLE001  停止失败不影响配置更新
            logger.warning("渠道 %s/%s 停止失败", channel, account_id, exc_info=True)


async def start_all() -> None:
    """启动所有已启用渠道；单个渠道失败不影响其他渠道与服务启动。"""
    from app.services import channel_store

    async with AsyncSessionLocal() as session:
        enabled = await channel_store.list_enabled(session)
    for channel, account_id in enabled:
        adapter = await get_or_create(channel, account_id)
        if adapter is None:
            continue
        try:
            await adapter.start()
            logger.info("渠道已启动: %s/%s", channel, account_id)
        except Exception as e:  # noqa: BLE001
            logger.warning("渠道启动失败 %s/%s: %s", channel, account_id, e)


async def stop_all() -> None:
    for key, adapter in list(_instances.items()):
        try:
            await adapter.stop()
        except Exception:  # noqa: BLE001
            logger.warning("渠道停止失败: %s/%s", key[0], key[1], exc_info=True)
    _instances.clear()
