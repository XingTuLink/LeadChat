"""关键词索引服务：SQLite FTS5 + 重叠二元分词（中文友好）

设计要点：
- 索引存放在独立的 SQLite 文件（data/db/knowledge_fts.db），不依赖业务库类型，
  SQLite / PostgreSQL 部署都能使用；不引入 Elasticsearch / jieba 等额外服务或依赖。
- 中文按「重叠二元组」切分（退款政策 → 退款 款政 政策），英文/数字按单词切分，
  因此「退款」这类两字词也能命中；查询与索引使用同一套切分规则。
- FTS5 不可用时自动降级：索引写入静默跳过、检索返回空，混合检索退化为纯向量检索。
"""
import asyncio
import logging
import re
import sqlite3
import threading
import unicodedata
from pathlib import Path

from app.config import settings

logger = logging.getLogger("leadchat.keyword_index")

_TABLE_DDL = """
CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_chunks USING fts5(
    doc_id UNINDEXED,
    chunk_index UNINDEXED,
    filename UNINDEXED,
    content UNINDEXED,
    tokens,
    tokenize='unicode61'
)
"""

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_WORD_RE = re.compile(r"[a-z0-9_]+")
# 单条查询最多使用的词元数，避免超长问题拼出过大的 MATCH 表达式
_MAX_QUERY_TOKENS = 64

_schema_ready = False
_unavailable = False
_init_lock = threading.Lock()
_write_lock = threading.Lock()


def db_path() -> Path:
    """关键词索引文件路径（与业务库同目录，便于整体备份/清理）"""
    return settings.db_dir / "knowledge_fts.db"


def tokenize(text: str) -> str:
    """把文本转换为 FTS5 可索引的词元序列（空格分隔）。

    中文按重叠二元组切分，单字成词；英文/数字按单词切分并转小写。
    """
    text = unicodedata.normalize("NFKC", text or "").lower()
    tokens = _WORD_RE.findall(text)
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return " ".join(tokens)


def _query_tokens(query: str) -> list[str]:
    """查询词元去重（保持顺序），限制数量"""
    out: list[str] = []
    for token in tokenize(query).split():
        if token not in out:
            out.append(token)
        if len(out) >= _MAX_QUERY_TOKENS:
            break
    return out


def _connect() -> sqlite3.Connection | None:
    """打开索引库连接并确保表结构；FTS5 不可用时返回 None（降级）"""
    global _schema_ready, _unavailable
    if _unavailable:
        return None
    try:
        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=10)
        if not _schema_ready:
            with _init_lock:
                if not _schema_ready:
                    conn.execute(_TABLE_DDL)
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.commit()
                    _schema_ready = True
        return conn
    except sqlite3.Error as e:
        _unavailable = True
        logger.warning("关键词索引不可用，检索降级为纯向量: %s", e)
        return None


def _index_sync(doc_id: str, chunks: list[str], filename: str) -> None:
    conn = _connect()
    if conn is None:
        return
    with _write_lock:
        try:
            conn.execute("DELETE FROM knowledge_chunks WHERE doc_id = ?", (doc_id,))
            conn.executemany(
                "INSERT INTO knowledge_chunks (doc_id, chunk_index, filename, content, tokens) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (doc_id, i, filename, text, tokenize(text))
                    for i, text in enumerate(chunks)
                ],
            )
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("关键词索引写入失败 doc_id=%s: %s", doc_id, e)
        finally:
            conn.close()


def _delete_sync(doc_id: str) -> None:
    conn = _connect()
    if conn is None:
        return
    with _write_lock:
        try:
            conn.execute("DELETE FROM knowledge_chunks WHERE doc_id = ?", (doc_id,))
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("关键词索引删除失败 doc_id=%s: %s", doc_id, e)
        finally:
            conn.close()


def _doc_ids_sync() -> set[str]:
    conn = _connect()
    if conn is None:
        return set()
    try:
        rows = conn.execute("SELECT DISTINCT doc_id FROM knowledge_chunks").fetchall()
        return {str(r[0]) for r in rows}
    except sqlite3.Error as e:
        logger.warning("关键词索引读取文档列表失败: %s", e)
        return set()
    finally:
        conn.close()


def _search_sync(
    tokens: list[str], top_k: int, doc_ids: list[str] | None
) -> list[dict]:
    conn = _connect()
    if conn is None:
        return []
    try:
        # 词元仅含中文/字母/数字/下划线，用引号包裹即可安全拼入 MATCH 表达式
        match = " OR ".join(f'"{t}"' for t in tokens)
        sql = (
            "SELECT doc_id, chunk_index, filename, content, -bm25(knowledge_chunks) AS score "
            "FROM knowledge_chunks WHERE knowledge_chunks MATCH ?"
        )
        params: list = [match]
        if doc_ids is not None:
            placeholders = ",".join("?" * len(doc_ids))
            sql += f" AND doc_id IN ({placeholders})"
            params.extend(str(i) for i in doc_ids)
        sql += " ORDER BY score DESC, rowid LIMIT ?"
        params.append(max(1, top_k))
        rows = conn.execute(sql, params).fetchall()
        return [
            {
                "content": row[3],
                "doc_id": str(row[0]),
                "chunk_index": int(row[1]) if row[1] is not None else None,
                "filename": row[2] or "",
                # bm25 越小越相关，取负后与向量分数同为「越大越好」
                "score": round(float(row[4] or 0.0), 4),
            }
            for row in rows
        ]
    except sqlite3.Error as e:
        logger.warning("关键词检索失败: %s", e)
        return []
    finally:
        conn.close()


async def index_document(doc_id: str, chunks: list[str], filename: str = "") -> None:
    """为文档建立关键词索引（全量覆盖该文档）"""
    if not chunks:
        return
    await asyncio.to_thread(_index_sync, str(doc_id), list(chunks), filename or "")


async def delete_document(doc_id: str) -> None:
    """删除文档的关键词索引"""
    await asyncio.to_thread(_delete_sync, str(doc_id))


async def search(
    query: str, top_k: int = 3, doc_ids: list[str] | None = None
) -> list[dict]:
    """BM25 关键词检索；doc_ids 为 None 时检索全部，空列表表示无可用文档。"""
    if doc_ids is not None and not doc_ids:
        return []
    tokens = _query_tokens(query)
    if not tokens:
        return []
    return await asyncio.to_thread(_search_sync, tokens, top_k, doc_ids)


async def count() -> int:
    """索引中的切片总数"""
    def _count() -> int:
        conn = _connect()
        if conn is None:
            return 0
        try:
            return int(conn.execute("SELECT COUNT(*) FROM knowledge_chunks").fetchone()[0])
        except sqlite3.Error as e:
            logger.warning("关键词索引计数失败: %s", e)
            return 0
        finally:
            conn.close()

    return await asyncio.to_thread(_count)


async def ensure_synced() -> None:
    """启动时对齐索引与知识库文档：补齐缺失文档、清理已删除文档（幂等）。

    历史文档（升级前已入库）没有关键词索引，这里用与上传一致的切片参数重建。
    """
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.models.knowledge import KnowledgeDocument
    from app.utils.text_splitter import split_text

    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(KnowledgeDocument.id, KnowledgeDocument.filename)
            )
        ).all()
        db_ids = {str(r[0]) for r in rows}
        indexed = await asyncio.to_thread(_doc_ids_sync)
        missing = [(int(r[0]), r[1] or "") for r in rows if str(r[0]) not in indexed]
        orphans = indexed - db_ids

        if missing:
            contents = (
                await session.execute(
                    select(
                        KnowledgeDocument.id,
                        KnowledgeDocument.filename,
                        KnowledgeDocument.content,
                    ).where(KnowledgeDocument.id.in_([doc_id for doc_id, _ in missing]))
                )
            ).all()
            for doc_id, filename, content in contents:
                chunks = split_text(
                    content or "", settings.chunk_size, settings.chunk_overlap
                )
                await index_document(str(doc_id), chunks, filename or "")
            logger.info("关键词索引补齐历史文档 %d 篇", len(contents))

        for doc_id in orphans:
            await delete_document(doc_id)
        if orphans:
            logger.info("关键词索引清理已删除文档 %d 篇", len(orphans))
