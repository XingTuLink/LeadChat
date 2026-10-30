"""RAG 检索服务：ChromaDB 向量检索 + BM25 关键词检索，RRF 混合排序

向量检索负责语义召回，关键词检索（SQLite FTS5）负责专有名词、型号、精确词召回；
两路结果按 RRF（Reciprocal Rank Fusion）融合，无需额外服务、离线可用。
调用方可传 trace dict 获取链路统计（策略、单路命中数、融合数、耗时、降级原因），
用于调试接口与日志观测，不影响返回结构。
"""
import asyncio
import logging
import threading
import time

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import settings
from app.services import keyword_index, reranker

logger = logging.getLogger("leadchat.rag")

COLLECTION_NAME = "knowledge_base"

# RRF 融合常数（score = Σ 1/(k + rank)），k 取经典默认值 60
RRF_K = 60
# 单路召回的候选数下限：先多召回再融合，避免只取 top_k 时漏掉另一路的互补结果
MIN_CANDIDATES = 10

_client = None
_collection = None
_init_lock = threading.Lock()


def _get_collection():
    global _client, _collection
    if _collection is not None:
        return _collection
    with _init_lock:
        if _collection is None:
            _client = chromadb.PersistentClient(
                path=settings.chroma_dir,
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=False),
            )
            # 不传 embedding_function：使用 ChromaDB 内置本地 ONNX 模型（镜像内置，离线零配置）
            _collection = _client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
    return _collection


async def add_documents(
    doc_id: str, chunks: list[str], filename: str = "", assistant_id: str | None = None
) -> None:
    """将文档切片向量化后写入向量库（幂等 upsert）"""
    if not chunks:
        return
    collection = await asyncio.to_thread(_get_collection)
    ids = [f"{doc_id}:{i}" for i in range(len(chunks))]
    metadatas = []
    for i in range(len(chunks)):
        meta = {"doc_id": doc_id, "chunk_index": i, "filename": filename}
        # Chroma 不接受 None 元数据值，全局共享文档不写该键
        if assistant_id:
            meta["assistant_id"] = assistant_id
        metadatas.append(meta)

    def _add():
        batch = 64
        for s in range(0, len(chunks), batch):
            collection.upsert(
                ids=ids[s : s + batch],
                documents=chunks[s : s + batch],
                metadatas=metadatas[s : s + batch],
            )

    await asyncio.to_thread(_add)


async def _vector_search(
    query: str, top_k: int, doc_ids: list[str] | None
) -> list[dict]:
    """ChromaDB 向量语义检索（单路召回）"""
    collection = await asyncio.to_thread(_get_collection)
    total = collection.count()
    if total == 0:
        return []
    n = min(top_k, total)
    kwargs: dict = {}
    if doc_ids is not None:
        kwargs["where"] = {"doc_id": {"$in": list(doc_ids)}}
    result = await asyncio.to_thread(
        collection.query, query_texts=[query], n_results=n, **kwargs
    )
    out: list[dict] = []
    docs = result.get("documents", [[]])[0]
    metas = result.get("metadatas", [[]])[0]
    dists = result.get("distances", [[]])[0]
    for i, (doc, meta, dist) in enumerate(zip(docs, metas, dists)):
        out.append(
            {
                "content": doc,
                "doc_id": meta.get("doc_id"),
                "chunk_index": meta.get("chunk_index", i),
                "filename": meta.get("filename", ""),
                "score": round(1 - dist, 4) if dist is not None else None,
            }
        )
    return out


def _item_key(item: dict) -> str:
    """片段唯一标识：doc_id + chunk_index；缺失时退化为内容指纹"""
    doc_id, chunk_index = item.get("doc_id"), item.get("chunk_index")
    if doc_id is not None and chunk_index is not None:
        return f"{doc_id}:{chunk_index}"
    return f"content:{item.get('content', '')}"


def _rrf_fuse(
    vector_results: list[dict], keyword_results: list[dict], limit: int
) -> list[dict]:
    """RRF 融合两路排序结果，按片段去重后取前 limit 条。

    分数归一化到 0~1：两路都命中且排名第一的片段得 1.0，单路命中的上限为 0.5，
    便于沿用原有「score 越大越相关」的展示语义。
    """
    rankings = [r for r in (vector_results, keyword_results) if r]
    if not rankings:
        return []
    fused: dict[str, dict] = {}
    scores: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            key = _item_key(item)
            # 两路命中同一片段时保留先出现的一路内容（向量在前），只累加融合分
            fused.setdefault(key, dict(item))
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank)
            best_rank[key] = min(best_rank.get(key, rank), rank)

    max_score = 2.0 / (RRF_K + 1.0)  # 两路各自排名第一时的融合分上限
    out: list[dict] = []
    for key in sorted(fused, key=lambda k: (-scores[k], best_rank[k]))[:limit]:
        item = fused[key]
        item.pop("score", None)  # 单路原始分不可比，统一改用 RRF 融合分
        item["score"] = round(min(scores[key] / max_score, 1.0), 4)
        out.append(item)
    return out


def _update_trace(trace: dict | None, **values) -> None:
    """写入检索链路统计（trace 为空时静默跳过）"""
    if trace is not None:
        trace.update(values)


async def search(
    query: str,
    top_k: int | None = None,
    doc_ids: list[str] | None = None,
    trace: dict | None = None,
) -> list[dict]:
    """混合检索（向量 + BM25，RRF 融合），返回最相关的片段列表。

    doc_ids 为 None 时检索全部文档；传入列表时只检索这些文档（助手级知识库范围）。
    空列表表示该助手没有任何可用文档，直接返回空结果。
    关键词路失败时自动退化为纯向量检索；向量路失败时保留关键词结果。
    trace 传入 dict 时写入本次链路统计，便于调试与观测。
    """
    started = time.perf_counter()
    if doc_ids is not None and not doc_ids:
        _update_trace(trace, strategy="none", reason="empty_scope", returned=0,
                      vector_hits=0, keyword_hits=0, fused_hits=0,
                      elapsed_ms=round((time.perf_counter() - started) * 1000, 2))
        return []

    limit = top_k or settings.rag_top_k
    candidates = max(limit * 2, MIN_CANDIDATES)
    vector_results, keyword_results = await asyncio.gather(
        _vector_search(query, candidates, doc_ids),
        keyword_index.search(query, top_k=candidates, doc_ids=doc_ids),
        return_exceptions=True,
    )

    fallback = None
    vector_error = None
    if isinstance(vector_results, BaseException):
        vector_error, vector_results = vector_results, []
        fallback = "vector_error"
    if isinstance(keyword_results, BaseException):
        # 关键词索引是增强能力，失败不应影响原有向量检索
        logger.warning("关键词检索失败，本次仅使用向量结果: %s", keyword_results)
        keyword_results = []
        fallback = "keyword_error"
    if vector_error is not None and not keyword_results:
        _update_trace(trace, strategy="error", reason="vector_error", returned=0,
                      elapsed_ms=round((time.perf_counter() - started) * 1000, 2))
        raise vector_error

    # 先按候选集融合；启用重排时再对候选重新排序，未启用则直接取 top_k
    fused = _rrf_fuse(vector_results, keyword_results, candidates)
    reranked = False
    if fused and settings.rerank_api_url.strip():
        results = await reranker.rerank(query, fused, limit, trace=trace)
        reranked = (trace or {}).get("rerank_status") == "applied"
    else:
        results = fused[:limit]

    if fallback == "vector_error":
        strategy = "keyword"
    elif fallback == "keyword_error":
        strategy = "vector"
    else:
        strategy = "hybrid+rerank" if reranked else "hybrid"
    _update_trace(
        trace,
        strategy=strategy,
        reason=fallback,
        doc_count=len(doc_ids) if doc_ids is not None else None,
        top_k=limit,
        vector_hits=len(vector_results),
        keyword_hits=len(keyword_results),
        fused_hits=len(fused),
        returned=len(results),
        rerank=settings.rerank_api_url.strip() != "",
        rerank_status=(trace or {}).get("rerank_status") if trace is not None else None,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
    )
    return results


async def delete_documents(doc_id: str) -> None:
    """删除指定文档的全部向量"""
    collection = await asyncio.to_thread(_get_collection)
    await asyncio.to_thread(collection.delete, where={"doc_id": doc_id})


async def count() -> int:
    """向量库中的切片总数"""
    collection = await asyncio.to_thread(_get_collection)
    return collection.count()
