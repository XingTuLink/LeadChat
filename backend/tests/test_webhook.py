"""Webhook 事件推送测试（v0.6.4）

覆盖：
- 配置规范化（URL 校验、事件白名单、关闭/无效不落库）
- 事件信封与投递记录：显式建对话、隐式建对话补发、首条消息、手动关闭
- 订阅过滤：未订阅事件不产生记录；重复关闭不重复投递
- 投递重试：HTTP 失败指数退避后成功 / 全部失败标 failed
LLM/RAG 全部打桩，投递执行打桩，不发真实网络请求。
"""
import asyncio
import json

import pytest

from app.services import assistant_store, webhook

pytestmark = pytest.mark.asyncio(loop_scope="session")

WH_URL = "https://example.com/hooks/leadchat"


@pytest.fixture(autouse=True)
def _patch_rag(monkeypatch):
    async def fake_rag_search(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.rag.search", fake_rag_search)


async def _drain_tasks(ticks: int = 6):
    """让 create_task 排出去的投递任务有机会跑完（投递含多次 DB 提交）"""
    for _ in range(ticks):
        await asyncio.sleep(0.05)


async def _list_deliveries(client, admin_headers, assistant_id):
    resp = await client.get(
        "/api/webhooks/deliveries",
        params={"assistant_id": assistant_id, "page_size": 100},
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["deliveries"]


# ---------- 配置规范化 ----------

async def test_normalize_webhook_config():
    assert assistant_store.normalize_webhook_config(None)["enabled"] is False

    ok = assistant_store.normalize_webhook_config(
        {"enabled": True, "url": "  " + WH_URL + "  ",
         "events": ["conversation.created", "bad.event", "conversation.created"]}
    )
    assert ok == {"enabled": True, "url": WH_URL, "events": ["conversation.created"]}

    # 非 http(s) / 缺协议 URL 视为无效
    assert assistant_store.normalize_webhook_config(
        {"enabled": True, "url": "ftp://x"}
    )["enabled"] is False
    assert assistant_store.normalize_webhook_config(
        {"enabled": True, "url": ""}
    )["enabled"] is False
    # 显式关闭
    assert assistant_store.normalize_webhook_config(
        {"enabled": False, "url": WH_URL}
    )["enabled"] is False
    # 空事件列表 = 订阅全部（原样保留空列表）
    all_ev = assistant_store.normalize_webhook_config(
        {"enabled": True, "url": WH_URL, "events": []}
    )
    assert all_ev["events"] == []


async def test_webhook_config_roundtrip_and_empty_not_persisted(client, admin_headers):
    resp = await client.post("/api/assistants", headers=admin_headers, json={
        "id": "wh-cfg", "name": "推送助手", "scenario": "general",
        "webhook_config": {"enabled": True, "url": WH_URL, "events": ["conversation.closed"]},
    })
    assert resp.status_code == 201, resp.text
    cfg = resp.json()["webhook_config"]
    assert cfg["enabled"] is True and cfg["url"] == WH_URL
    assert cfg["events"] == ["conversation.closed"]

    # 关闭后列置空：再读回默认配置
    resp = await client.put("/api/assistants/wh-cfg", headers=admin_headers, json={
        "webhook_config": {"enabled": False, "url": WH_URL},
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["webhook_config"]["enabled"] is False


# ---------- 事件投递端到端（投递执行打桩为立即成功） ----------

@pytest.fixture
def _stub_delivery(monkeypatch):
    """把真实 HTTP 投递替换为：pending 记录直接标记 success"""
    async def fake_deliver(delivery_id):
        async with webhook.AsyncSessionLocal() as session:
            row = await session.get(webhook.WebhookDelivery, delivery_id)
            if row and row.status == "pending":
                row.status = "success"
                row.attempts = 1
                row.http_status = 200
                row.delivered_at = webhook.datetime.now()
                await session.commit()

    monkeypatch.setattr(webhook, "_deliver_one", fake_deliver)


async def _create_webhook_assistant(client, admin_headers, assistant_id, events=None):
    resp = await client.post("/api/assistants", headers=admin_headers, json={
        "id": assistant_id, "name": "推送助手-" + assistant_id, "scenario": "general",
        "webhook_config": {"enabled": True, "url": WH_URL + "/" + assistant_id,
                           "events": events or []},
    })
    assert resp.status_code == 201, resp.text


async def test_explicit_conversation_created_event(client, admin_headers, _stub_delivery):
    aid = "wh-explicit"
    await _create_webhook_assistant(client, admin_headers, aid)
    resp = await client.post("/api/chat/conversation", json={
        "visitor_id": "v-wh-1", "assistant_id": aid,
        "context": {"page": "/pricing"},
    })
    assert resp.status_code == 200, resp.text
    conv_id = resp.json()["conversation_id"]

    await _drain_tasks()
    deliveries = await _list_deliveries(client, admin_headers, aid)
    assert len(deliveries) == 1
    d = deliveries[0]
    assert d["event"] == "conversation.created"
    assert d["conversation_id"] == conv_id
    assert d["status"] == "success" and d["attempts"] == 1
    assert d["target_url"] == WH_URL + "/" + aid

    # 列表不返回载荷，直连库校验事件信封
    async with webhook.AsyncSessionLocal() as session:
        row = await session.get(webhook.WebhookDelivery, d["id"])
        payload = json.loads(row.payload_json)
    assert payload["id"].startswith("evt_")
    assert payload["assistant_id"] == aid
    assert payload["data"]["visitor_id"] == "v-wh-1"
    assert payload["data"]["context"] == {"page": "/pricing"}


async def test_unsubscribed_event_no_delivery(client, admin_headers, _stub_delivery):
    aid = "wh-closed-only"
    # 只订阅关闭事件：创建对话不应产生投递
    await _create_webhook_assistant(client, admin_headers, aid, ["conversation.closed"])
    resp = await client.post("/api/chat/conversation", json={"assistant_id": aid})
    assert resp.status_code == 200
    conv_id = resp.json()["conversation_id"]
    await _drain_tasks()
    assert await _list_deliveries(client, admin_headers, aid) == []

    # 手动关闭 → 一条 conversation.closed；重复关闭不重复投递（关闭为管理端接口）
    resp = await client.put(f"/api/chat/conversations/{conv_id}/close",
                            headers=admin_headers)
    assert resp.status_code == 200
    await client.put(f"/api/chat/conversations/{conv_id}/close",
                     headers=admin_headers)
    await _drain_tasks()
    deliveries = await _list_deliveries(client, admin_headers, aid)
    assert [d["event"] for d in deliveries] == ["conversation.closed"]
    assert deliveries[0]["conversation_id"] == conv_id


async def test_implicit_create_and_first_message_events(client, admin_headers, monkeypatch, _stub_delivery):
    async def fake_stream(messages, **kwargs):
        for piece in ["你好", "，", "请问"]:
            yield piece

    monkeypatch.setattr("app.services.llm.chat_completion_stream", fake_stream)

    aid = "wh-stream"
    await _create_webhook_assistant(client, admin_headers, aid)
    async with client.stream(
        "POST", "/api/chat/message/stream",
        json={"message": "在吗", "assistant_id": aid, "visitor_id": "v-wh-2"},
    ) as resp:
        assert resp.status_code == 200
        await resp.aread()

    await _drain_tasks()
    deliveries = await _list_deliveries(client, admin_headers, aid)
    by_event = {d["event"]: d for d in deliveries}
    # 未调 /conversation 直接发消息：补发 created，且首条消息事件各一条
    assert set(by_event) == {"conversation.created", "conversation.first_message"}

    async with webhook.AsyncSessionLocal() as session:
        row = await session.get(
            webhook.WebhookDelivery, by_event["conversation.first_message"]["id"]
        )
        payload = json.loads(row.payload_json)
    assert payload["event"] == "conversation.first_message"
    assert payload["data"]["message"] == "在吗"
    assert payload["data"]["visitor_id"] == "v-wh-2"


async def test_webhook_disabled_emits_nothing(client, admin_headers, db):
    """未配置 webhook 的助手：对话全流程不留任何投递记录"""
    resp = await client.post("/api/chat/conversation", json={})
    conv_id = resp.json()["conversation_id"]
    await client.put(f"/api/chat/conversations/{conv_id}/close",
                     headers=admin_headers)
    await _drain_tasks()
    resp = await client.get("/api/webhooks/deliveries",
                            params={"assistant_id": "default"}, headers=admin_headers)
    assert resp.json()["deliveries"] == []


# ---------- 投递重试（假 HTTP 栈） ----------

class _FakeResponse:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text


class _FakeAsyncClient:
    """按调用次序返回状态码序列的假 httpx.AsyncClient"""
    status_sequence: list[int] = []
    calls = 0

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json=None):
        idx = min(type(self).calls, len(type(self).status_sequence) - 1)
        type(self).calls += 1
        return _FakeResponse(type(self).status_sequence[idx])


async def _seed_pending(assistant_id="wh-retry", event="data.collected"):
    envelope = webhook.build_envelope(event, assistant_id, "conv-x", {"k": "v"})
    delivery_id = await webhook._create_delivery(envelope, WH_URL + "/retry")
    return delivery_id


async def test_retry_then_success(client, monkeypatch):
    _FakeAsyncClient.status_sequence = [500, 500, 200]
    _FakeAsyncClient.calls = 0
    monkeypatch.setattr(webhook.httpx, "AsyncClient", _FakeAsyncClient)

    async def fast_sleep(_):
        return None

    monkeypatch.setattr(webhook.asyncio, "sleep", fast_sleep)

    delivery_id = await _seed_pending()
    await webhook._deliver_one(delivery_id)

    async with webhook.AsyncSessionLocal() as session:
        row = await session.get(webhook.WebhookDelivery, delivery_id)
        assert row.status == "success"
        assert row.attempts == 3
        assert row.http_status == 200
        assert row.delivered_at is not None


async def test_retry_exhausted_marks_failed(client, monkeypatch):
    _FakeAsyncClient.status_sequence = [500]
    _FakeAsyncClient.calls = 0
    monkeypatch.setattr(webhook.httpx, "AsyncClient", _FakeAsyncClient)

    async def fast_sleep(_):
        return None

    monkeypatch.setattr(webhook.asyncio, "sleep", fast_sleep)

    delivery_id = await _seed_pending("wh-fail")
    await webhook._deliver_one(delivery_id)

    async with webhook.AsyncSessionLocal() as session:
        row = await session.get(webhook.WebhookDelivery, delivery_id)
        assert row.status == "failed"
        assert row.attempts == webhook.MAX_ATTEMPTS
        assert "HTTP 500" in (row.error or "")
