"""数据库连接与会话管理（SQLAlchemy 2.0 async，支持 SQLite / PostgreSQL）"""
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(settings.database_url, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db():
    """FastAPI 依赖：提供一个异步会话"""
    async with AsyncSessionLocal() as session:
        yield session


def _runtime_column_migrations(sync_conn) -> list[str]:
    """项目无 Alembic，create_all 只建新表、不会给旧表补列；
    对历史库做幂等的 ADD COLUMN 补齐（只追加可空列，SQLite / PostgreSQL 均支持）。"""
    applied: list[str] = []
    inspector = inspect(sync_conn)
    tables = set(inspector.get_table_names())
    if "assistants" in tables:
        columns = {c["name"] for c in inspector.get_columns("assistants")}
        if "webhook_config" not in columns:
            sync_conn.execute(text("ALTER TABLE assistants ADD COLUMN webhook_config TEXT"))
            applied.append("assistants.webhook_config")
        if "notification_config" not in columns:
            # 消息通知（v0.7.2）：邮件 / 企业微信 / 钉钉，助手级配置
            sync_conn.execute(text("ALTER TABLE assistants ADD COLUMN notification_config TEXT"))
            applied.append("assistants.notification_config")
    if "knowledge_documents" in tables:
        columns = {c["name"] for c in inspector.get_columns("knowledge_documents")}
        if "assistant_id" not in columns:
            # 助手级知识库（v0.6.4）：历史文档全部视为全局共享
            sync_conn.execute(
                text("ALTER TABLE knowledge_documents ADD COLUMN assistant_id VARCHAR(32)")
            )
            applied.append("knowledge_documents.assistant_id")
    return applied


async def init_db() -> None:
    """启动时创建运行时目录和数据表，并幂等播种默认 Assistant"""
    for d in (settings.db_dir, settings.chroma_dir, settings.uploads_dir):
        d.mkdir(parents=True, exist_ok=True)
    from app import models  # noqa: F401  确保模型注册到 metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        migrated = await conn.run_sync(_runtime_column_migrations)
    if migrated:
        import logging
        logging.getLogger("leadchat").info("旧库补列完成: %s", ", ".join(migrated))

    from app.services.assistant_store import ensure_default_assistant
    from app.services.config_store import migrate_legacy_config

    async with AsyncSessionLocal() as session:
        await migrate_legacy_config(session)
        await ensure_default_assistant(session)
