"""LeadChat 全局配置：从环境变量 / .env 文件读取"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]   # backend/
PROJECT_ROOT = BACKEND_DIR.parent                   # 项目根目录


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- 对话模型 ----
    # 对话模型全部在后台「模型管理」中配置，支持多模型在线切换，不再读取环境变量

    # ---- Embedding ----
    # 使用内置本地 ONNX 模型（all-MiniLM-L6-v2，镜像内置、离线可用），无需任何配置

    # ---- 管理后台 ----
    admin_password: str = "admin123"   # 零配置默认密码，正式部署建议通过 ADMIN_PASSWORD 覆盖

    # ---- 数据库 ----
    database_url: str = (
        f"sqlite+aiosqlite:///{(BACKEND_DIR / 'data' / 'db' / 'leadchat.db').as_posix()}"
    )

    # ---- 网络 ----
    cors_origins: str = "*"             # 逗号分隔的来源列表，或 *

    # ---- 品牌页脚（Powered by 栈上月明 + ICP 备案）----
    # 设为 false 可关闭所有页面底部的品牌页脚，默认开启
    branding_footer_enabled: bool = True

    # ---- 对话 ----
    # 对话闲置超过该分钟数后自动标记为「已结束」；0 表示不自动结束
    conversation_timeout_minutes: int = 30

    # ---- RAG ----
    chunk_size: int = 500
    chunk_overlap: int = 50
    rag_top_k: int = 3
    history_rounds: int = 10

    # ---- 重排（可选，HTTP Rerank API）----
    # 未配置 RERANK_API_URL 时保持 RRF 排序；调用失败/超时自动回退 RRF，不影响检索可用性
    rerank_api_url: str = ""             # 完整接口地址，如 https://api.siliconflow.cn/v1/rerank
    rerank_api_key: str = ""             # Bearer Token；无鉴权的内网服务可留空
    rerank_model: str = ""               # 模型名，如 BAAI/bge-reranker-v2-m3
    rerank_timeout: int = 10             # 单次重排请求超时（秒）

    # ---- 消息通知（全局 SMTP，助手级配置收件人 / 机器人地址）----
    # 未配置 SMTP_HOST 时邮件渠道自动跳过，其它渠道不受影响
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""                 # 发件人，留空时使用 smtp_user
    smtp_tls: bool = True               # 非 SSL 端口默认 STARTTLS（587）
    smtp_ssl: bool = False              # 465 等隐式 SSL 端口设为 true（与 smtp_tls 互斥）

    # ---- 运行时数据目录 ----
    data_dir: str = (BACKEND_DIR / "data").as_posix()

    @property
    def db_dir(self) -> Path:
        return Path(self.data_dir) / "db"

    @property
    def chroma_dir(self) -> Path:
        return Path(self.data_dir) / "chroma"

    @property
    def uploads_dir(self) -> Path:
        return Path(self.data_dir) / "uploads"

    @property
    def cors_origin_list(self) -> list[str]:
        if not self.cors_origins or self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
