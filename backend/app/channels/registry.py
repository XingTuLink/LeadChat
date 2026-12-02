"""渠道注册表：新增渠道 = 新增适配器文件 + 这里加一行。"""
from app.channels.base import ChannelAdapter
from app.channels.wecom import WeComAdapter

_ADAPTERS: dict[str, type[ChannelAdapter]] = {
    "wecom": WeComAdapter,
}


def get(channel: str) -> type[ChannelAdapter] | None:
    return _ADAPTERS.get(channel)


def implemented() -> set[str]:
    return set(_ADAPTERS)
