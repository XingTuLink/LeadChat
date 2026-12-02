"""IM 渠道接入测试（P0）

覆盖：
- 密钥 AES-GCM 加解密与掩码
- 渠道目录 / 配置保存：接口与数据库都不出现明文密钥
- 入站分发：去重、会话上下文连续、停用不响应、白名单、失败日志
- 外部会话映射列表 / 重置
LLM / RAG / 渠道发送全部打桩，不发真实网络请求。
"""
import pytest
from sqlalchemy import func, select

from app.channels.base import DeliveryRejectedError, InboundMessage, SendResult
from app.database import AsyncSessionLocal
from app.models.channel import IMSession
from app.models.message import Message
from app.services import im_dispatch, secret_box

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(autouse=True)
def _patch_rag(monkeypatch):
    async def fake_search(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.rag.search", fake_search)


@pytest.fixture
def _patch_llm(monkeypatch):
    async def fake_chat(messages, **kwargs):
        return "这是渠道测试回答"

    monkeypatch.setattr("app.services.llm.chat_completion", fake_chat)


class FakeAdapter:
    """替代真实平台适配器：记录发出的消息，可按需模拟发送失败。"""

    channel = "wecom"

    def __init__(self):
        self.sent = []
        self.fail: Exception | None = None

    async def send_text(self, out):
        if self.fail:
            raise self.fail
        self.sent.append(out)
        return SendResult(ok=True)


@pytest.fixture
def fake_adapter(monkeypatch):
    adapter = FakeAdapter()

    async def fake_get_or_create(channel, account_id="default"):
        return adapter

    monkeypatch.setattr("app.channels.manager.get_or_create", fake_get_or_create)
    return adapter


async def _enable_wecom(client, admin_headers, senders: str = "") -> None:
    resp = await client.put("/api/channels/wecom", headers=admin_headers, json={
        "enabled": True,
        "config": {"corp_id": "ww-test", "agent_id": "1000001", "allowed_senders": senders},
        "secrets": {
            "secret": "super-secret-token",
            "token": "tok-1234",
            "encoding_aes_key": "a" * 43,
        },
    })
    assert resp.status_code == 200, resp.text


def _msg(text: str, message_id: str, chat_id: str = "user-1") -> InboundMessage:
    return InboundMessage(
        channel="wecom",
        account_id="default",
        external_chat_id=chat_id,
        sender_id=chat_id,
        message_id=message_id,
        text=text,
    )


# ---------------------------------------------------------------- 密钥

async def test_secret_box_roundtrip():
    data = {"secret": "super-secret-token", "encoding_aes_key": "abcd" * 10 + "abc"}
    token = secret_box.encrypt_json(data)
    assert token.startswith("v1:")
    assert "super-secret-token" not in token
    assert secret_box.decrypt_json(token) == data
    # 同一明文两次加密结果不同（随机 nonce）
    assert token != secret_box.encrypt_json(data)

    assert secret_box.mask_secret("super-secret-token") == "****oken"
    assert secret_box.mask_secret("abcd") == "****"
    assert secret_box.mask_secret("") == ""
    assert secret_box.decrypt_json("bad") == {}


# ---------------------------------------------------------------- 目录与配置

async def test_catalog_and_secret_masking(client, admin_headers, db):
    resp = await client.get("/api/channels", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    channels = {c["channel"]: c for c in resp.json()["channels"]}
    assert set(channels) == {"wecom"}
    assert channels["wecom"]["implemented"] is True
    # 密钥字段只给 configured / masked，不给值
    secret_fields = [f for f in channels["wecom"]["fields"] if f["secret"]]
    assert secret_fields and all(f["value"] == "" for f in secret_fields)

    plain = "super-secret-token"
    resp = await client.put("/api/channels/wecom", headers=admin_headers, json={
        "enabled": False,
        "config": {"corp_id": "ww-test", "agent_id": "1000001"},
        "secrets": {"secret": plain, "token": "tok-1234", "encoding_aes_key": "a" * 43},
    })
    assert resp.status_code == 200, resp.text
    assert plain not in resp.text
    fields = {f["key"]: f for f in resp.json()["fields"]}
    assert fields["secret"]["configured"] is True
    assert fields["secret"]["masked"] == "****oken"
    assert fields["secret"]["value"] == ""
    assert fields["corp_id"]["value"] == "ww-test"

    # 落库为密文：数据库里查不到明文
    from app.models.channel import ChannelConfig

    row = await db.get(ChannelConfig, ("wecom", "default"))
    assert row is not None and row.secrets_enc
    assert plain not in row.secrets_enc
    assert "tok-1234" not in row.secrets_enc
    # 回传掩码不应覆盖原密钥
    resp = await client.put("/api/channels/wecom", headers=admin_headers, json={
        "secrets": {"secret": "****oken"},
    })
    assert resp.status_code == 200
    assert secret_box.decrypt_json(
        (await db.get(ChannelConfig, ("wecom", "default"))).secrets_enc
    )["secret"] == plain


async def test_redact_never_leaks_secret():
    from app.services.channel_store import redact

    text = "failed secret=super-secret-token token:tok-1234 code=123"
    cleaned = redact(text, ["super-secret-token"])
    assert "super-secret-token" not in cleaned
    assert "secret=***" in cleaned
    assert "tok-1234" not in cleaned


# ---------------------------------------------------------------- 入站分发

async def test_dedup_and_context(
    client, admin_headers, _patch_llm, fake_adapter
):
    await _enable_wecom(client, admin_headers)

    await im_dispatch.handle_inbound(_msg("你好", "m-1", "chat-a"))
    assert len(fake_adapter.sent) == 1
    assert fake_adapter.sent[0].text == "这是渠道测试回答"
    assert fake_adapter.sent[0].external_chat_id == "chat-a"

    # 重复回调：同一 message_id 只回答一次
    await im_dispatch.handle_inbound(_msg("你好", "m-1", "chat-a"))
    assert len(fake_adapter.sent) == 1

    # 第二条消息：同一外部会话复用同一个 conversation_id
    await im_dispatch.handle_inbound(_msg("继续问", "m-2", "chat-a"))
    assert len(fake_adapter.sent) == 2

    async with AsyncSessionLocal() as session:
        sessions = list(
            (
                await session.execute(
                    select(IMSession).where(IMSession.external_chat_id == "chat-a")
                )
            ).scalars().all()
        )
        assert len(sessions) == 1
        conversation_id = sessions[0].conversation_id
        assert sessions[0].message_count == 2
        count = (
            await session.execute(
                select(func.count()).select_from(Message).where(
                    Message.conversation_id == conversation_id
                )
            )
        ).scalar()
    # 两轮 = 2 条用户消息 + 2 条助手回复
    assert count == 4


async def test_disabled_channel_ignored(
    client, admin_headers, _patch_llm, fake_adapter
):
    await _enable_wecom(client, admin_headers)
    await client.post("/api/channels/wecom/disable", headers=admin_headers)

    await im_dispatch.handle_inbound(_msg("停用后不应回答", "m-off", "chat-off"))
    assert fake_adapter.sent == []


async def test_send_failure_logged_and_whitelist(
    client, admin_headers, _patch_llm, fake_adapter
):
    await _enable_wecom(client, admin_headers, senders="chat-fail")

    fake_adapter.fail = DeliveryRejectedError("平台拒绝发送（测试）")
    await im_dispatch.handle_inbound(_msg("会失败", "m-fail", "chat-fail"))

    resp = await client.get(
        "/api/channels/wecom/logs",
        params={"status": "failed"},
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    logs = resp.json()["logs"]
    assert logs and logs[0]["status"] == "failed"
    assert logs[0]["error_type"] == "rejected"
    assert "平台拒绝发送" in logs[0]["message"]

    # 白名单外的发送者被忽略且不回复
    fake_adapter.fail = None
    await im_dispatch.handle_inbound(_msg("不在白名单", "m-denied", "chat-other"))
    assert fake_adapter.sent == []


async def test_im_sessions_list_and_reset(
    client, admin_headers, _patch_llm, fake_adapter
):
    await _enable_wecom(client, admin_headers)
    await im_dispatch.handle_inbound(_msg("会话映射", "m-session", "chat-session"))

    resp = await client.get(
        "/api/im-sessions", params={"channel": "wecom"}, headers=admin_headers
    )
    assert resp.status_code == 200, resp.text
    sessions = [s for s in resp.json()["sessions"] if s["external_chat_id"] == "chat-session"]
    assert len(sessions) == 1
    session_id = sessions[0]["id"]

    resp = await client.delete(f"/api/im-sessions/{session_id}", headers=admin_headers)
    assert resp.status_code == 200
    resp = await client.get(
        "/api/im-sessions", params={"channel": "wecom"}, headers=admin_headers
    )
    assert all(
        s["external_chat_id"] != "chat-session" for s in resp.json()["sessions"]
    )


async def test_unknown_or_removed_channel_webhook_404(client):
    resp = await client.post(
        "/api/channels/nope/webhook/default", json={"text": "hi"}
    )
    assert resp.status_code == 404
    # 本地模拟渠道已移除，回调地址同样 404
    resp = await client.post(
        "/api/channels/mock/webhook/default", json={"text": "hi"}
    )
    assert resp.status_code == 404
