"""渠道配置存储：目录定义、加密保存、脱敏输出、日志落库

密钥规则：
- 写：请求允许明文提交，服务端加密后入库；
- 读：接口永不返回明文，只返回 configured / masked（末 4 位）；
- 日志：统一 redact() 脱敏后再落库。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.channel import ChannelConfig, ChannelLog
from app.services import secret_box

# ---------------------------------------------------------------- 渠道目录
# fields 即后台动态表单的单一数据源；secret=True 的字段加密存储、永不回显。

CATALOG: list[dict[str, Any]] = [
    {
        "channel": "wecom",
        "label": "企业微信",
        "description": "自建应用回调。配置 CorpID / AgentId / Secret 与回调 Token，"
                       "用户在企业微信里发消息即可获得回答。",
        "mode": "webhook",
        "doc_hint": "企业微信管理后台 → 应用管理 → 自建应用 → 接收消息",
        "fields": [
            {"key": "corp_id", "label": "企业 ID（CorpID）", "secret": False,
             "required": True, "placeholder": "wwxxxxxxxxxxxxxxxx"},
            {"key": "agent_id", "label": "应用 AgentId", "secret": False,
             "required": True, "placeholder": "1000001"},
            {"key": "secret", "label": "应用 Secret", "secret": True,
             "required": True, "placeholder": "应用详情页的 Secret"},
            {"key": "token", "label": "回调 Token", "secret": True,
             "required": True, "placeholder": "接收消息设置中的 Token"},
            {"key": "encoding_aes_key", "label": "EncodingAESKey", "secret": True,
             "required": True, "placeholder": "43 位 EncodingAESKey"},
            {"key": "allowed_senders", "label": "允许的成员 ID（逗号分隔）", "secret": False,
             "required": False, "placeholder": "留空不限制；填写后仅这些成员可用",
             "help": "外部会话访问控制：留空表示允许全部成员，建议生产环境填写白名单"},
        ],
    },
]

_SECRET_PATTERN = re.compile(
    r"(?i)(secret|token|password|encoding_aes_key|api_key|corpsecret)\s*[=:]\s*[^\s,;&\"']+"
)


def catalog() -> list[dict[str, Any]]:
    return [dict(item, fields=[dict(f) for f in item["fields"]]) for item in CATALOG]


def get_definition(channel: str) -> dict[str, Any] | None:
    return next((item for item in CATALOG if item["channel"] == channel), None)


def field_map(channel: str) -> dict[str, dict]:
    defn = get_definition(channel) or {}
    return {f["key"]: f for f in defn.get("fields", [])}


def is_complete(channel: str, config: dict) -> bool:
    """必填字段是否齐全（用于 health / 启停提示）。"""
    for f in (get_definition(channel) or {}).get("fields", []):
        if f.get("required") and not str(config.get(f["key"]) or "").strip():
            return False
    return True


# ---------------------------------------------------------------- 序列化

def _loads(text: str | None) -> dict:
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _dumps(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False)


def _row_config(row: ChannelConfig | None) -> dict:
    return _loads(row.config_json) if row else {}


def _row_secrets(row: ChannelConfig | None) -> dict:
    if not row:
        return {}
    return secret_box.decrypt_json(row.secrets_enc)


# ---------------------------------------------------------------- 查询

async def get_row(
    session: AsyncSession, channel: str, account_id: str = "default"
) -> ChannelConfig | None:
    return await session.get(ChannelConfig, (channel, account_id))


async def list_rows(session: AsyncSession) -> list[ChannelConfig]:
    return list((await session.execute(select(ChannelConfig))).scalars().all())


async def list_enabled(session: AsyncSession) -> list[tuple[str, str]]:
    rows = (
        await session.execute(
            select(ChannelConfig).where(ChannelConfig.enabled.is_(True))
        )
    ).scalars().all()
    return [(row.channel, row.account_id) for row in rows]


async def get_runtime(
    session: AsyncSession, channel: str, account_id: str = "default"
) -> dict | None:
    """内部使用：返回合并了明文的配置，供适配器构建。调用方不得外传。"""
    row = await get_row(session, channel, account_id)
    if row is None:
        return None
    secrets = _row_secrets(row)
    config = {**_row_config(row), **secrets}
    return {
        "channel": channel,
        "account_id": account_id,
        "display_name": row.display_name,
        "enabled": bool(row.enabled),
        "assistant_id": row.assistant_id,
        "config": config,
        "secrets": secrets,
        "last_error": row.last_error,
    }


def _public(defn: dict, row: ChannelConfig | None) -> dict:
    config = _row_config(row)
    secrets = _row_secrets(row)
    fields: list[dict] = []
    for f in defn["fields"]:
        key = f["key"]
        is_secret = bool(f.get("secret"))
        value = secrets.get(key, "") if is_secret else config.get(key, "")
        item = dict(f)
        item["value"] = "" if is_secret else str(value or "")
        item["configured"] = bool(str(value or "").strip())
        item["masked"] = secret_box.mask_secret(value) if is_secret else ""
        fields.append(item)

    return {
        "channel": defn["channel"],
        "label": defn["label"],
        "description": defn.get("description", ""),
        "mode": defn.get("mode", "webhook"),
        "doc_hint": defn.get("doc_hint", ""),
        "enabled": bool(row.enabled) if row else False,
        "assistant_id": row.assistant_id if row else None,
        "display_name": (row.display_name if row else "") or "",
        "fields": fields,
        "configured": bool(row) and is_complete(defn["channel"], {**config, **secrets}),
        "last_error": row.last_error if row else None,
        "last_message_at": (
            row.last_message_at.isoformat() if row and row.last_message_at else None
        ),
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
        "webhook_url": f"/api/channels/{defn['channel']}/webhook/default",
    }


async def list_public(session: AsyncSession) -> list[dict]:
    from app.channels import registry

    rows = {(r.channel, r.account_id): r for r in await list_rows(session)}
    result = []
    for defn in CATALOG:
        item = _public(defn, rows.get((defn["channel"], "default")))
        item["implemented"] = defn["channel"] in registry.implemented()
        result.append(item)
    return result


async def get_public(
    session: AsyncSession, channel: str, account_id: str = "default"
) -> dict | None:
    from app.channels import registry

    defn = get_definition(channel)
    if defn is None:
        return None
    item = _public(defn, await get_row(session, channel, account_id))
    item["implemented"] = channel in registry.implemented()
    return item


# ---------------------------------------------------------------- 写入

async def save_config(
    session: AsyncSession, channel: str, data: dict[str, Any]
) -> dict:
    """保存渠道配置（PUT 语义：只更新传入字段；密钥留空/掩码视为不修改）。"""
    defn = get_definition(channel)
    if defn is None:
        raise KeyError(channel)

    row = await get_row(session, channel, "default")
    if row is None:
        row = ChannelConfig(channel=channel, account_id="default", enabled=False)
        session.add(row)

    if "display_name" in data:
        row.display_name = str(data.get("display_name") or "").strip()[:100] or None
    if "assistant_id" in data:
        row.assistant_id = str(data.get("assistant_id") or "").strip()[:32] or None
    if data.get("enabled") is not None:
        row.enabled = bool(data["enabled"])

    config = _row_config(row)
    secrets = _row_secrets(row)
    allowed = {f["key"]: f for f in defn["fields"]}

    for key, value in (data.get("config") or {}).items():
        spec = allowed.get(key)
        if spec is None or spec.get("secret"):
            continue
        config[key] = str(value or "").strip()[:500]

    for key, value in (data.get("secrets") or {}).items():
        spec = allowed.get(key)
        if spec is None or not spec.get("secret"):
            continue
        text = str(value or "").strip()
        # 空串 = 不修改；掩码（含 *）也不覆盖原值
        if text and "*" not in text:
            secrets[key] = text[:500]

    row.config_json = _dumps(config) if config else None
    row.secrets_enc = secret_box.encrypt_json(secrets) if secrets else None
    row.updated_at = datetime.now()
    await session.commit()
    return await get_public(session, channel, "default") or {}


async def set_enabled(
    session: AsyncSession, channel: str, enabled: bool
) -> dict:
    row = await get_row(session, channel, "default")
    if row is None:
        row = ChannelConfig(channel=channel, account_id="default", enabled=enabled)
        session.add(row)
    else:
        row.enabled = enabled
        if enabled:
            row.last_error = None
        row.updated_at = datetime.now()
    await session.commit()
    return await get_public(session, channel, "default") or {}


async def record_error(
    session: AsyncSession, channel: str, account_id: str, error: str | None
) -> None:
    row = await get_row(session, channel, account_id)
    if row is None:
        return
    row.last_error = (error or None)
    row.last_message_at = datetime.now()
    row.updated_at = datetime.now()
    await session.commit()


async def touch_message(session: AsyncSession, channel: str, account_id: str) -> None:
    row = await get_row(session, channel, account_id)
    if row is None:
        return
    row.last_message_at = datetime.now()
    row.updated_at = datetime.now()
    await session.commit()


# ---------------------------------------------------------------- 日志

def redact(text: str | None, secret_values: Iterable[str] = ()) -> str:
    """把已知密钥值与常见 key=value 形式打码，日志永不落明文密钥。"""
    out = str(text or "")
    for value in secret_values:
        secret = str(value or "")
        if len(secret) >= 4:
            out = out.replace(secret, "***")
    out = _SECRET_PATTERN.sub(lambda m: f"{m.group(1)}=***", out)
    return out[:2000]


async def add_log(
    session: AsyncSession,
    *,
    channel: str,
    account_id: str = "default",
    direction: str = "in",
    status: str = "success",
    event: str = "inbound",
    error_type: str | None = None,
    message: str | None = None,
    message_id: str | None = None,
    secret_values: Iterable[str] = (),
) -> None:
    session.add(
        ChannelLog(
            channel=channel,
            account_id=account_id,
            direction=direction,
            status=status,
            event=event,
            error_type=error_type,
            message=redact(message, secret_values),
            message_id=message_id,
        )
    )
    await session.commit()
