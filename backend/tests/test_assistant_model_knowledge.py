"""助手独立模型与知识库配置（v0.6.4）测试"""
import json

import pytest
from sqlalchemy import select

from app.models.assistant import Assistant
from app.models.knowledge import KnowledgeDocument

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_assistant_model_and_knowledge_config_roundtrip(client, admin_headers):
    # 准备一个非激活模型（全局激活模型由 conftest 播种）
    resp = await client.post("/api/models", headers=admin_headers, json={
        "id": "assist-model", "name": "助手专用模型", "provider": "openai",
        "model_name": "gpt-assist", "api_key": "sk-test-assist-123456",
        "is_active": False,
    })
    assert resp.status_code == 201, resp.text

    resp = await client.post("/api/assistants", headers=admin_headers, json={
        "id": "cfg-assist", "name": "配置测试助手", "scenario": "general",
        "model_config": {"model_id": "assist-model"},
        "knowledge_config": {"scope": "only"},
    })
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["model_config"] == {"model_id": "assist-model"}
    assert body["knowledge_config"] == {"scope": "only"}

    # 创建后读取仍保持配置
    resp = await client.get("/api/assistants/cfg-assist", headers=admin_headers)
    assert resp.json()["model_config"] == {"model_id": "assist-model"}
    assert resp.json()["knowledge_config"] == {"scope": "only"}

    # 非法模型 ID / 历史 scope 值归一化：回退继承全局
    resp = await client.put("/api/assistants/cfg-assist", headers=admin_headers, json={
        "model_config": {"model_id": "Bad ID!"},
        "knowledge_config": {"scope": "global"},
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["model_config"] == {}
    assert body["knowledge_config"] == {"scope": "inherit"}


async def test_allowed_doc_ids_by_scope(db):
    from app.services import chat_engine

    assistant = Assistant(
        id="kb-scope-assist", name="知识范围助手", scenario="general", status="active",
    )
    db.add(assistant)
    db.add_all([
        KnowledgeDocument(filename="global.md", content="g", file_type="md", assistant_id=None),
        KnowledgeDocument(filename="own.md", content="o", file_type="md", assistant_id="kb-scope-assist"),
        KnowledgeDocument(filename="other.md", content="x", file_type="md", assistant_id="other-assist"),
    ])
    await db.commit()

    rows = (await db.execute(select(KnowledgeDocument))).scalars().all()
    by_name = {r.filename: str(r.id) for r in rows}

    # inherit（默认）：全局共享 + 本助手文档
    assistant.knowledge_config = json.dumps({"scope": "inherit"})
    ids = set(await chat_engine._allowed_doc_ids(db, assistant))
    assert ids == {by_name["global.md"], by_name["own.md"]}

    # only：仅本助手文档
    assistant.knowledge_config = json.dumps({"scope": "only"})
    ids = set(await chat_engine._allowed_doc_ids(db, assistant))
    assert ids == {by_name["own.md"]}


async def test_resolve_model_cfg_prefers_assistant_model(db):
    from app.services import chat_engine, model_store

    await model_store.create_model(db, {
        "id": "resolve-model", "name": "解析模型", "provider": "openai",
        "model_name": "gpt-resolve", "api_key": "sk-test-resolve-123456",
        "is_active": False,
    })
    assistant = Assistant(
        id="model-scope-assist", name="模型范围助手", scenario="general", status="active",
    )
    db.add(assistant)
    await db.commit()

    assistant.model_config = json.dumps({"model_id": "resolve-model"})
    cfg = await chat_engine._resolve_model_cfg(db, assistant)
    assert cfg["id"] == "resolve-model"

    # 指定模型被删除/不存在 → 回退全局激活模型
    assistant.model_config = json.dumps({"model_id": "missing-model"})
    cfg = await chat_engine._resolve_model_cfg(db, assistant)
    assert cfg["id"] == "test-active-model"


async def test_rag_search_passes_doc_filter(monkeypatch):
    from app.services import rag

    calls: dict = {}

    class FakeCollection:
        def count(self):
            return 8

        def query(self, **kwargs):
            calls.update(kwargs)
            return {
                "documents": [["片段"]],
                "metadatas": [[{"doc_id": "1", "filename": "a.md"}]],
                "distances": [[0.2]],
            }

    monkeypatch.setattr(rag, "_get_collection", lambda: FakeCollection())
    results = await rag.search("问题", doc_ids=["1", "2"])
    assert calls["where"] == {"doc_id": {"$in": ["1", "2"]}}
    assert results[0]["doc_id"] == "1"

    # 未限定文档时不带过滤条件
    calls.clear()
    await rag.search("问题")
    assert "where" not in calls

    # 空文档列表直接返回空结果，不触发检索
    calls.clear()
    assert await rag.search("问题", doc_ids=[]) == []
    assert calls == {}
