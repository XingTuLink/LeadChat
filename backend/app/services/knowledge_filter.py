"""知识文档元数据过滤：把检索范围解析为可检索的文档 ID 列表

检索层（Chroma / FTS5）只负责按 doc_id 过滤，文档级元数据（文件类型、文件名、
归属助手、上传时间）统一由 SQLite 解析成 doc_ids，再交给混合检索。
这样无需为历史文档回填向量元数据，也能支持文件名模糊匹配与时间范围。
"""
from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KnowledgeDocument


async def resolve_doc_ids(
    session: AsyncSession,
    *,
    base_doc_ids: list[str] | None = None,
    file_type: str | None = None,
    filename: str | None = None,
    assistant_id: str | None = None,
    global_only: bool = False,
    created_from: date | None = None,
    created_to: date | None = None,
) -> list[str] | None:
    """返回满足元数据条件的文档 ID 列表。

    - 未传任何过滤条件且没有 base_doc_ids：返回 None，表示检索全部文档；
    - base_doc_ids 为空列表表示调用方没有任何可用文档：返回 []；
    - 条件之间是 AND 关系；无匹配时返回 []。
    """
    has_meta_filter = any([
        file_type, filename, assistant_id, global_only, created_from, created_to,
    ])
    if base_doc_ids is None and not has_meta_filter:
        return None
    if base_doc_ids is not None:
        # 文档 ID 为自增整数；非法值直接忽略，避免 cast 异常
        numeric_ids = [int(x) for x in base_doc_ids if str(x).isdigit()]
        if not numeric_ids:
            return []
    else:
        numeric_ids = None

    stmt = select(KnowledgeDocument.id)
    if numeric_ids is not None:
        stmt = stmt.where(KnowledgeDocument.id.in_(numeric_ids))
    if file_type:
        stmt = stmt.where(KnowledgeDocument.file_type == file_type.strip().lower())
    if filename:
        # contains(autoescape=True) 会对 % / _ 转义，按字面量做模糊匹配
        stmt = stmt.where(
            KnowledgeDocument.filename.contains(filename.strip(), autoescape=True)
        )
    if assistant_id:
        stmt = stmt.where(KnowledgeDocument.assistant_id == assistant_id.strip())
    if global_only:
        stmt = stmt.where(KnowledgeDocument.assistant_id.is_(None))
    if created_from:
        stmt = stmt.where(
            KnowledgeDocument.created_at >= datetime.combine(created_from, time.min)
        )
    if created_to:
        stmt = stmt.where(
            KnowledgeDocument.created_at <= datetime.combine(created_to, time.max)
        )

    rows = (await session.execute(stmt)).scalars().all()
    return [str(i) for i in rows]
