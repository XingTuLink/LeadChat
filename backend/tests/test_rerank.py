"""可选 HTTP Rerank 测试（v0.7.3）

覆盖：
- 未配置时保持 RRF 原顺序
- 按接口返回分数重排、0~1 分保留、非 0~1 分 min-max 归一
- 接口返回条数不足时按 RRF 顺序补齐
- 请求异常 / 空结果 / 非法响应时回退 RRF
- RAG 检索链路集成：启用重排后返回顺序改变
"""
import pytest

from app.config import settings
from app.services import keyword_index, rag, reranker

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _items() -> list[dict]:
    return [
        {"content": "片段0", "doc_id": "d0", "chunk_index": 0, "score": 0.5},
        {"content": "片段1", "doc_id": "d1", "chunk_index": 1, "score": 0.4},
        {"content": "片段2", "doc_id": "d2", "chunk_index": 2, "score": 0.3},
        {"content": "片段3", "doc_id": "d3", "chunk_index": 3, "score": 0.2},
    ]


async def test_rerank_disabled_keeps_rrf_order(monkeypatch):
    monkeypatch.setattr(settings, "rerank_api_url", "")
    out = await reranker.rerank("退款", _items(), 3)
    assert [x["doc_id"] for x in out] == ["d0", "d1", "d2"]


async def test_rerank_reorders_and_keeps_unit_scores(monkeypatch):
    monkeypatch.setattr(settings, "rerank_api_url", "http://mock/rerank")

    async def fake_request(query, documents, top_n):
        assert top_n == 3
        return [
            {"index": 2, "relevance_score": 0.9},
            {"index": 0, "relevance_score": 0.8},
            {"index": 1, "relevance_score": 0.1},
        ]

    monkeypatch.setattr(reranker, "_request_rerank", fake_request)
    out = await reranker.rerank("退款", _items(), 3)
    assert [x["doc_id"] for x in out] == ["d2", "d0", "d1"]
    assert [x["score"] for x in out] == [0.9, 0.8, 0.1]


async def test_rerank_normalizes_non_unit_scores(monkeypatch):
    monkeypatch.setattr(settings, "rerank_api_url", "http://mock/rerank")

    async def fake_request(query, documents, top_n):
        return [
            {"index": 1, "score": 1.0},
            {"index": 0, "score": 5.0},
            {"index": 3, "score": 3.0},
        ]

    monkeypatch.setattr(reranker, "_request_rerank", fake_request)
    out = await reranker.rerank("退款", _items(), 3)
    assert [x["doc_id"] for x in out] == ["d0", "d3", "d1"]
    assert [x["score"] for x in out] == [1.0, 0.5, 0.0]


async def test_rerank_fills_missing_with_rrf_order(monkeypatch):
    monkeypatch.setattr(settings, "rerank_api_url", "http://mock/rerank")

    async def fake_request(query, documents, top_n):
        return [{"index": 2, "relevance_score": 0.95}]

    monkeypatch.setattr(reranker, "_request_rerank", fake_request)
    out = await reranker.rerank("退款", _items(), 3)
    assert [x["doc_id"] for x in out] == ["d2", "d0", "d1"]


@pytest.mark.parametrize("bad_results", [RuntimeError("boom"), [], [{"index": "x"}]])
async def test_rerank_falls_back_on_failure_or_invalid(monkeypatch, bad_results):
    monkeypatch.setattr(settings, "rerank_api_url", "http://mock/rerank")

    async def fake_request(query, documents, top_n):
        if isinstance(bad_results, Exception):
            raise bad_results
        return bad_results

    monkeypatch.setattr(reranker, "_request_rerank", fake_request)
    out = await reranker.rerank("退款", _items(), 3)
    assert [x["doc_id"] for x in out] == ["d0", "d1", "d2"]


async def test_rerank_duplicate_and_out_of_range_indices(monkeypatch):
    monkeypatch.setattr(settings, "rerank_api_url", "http://mock/rerank")

    async def fake_request(query, documents, top_n):
        return [
            {"index": 1, "relevance_score": 0.9},
            {"index": 1, "relevance_score": 0.8},
            {"index": 99, "relevance_score": 0.99},
            {"index": -1, "relevance_score": 0.99},
        ]

    monkeypatch.setattr(reranker, "_request_rerank", fake_request)
    out = await reranker.rerank("退款", _items(), 3)
    assert [x["doc_id"] for x in out] == ["d1", "d0", "d2"]


async def test_rag_search_applies_rerank(monkeypatch):
    monkeypatch.setattr(settings, "rerank_api_url", "http://mock/rerank")

    async def fake_vector(query, top_k, doc_ids):
        return [
            {"content": "A", "doc_id": "a", "chunk_index": 0, "score": 0.9},
            {"content": "B", "doc_id": "b", "chunk_index": 0, "score": 0.8},
            {"content": "C", "doc_id": "c", "chunk_index": 0, "score": 0.7},
        ]

    async def fake_keyword(query, top_k, doc_ids=None):
        return []

    async def fake_request(query, documents, top_n):
        return [
            {"index": 2, "relevance_score": 0.95},
            {"index": 0, "relevance_score": 0.60},
            {"index": 1, "relevance_score": 0.10},
        ]

    monkeypatch.setattr(rag, "_vector_search", fake_vector)
    monkeypatch.setattr(keyword_index, "search", fake_keyword)
    monkeypatch.setattr(reranker, "_request_rerank", fake_request)

    trace: dict = {}
    out = await rag.search("问题", top_k=2, trace=trace)
    assert [x["doc_id"] for x in out] == ["c", "a"]
    assert [x["score"] for x in out] == [0.95, 0.6]
    assert trace["strategy"] == "hybrid+rerank"
    assert trace["rerank_status"] == "applied"
