"""引用展示与检索链路测试（v0.7.7）

覆盖：sources 引用编号与 Prompt 编号对齐、落库后可读回、retrieval trace 随响应返回。
"""
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_chat_sources_have_citations_and_retrieval_trace(client, monkeypatch):
    captured: dict = {}

    async def fake_rag(query, top_k=None, doc_ids=None, trace=None):
        if trace is not None:
            trace.update(
                strategy="hybrid",
                vector_hits=2,
                keyword_hits=1,
                fused_hits=2,
                returned=2,
                elapsed_ms=1.5,
            )
        return [
            {"content": "退款政策：七天无理由", "doc_id": "1", "chunk_index": 0,
             "filename": "policy.md", "score": 1.0},
            {"content": "退款到账需要三个工作日", "doc_id": "2", "chunk_index": 0,
             "filename": "faq.md", "score": 0.5},
        ]

    async def fake_llm(messages, **kwargs):
        captured["messages"] = messages
        return "退款政策是七天无理由 [1]。"

    monkeypatch.setattr("app.services.rag.search", fake_rag)
    monkeypatch.setattr("app.services.llm.chat_completion", fake_llm)

    resp = await client.post("/api/chat/message", json={"message": "退款政策"})
    assert resp.status_code == 200, resp.text
    data = resp.json()

    # 引用编号与 Prompt 中的 [n] 对齐
    assert [s["citation"] for s in data["sources"]] == [1, 2]
    assert [s["filename"] for s in data["sources"]] == ["policy.md", "faq.md"]
    # 检索链路统计随响应返回
    assert data["retrieval"]["strategy"] == "hybrid"
    assert data["retrieval"]["vector_hits"] == 2
    assert data["retrieval"]["returned"] == 2

    system_prompt = captured["messages"][0]["content"]
    assert "[1] (来源: policy.md)" in system_prompt
    assert "[2] (来源: faq.md)" in system_prompt
    assert "请在对应句子末尾用 [1]、[2] 标注来源编号" in system_prompt

    # 落库后历史消息仍保留引用编号，历史回看展示稳定
    hist = await client.get(
        f"/api/chat/conversations/{data['conversation_id']}/messages"
    )
    assert hist.status_code == 200
    assistant = hist.json()["messages"][-1]
    assert [s["citation"] for s in assistant["sources"]] == [1, 2]
