"""上下文生命周期测试（v0.7.6）

覆盖：创建对话时安全清洗与 URL 脱敏；对话结束后清理上下文，避免页面信息长期残留。
"""
import json

import pytest

from app.models.conversation import Conversation

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_close_conversation_clears_context(client, admin_headers, db):
    resp = await client.post(
        "/api/chat/conversation",
        json={
            "visitor_id": "visitor-ctx",
            "context": {
                "order_id": "O-1",
                "page_url": "https://example.com/p?token=abc&plan=pro#access_token=x",
                "password": "should-be-dropped",
            },
        },
    )
    assert resp.status_code == 200, resp.text
    conversation_id = resp.json()["conversation_id"]

    db.expire_all()
    conv = await db.get(Conversation, conversation_id)
    assert conv is not None and conv.context_json
    stored = json.loads(conv.context_json)
    assert stored["order_id"] == "O-1"
    assert stored["page_url"] == "https://example.com/p?plan=pro"
    assert "password" not in stored

    closed = await client.put(
        f"/api/chat/conversations/{conversation_id}/close", headers=admin_headers
    )
    assert closed.status_code == 200, closed.text

    db.expire_all()
    conv = await db.get(Conversation, conversation_id)
    assert conv.status == "closed"
    # 上下文生命周期止于对话结束
    assert conv.context_json is None

    await db.delete(conv)
    await db.commit()
