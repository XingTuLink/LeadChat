"""参考来源可见性开关测试

覆盖：
- ui_config.show_sources 只在关闭时落库，读回默认展示
- 关闭后对话响应不返回 sources，Prompt 不再要求标注引用
- 关闭后访客读取历史消息看不到 sources，管理端仍可见
- /api/widget/config 下发 show_sources，挂件据此不渲染来源
"""
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")

HIDE_SOURCES_ID = "hide-src"


def fake_sources() -> list[dict]:
    return [
        {"content": "内部定价政策：企业版按年付费。", "doc_id": "1", "chunk_index": 0,
         "filename": "internal.md", "score": 0.9},
    ]


def patch_rag(monkeypatch):
    async def fake_rag(query, top_k=None, doc_ids=None, trace=None):
        if trace is not None:
            trace.update(strategy="hybrid", vector_hits=1, keyword_hits=0,
                         fused_hits=1, returned=1, elapsed_ms=0.8)
        return fake_sources()

    monkeypatch.setattr("app.services.rag.search", fake_rag)


async def test_sanitize_show_sources_only_stores_disabled():
    from app.services.assistant_store import sanitize_ui_config

    # 默认展示：true 不落库（保持继承链干净）
    assert sanitize_ui_config({"show_sources": True}) == {}
    # 关闭时落库为严格布尔值，兼容字符串写法
    assert sanitize_ui_config({"show_sources": False}) == {"show_sources": False}
    assert sanitize_ui_config({"show_sources": "false"}) == {"show_sources": False}
    assert sanitize_ui_config({"show_sources": "true"}) == {}


async def test_hide_sources_assistant(client, admin_headers, monkeypatch):
    resp = await client.post("/api/assistants", headers=admin_headers, json={
        "id": HIDE_SOURCES_ID, "name": "内部助手", "scenario": "general",
        "ui_config": {"show_sources": False},
    })
    assert resp.status_code in (201, 400), resp.text  # 400 = 已存在（重复运行）
    resp = await client.get(f"/api/assistants/{HIDE_SOURCES_ID}", headers=admin_headers)
    assert resp.json()["ui_config"]["show_sources"] is False

    # 挂件公开配置下发 show_sources=False，挂件据此不渲染来源
    resp = await client.get(f"/api/widget/config?assistant={HIDE_SOURCES_ID}")
    assert resp.json()["show_sources"] is False

    patch_rag(monkeypatch)
    captured: dict = {}

    async def fake_llm(messages, **kwargs):
        captured["messages"] = messages
        return "企业版按年付费。"

    monkeypatch.setattr("app.services.llm.chat_completion", fake_llm)

    resp = await client.post("/api/chat/message", json={
        "message": "企业版怎么收费？", "assistant_id": HIDE_SOURCES_ID,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["assistant_id"] == HIDE_SOURCES_ID
    # 不给访客返回 sources，但检索统计仍保留
    assert data["sources"] == []
    assert data["retrieval"]["strategy"] == "hybrid"

    # 资料仍注入 Prompt，但要求不编号、不标注引用、不提及文件名
    system_prompt = captured["messages"][0]["content"]
    assert "内部定价政策" in system_prompt
    assert "[1] (来源: internal.md)" not in system_prompt
    assert "不要标注 [数字] 引用编号" in system_prompt

    # 访客读取历史：sources 被隐藏
    conv_id = data["conversation_id"]
    hist = await client.get(f"/api/chat/conversations/{conv_id}/messages")
    visitor_msg = hist.json()["messages"][-1]
    assert visitor_msg["role"] == "assistant"
    assert visitor_msg["sources"] is None

    # 管理端读取同一接口：引用仍完整（编号 + 文件名）
    hist = await client.get(
        f"/api/chat/conversations/{conv_id}/messages", headers=admin_headers
    )
    admin_msg = hist.json()["messages"][-1]
    assert admin_msg["sources"][0]["citation"] == 1
    assert admin_msg["sources"][0]["filename"] == "internal.md"

    # 清理：删除测试助手
    await client.delete(f"/api/assistants/{HIDE_SOURCES_ID}", headers=admin_headers)


async def test_default_assistant_keeps_sources_visible(client, monkeypatch):
    resp = await client.get("/api/widget/config")
    assert resp.json()["show_sources"] is True

    patch_rag(monkeypatch)

    async def fake_llm(messages, **kwargs):
        return "答复 [1]。"

    monkeypatch.setattr("app.services.llm.chat_completion", fake_llm)

    resp = await client.post("/api/chat/message", json={"message": "收费?"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["assistant_id"] == "default"
    assert data["sources"][0]["citation"] == 1
