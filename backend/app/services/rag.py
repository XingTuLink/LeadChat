"""RAG 检索服务：ChromaDB 向量存储与语义检索"""
import asyncio
import threading

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import settings

COLLECTION_NAME = "knowledge_base"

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


async def search(
    query: str, top_k: int | None = None, doc_ids: list[str] | None = None
) -> list[dict]:
    """语义检索，返回最相关的片段列表。

    doc_ids 为 None 时检索全部文档；传入列表时只检索这些文档（助手级知识库范围）。
    空列表表示该助手没有任何可用文档，直接返回空结果。
    """
    if doc_ids is not None and not doc_ids:
        return []
    collection = await asyncio.to_thread(_get_collection)
    total = collection.count()
    if total == 0:
        return []
    n = min(top_k or settings.rag_top_k, total)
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
    for doc, meta, dist in zip(docs, metas, dists):
        out.append(
            {
                "content": doc,
                "doc_id": meta.get("doc_id"),
                "filename": meta.get("filename", ""),
                "score": round(1 - dist, 4) if dist is not None else None,
            }
        )
    return out


async def delete_documents(doc_id: str) -> None:
    """删除指定文档的全部向量"""
    collection = await asyncio.to_thread(_get_collection)
    await asyncio.to_thread(collection.delete, where={"doc_id": doc_id})


async def count() -> int:
    """向量库中的切片总数"""
    collection = await asyncio.to_thread(_get_collection)
    return collection.count()
