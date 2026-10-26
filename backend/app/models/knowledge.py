"""知识库文档模型"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 归属助手：为空表示全局共享（所有助手可用）；指定后按助手知识库范围过滤
    assistant_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text)                # 解析后的纯文本
    file_path: Mapped[str] = mapped_column(String(255), default="")  # 上传文件保存路径
    file_type: Mapped[str] = mapped_column(String(10))        # pdf / docx / txt / md
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
