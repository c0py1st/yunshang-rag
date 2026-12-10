"""应用配置：全部配置项集中于此，通过 .env 覆盖（pydantic-settings）。"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # backend/
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
VECTOR_DIR = DATA_DIR / "vector_store"
DB_PATH = DATA_DIR / "app.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---------- 安全 ----------
    jwt_secret: str = "dev-secret-change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    # ---------- 数据库 ----------
    database_url: str = f"sqlite+aiosqlite:///{DB_PATH}"

    # ---------- 阿里云百炼（问答/嵌入/重排共用同一 Key） ----------
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_model: str = "qwen-plus"
    llm_temperature: float = 0.3
    llm_max_tokens: int = 2000
    llm_max_concurrency: int = 3

    embedding_provider: str = "dashscope"  # dashscope | local | fixed（压测专用）
    embedding_model: str = "text-embedding-v3"
    embedding_batch_size: int = 10  # 百炼 text-embedding-v3 单次 batch 上限 10

    rerank_enabled: bool = True
    rerank_model: str = "qwen3-rerank"  # gte-rerank-v2 已于 2026-05-30 停服，改用 qwen3-rerank

    # ---------- RAG 分块/检索 ----------
    chunk_size: int = 600
    chunk_overlap: int = 80
    excel_chunk_max_chars: int = 800
    vector_top_k: int = 20
    bm25_top_k: int = 20
    rerank_top_n: int = 6
    final_top_k: int = 6
    min_score_threshold: float = 0.35  # top1 相似度低于此值 -> 不调用 LLM, 诚实兜底

    # ---------- 会话历史 ----------
    max_history_messages: int = 10
    history_summary_threshold: int = 20  # 会话消息数超过此值才做摘要压缩
    history_summary_chars: int = 200

    # ---------- 检索缓存 ----------
    cache_ttl_hours: int = 24
    cache_lru_size: int = 200

    # ---------- 业务 ----------
    allow_register: bool = True
    force_admin_password_change: bool = True
    max_upload_size_mb: int = 50
    admin_default_password: str = "123456"  # 仅 init_db 首次创建 admin 时使用

    # ---------- 路径 ----------
    upload_dir: str = str(UPLOAD_DIR)
    vector_dir: str = str(VECTOR_DIR)

    @property
    def data_dir(self) -> Path:
        return DATA_DIR


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
