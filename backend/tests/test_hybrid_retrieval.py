"""混合检索（BM25 + 向量，RRF）测试"""
import pytest

from app.models.knowledge import KnowledgeDocument

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_tokenize_chinese_bigram_and_words():
    from app.services.keyword_index import tokenize

    # 英文/数字按单词切分，中文按重叠二元组切分（顺序不影响 FTS5 匹配）
    assert tokenize("退款政策 Hybrid Retrieval") == "hybrid retrieval 退款 款政 政策"
    # 单字中文保留为独立词元
    assert tokenize("退") == "退"


async def test_keyword_index_chinese_recall_and_scope():
    from app.services import keyword_index

    await keyword_index.index_document(
        "h101",
        ["退款政策：七天无理由退款，请联系客服。", "发货时间：48 小时内发货。"],
        filename="policy.md",
    )
    await keyword_index.index_document(
        "h202", ["退款到账需要三个工作日。"], filename="faq.md"
    )
    try:
        # 两字中文查询即可命中（重叠二元组索引）
        results = await keyword_index.search("退款", top_k=5)
        assert {r["doc_id"] for r in results} == {"h101", "h202"}

        # 按文档范围过滤：只返回指定文档的片段
        scoped = await keyword_index.search("退款", doc_ids=["h202"])
        assert [r["doc_id"] for r in scoped] == ["h202"]
        assert scoped[0]["chunk_index"] == 0
        assert "退款" in scoped[0]["content"]

        # 空文档列表 / 空查询直接返回空结果
        assert await keyword_index.search("退款", doc_ids=[]) == []
        assert await keyword_index.search("   ") == []
    finally:
        await keyword_index.delete_document("h101")
        await keyword_index.delete_document("h202")


async def test_rrf_fusion_prefers_both_channels():
    from app.services import rag

    vector = [
        {"content": "B", "doc_id": "1", "chunk_index": 1, "filename": "a.md", "score": 0.9},
        {"content": "A", "doc_id": "1", "chunk_index": 0, "filename": "a.md", "score": 0.8},
    ]
    keyword = [
        {"content": "C", "doc_id": "2", "chunk_index": 0, "filename": "c.md", "score": 1.5},
        {"content": "B", "doc_id": "1", "chunk_index": 1, "filename": "a.md", "score": 1.0},
    ]

    fused = rag._rrf_fuse(vector, keyword, 3)

    # 两路都命中的 B 排第一且去重；单路排名第一的 C 次之（0.5 封顶），A 再次
    assert [f["content"] for f in fused] == ["B", "C", "A"]
    assert len(fused) == 3
    assert fused[0]["score"] == 0.9919
    assert fused[1]["score"] == 0.5
    assert fused[2]["score"] == 0.4919
    # 片段标识保留，便于按 doc_id:chunk_index 去重
    assert fused[0]["chunk_index"] == 1


async def test_rag_search_fuses_vector_and_keyword(monkeypatch):
    from app.services import rag

    async def fake_vector(query, top_k, doc_ids):
        assert top_k >= 10  # 单路先多召回候选，再融合取 top_k
        return [{"content": "向量命中", "doc_id": "1", "chunk_index": 0,
                 "filename": "a.md", "score": 0.9}]

    async def fake_keyword(query, top_k=3, doc_ids=None):
        assert top_k >= 10
        return [{"content": "关键词命中", "doc_id": "2", "chunk_index": 0,
                 "filename": "b.md", "score": 2.0}]

    monkeypatch.setattr(rag, "_vector_search", fake_vector)
    monkeypatch.setattr(rag.keyword_index, "search", fake_keyword)

    trace: dict = {}
    results = await rag.search("退款", top_k=2, trace=trace)
    assert {r["doc_id"] for r in results} == {"1", "2"}
    assert all(r["score"] == 0.5 for r in results)
    # 链路 trace：两路都命中，融合后返回 2 条
    assert trace["strategy"] == "hybrid"
    assert trace["vector_hits"] == 1 and trace["keyword_hits"] == 1
    assert trace["fused_hits"] == 2 and trace["returned"] == 2
    assert trace["elapsed_ms"] >= 0


async def test_rag_search_falls_back_to_vector_when_keyword_fails(monkeypatch):
    from app.services import rag

    async def fake_vector(query, top_k, doc_ids):
        return [{"content": "向量命中", "doc_id": "1", "chunk_index": 0,
                 "filename": "a.md", "score": 0.9}]

    async def broken_keyword(*args, **kwargs):
        raise RuntimeError("fts unavailable")

    monkeypatch.setattr(rag, "_vector_search", fake_vector)
    monkeypatch.setattr(rag.keyword_index, "search", broken_keyword)

    trace: dict = {}
    results = await rag.search("问题", top_k=1, trace=trace)
    assert len(results) == 1
    assert results[0]["doc_id"] == "1"
    assert results[0]["score"] == 0.5
    assert trace["strategy"] == "vector"
    assert trace["reason"] == "keyword_error"
    assert trace["returned"] == 1


async def test_ensure_synced_backfills_existing_documents(db):
    from app.services import keyword_index

    doc = KnowledgeDocument(
        filename="hist.md", content="历史文档：支持混合检索能力。", file_type="md"
    )
    db.add(doc)
    await db.commit()
    try:
        await keyword_index.ensure_synced()
        results = await keyword_index.search("混合检索", doc_ids=[str(doc.id)])
        assert results
        assert results[0]["doc_id"] == str(doc.id)
        assert results[0]["content"] == "历史文档：支持混合检索能力。"
    finally:
        await keyword_index.delete_document(str(doc.id))
        await db.delete(doc)
        await db.commit()
