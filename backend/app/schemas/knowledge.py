"""知识库相关 Schema"""
from datetime import datetime

from pydantic import BaseModel


class DocumentOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    assistant_id: str | None = None
    filename: str
    file_type: str
    chunk_count: int
    created_at: datetime | None = None


class DocumentListResponse(BaseModel):
    documents: list[DocumentOut]


class SearchResult(BaseModel):
    content: str
    doc_id: str | None = None
    chunk_index: int | None = None
    filename: str = ""
    score: float | None = None
    # 与 Prompt 对齐的引用编号（1 起）
    citation: int | None = None


class SearchResponse(BaseModel):
    results: list[SearchResult]
    # 检索链路统计（strategy / vector_hits / keyword_hits / returned / elapsed_ms 等）
    retrieval: dict | None = None
