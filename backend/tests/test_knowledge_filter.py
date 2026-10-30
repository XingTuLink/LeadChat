"""文档元数据过滤检索测试（v0.7.4）

覆盖：
- 文件类型 / 文件名模糊 / 归属助手 / 全局共享 / 上传日期范围过滤
- 条件组合（AND）、无匹配、基础 doc_ids 交集
- 调试检索接口的参数传递与非法组合校验
"""
from datetime import datetime

import pytest

from app.models.knowledge import KnowledgeDocument
from app.services import knowledge_filter

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _seed_documents(db) -> dict[str, KnowledgeDocument]:
    docs = {
        "global": KnowledgeDocument(
            filename="产品介绍.md", content="全局产品介绍", file_type="md",
            assistant_id=None, created_at=datetime(2026, 1, 10, 9, 0),
        ),
        "sales": KnowledgeDocument(
            filename="产品报价.pdf", content="销售报价", file_type="pdf",
            assistant_id="sales", created_at=datetime(2026, 2, 10, 9, 0),
        ),
        "support": KnowledgeDocument(
            filename="FAQ.txt", content="客服问答", file_type="txt",
            assistant_id="support", created_at=datetime(2026, 3, 10, 9, 0),
        ),
    }
    for doc in docs.values():
        db.add(doc)
    await db.commit()
    for doc in docs.values():
        await db.refresh(doc)
    return docs


async def _cleanup(db, docs: dict[str, KnowledgeDocument]):
    for doc in docs.values():
        await db.delete(doc)
    await db.commit()


async def test_resolve_doc_ids_by_metadata(db):
    from datetime import date

    docs = await _seed_documents(db)
    try:
        # 无条件：返回 None，表示检索全部文档
        assert await knowledge_filter.resolve_doc_ids(db) is None

        assert await knowledge_filter.resolve_doc_ids(db, file_type="pdf") == [
            str(docs["sales"].id)
        ]
        assert set(await knowledge_filter.resolve_doc_ids(db, filename="产品")) == {
            str(docs["global"].id), str(docs["sales"].id)
        }
        assert await knowledge_filter.resolve_doc_ids(db, assistant_id="support") == [
            str(docs["support"].id)
        ]
        global_ids = await knowledge_filter.resolve_doc_ids(db, global_only=True)
        # 测试库可能已有其它全局文档，只校验本次播种文档的归属关系
        assert str(docs["global"].id) in global_ids
        assert str(docs["sales"].id) not in global_ids
        assert str(docs["support"].id) not in global_ids
        assert await knowledge_filter.resolve_doc_ids(
            db, created_from=date(2026, 2, 1), created_to=date(2026, 2, 28)
        ) == [str(docs["sales"].id)]

        # 条件之间是 AND：pdf + support 无匹配
        assert await knowledge_filter.resolve_doc_ids(
            db, file_type="pdf", assistant_id="support"
        ) == []
        # 基础范围与元数据交集
        assert await knowledge_filter.resolve_doc_ids(
            db,
            base_doc_ids=[str(docs["global"].id), str(docs["support"].id)],
            file_type="txt",
        ) == [str(docs["support"].id)]
        # 空基础范围 / 非法 ID 直接返回空
        assert await knowledge_filter.resolve_doc_ids(db, base_doc_ids=[]) == []
        assert await knowledge_filter.resolve_doc_ids(db, base_doc_ids=["bad-id"]) == []
    finally:
        await _cleanup(db, docs)


async def test_search_api_passes_metadata_filters(client, admin_headers, db, monkeypatch):
    from app.routers import knowledge

    docs = await _seed_documents(db)
    captured: list[list[str] | None] = []

    async def fake_search(query, top_k=None, doc_ids=None, trace=None):
        captured.append(doc_ids)
        return []

    monkeypatch.setattr(knowledge.rag, "search", fake_search)
    try:
        resp = await client.get(
            "/api/knowledge/search",
            headers=admin_headers,
            params={"query": "产品", "file_type": "pdf"},
        )
        assert resp.status_code == 200, resp.text
        assert captured[-1] == [str(docs["sales"].id)]

        resp = await client.get(
            "/api/knowledge/search",
            headers=admin_headers,
            params={"query": "产品", "filename": "产品", "global_only": "true"},
        )
        assert resp.status_code == 200, resp.text
        assert str(docs["global"].id) in captured[-1]
        assert str(docs["sales"].id) not in captured[-1]
        assert str(docs["support"].id) not in captured[-1]

        # 不带过滤参数：doc_ids 为 None，检索全部
        resp = await client.get(
            "/api/knowledge/search", headers=admin_headers, params={"query": "产品"}
        )
        assert resp.status_code == 200, resp.text
        assert captured[-1] is None

        # 非法组合 / 非法日期范围
        resp = await client.get(
            "/api/knowledge/search",
            headers=admin_headers,
            params={"query": "产品", "assistant_id": "sales", "global_only": "true"},
        )
        assert resp.status_code == 400

        resp = await client.get(
            "/api/knowledge/search",
            headers=admin_headers,
            params={"query": "产品", "created_from": "2026-03-01",
                    "created_to": "2026-01-01"},
        )
        assert resp.status_code == 400
    finally:
        await _cleanup(db, docs)
