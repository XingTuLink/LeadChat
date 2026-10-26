"""Webhook 事件投递服务（v0.6.4）

职责：把对话生命周期事件按助手配置异步 POST 到接入方地址。

设计：
- 触发点（对话创建/首条消息/数据收齐/对话关闭）在业务事务提交后调用 schedule_emit()；
- 每次投递先落 webhook_deliveries（pending）再发 HTTP，失败/进程重启都可追溯、可恢复；
- 异步任务 + 指数退避重试（最多 4 次尝试），不阻塞对话响应；
- 签名校验（HMAC）在 v0.9 生产加固阶段补，本期信封只带事件 ID 与时间戳。
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.webhook import WebhookDelivery
from app.services import assistant_store

logger = logging.getLogger("leadchat.webhook")

# 总尝试次数（首发 + 3 次重试）与退避秒数：1s / 4s / 10s
MAX_ATTEMPTS = 4
RETRY_BACKOFF = (1, 4, 10)
REQUEST_TIMEOUT_SECONDS = 10
# 启动恢复：pending 超过该时长仍未成功，视为上次进程中断，重新投递
STALE_PENDING_MINUTES = 2


def build_envelope(event: str, assistant_id: str, conversation_id: str | None, data: dict) -> dict:
    """统一事件信封：接入方凭 event_id 幂等去重"""
    return {
        "id": "evt_" + uuid.uuid4().hex,
        "event": event,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "assistant_id": assistant_id,
        "conversation_id": conversation_id,
        "data": data or {},
    }


def _subscribed(cfg: dict, event: str) -> bool:
    if not cfg.get("enabled"):
        return False
    events = cfg.get("events") or []
    return event in events or not events  # 空列表 = 订阅全部


async def _deliver_one(delivery_id: int) -> None:
    """执行单条投递记录的发送/重试循环（独立 DB 会话）"""
    async with AsyncSessionLocal() as session:
        row = await session.get(WebhookDelivery, delivery_id)
        if row is None or row.status == "success":
            return
        payload = json.loads(row.payload_json)
        url = row.target_url

        while row.attempts < MAX_ATTEMPTS:
            row.attempts += 1
            try:
                async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
                    resp = await client.post(url, json=payload)
                row.http_status = resp.status_code
                if 200 <= resp.status_code < 300:
                    row.status = "success"
                    row.error = None
                    row.delivered_at = datetime.now()
                    await session.commit()
                    return
                row.error = f"HTTP {resp.status_code}: {resp.text[:300]}"
            except Exception as e:  # noqa: BLE001  网络异常一律走重试
                row.http_status = None
                row.error = f"{type(e).__name__}: {str(e)[:300]}"

            if row.attempts < MAX_ATTEMPTS:
                await session.commit()
                await asyncio.sleep(RETRY_BACKOFF[row.attempts - 1])
                # 退避期间可能被管理员/其他逻辑处理：重新读状态
                await session.refresh(row)
                if row.status == "success":
                    return
            else:
                row.status = "failed"

        await session.commit()
        logger.warning(
            "Webhook 投递失败（已尝试 %s 次）: event=%s assistant=%s url=%s error=%s",
            row.attempts, row.event, row.assistant_id, url, row.error,
        )


async def _create_delivery(envelope: dict, url: str) -> int:
    async with AsyncSessionLocal() as session:
        row = WebhookDelivery(
            event_id=envelope["id"],
            event=envelope["event"],
            assistant_id=envelope["assistant_id"],
            conversation_id=envelope.get("conversation_id"),
            target_url=url,
            payload_json=json.dumps(envelope, ensure_ascii=False),
            status="pending",
            attempts=0,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return row.id


def schedule_emit(envelope: dict, webhook_cfg: dict) -> None:
    """业务事务提交后调用：订阅匹配则落记录并创建后台投递任务；未订阅直接丢弃。

    同步函数（在 async 上下文里调用），用 create_task 立即返回，不阻塞对话链路。
    """
    event = envelope.get("event", "")
    if not _subscribed(webhook_cfg, event):
        return
    url = webhook_cfg["url"]

    async def _run() -> None:
        try:
            delivery_id = await _create_delivery(envelope, url)
            await _deliver_one(delivery_id)
        except Exception as e:  # noqa: BLE001  投递链路任何异常都不得影响主对话
            logger.exception("Webhook 任务异常: %s", e)

    try:
        asyncio.create_task(_run())
    except RuntimeError:
        # 无事件循环（测试/脚本环境）：放弃异步投递，调用方无感知
        logger.debug("无运行中的事件循环，跳过 Webhook 投递: %s", event)


async def emit_event(
    assistant, event: str, conversation_id: str | None, data: dict[str, Any] | None = None
) -> None:
    """便捷封装：传入助手 ORM 对象，自行解析配置、组信封并调度"""
    cfg = assistant_store.get_webhook_config(assistant)
    if not _subscribed(cfg, event):
        return
    envelope = build_envelope(
        event, assistant.id if assistant else "default", conversation_id, data or {}
    )
    schedule_emit(envelope, cfg)


async def resume_pending_deliveries() -> int:
    """启动恢复：把进程中断遗留的 pending 记录重新投递，返回恢复条数"""
    stale_before = datetime.now() - timedelta(minutes=STALE_PENDING_MINUTES)
    async with AsyncSessionLocal() as session:
        rows = list(
            (
                await session.execute(
                    select(WebhookDelivery.id)
                    .where(
                        WebhookDelivery.status == "pending",
                        WebhookDelivery.created_at < stale_before,
                    )
                )
            )
            .scalars()
            .all()
        )
    for delivery_id in rows:
        try:
            asyncio.create_task(_deliver_one(delivery_id))
        except RuntimeError:
            break
    if rows:
        logger.info("恢复 %s 条中断的 Webhook 投递", len(rows))
    return len(rows)
