"""全局配置：pydantic-settings 读取 .env，暴露 settings 单例与路径常量。"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent  # backend/
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        extra="ignore",
        case_sensitive=False,
    )

    # ── 基础配置 ──────────────────────────────────────
    APP_ENV: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"
    API_PREFIX: str = "/api/v1"
    ALLOWED_ORIGINS: str

    # ── 数据库 ────────────────────────────────────────
    POSTGRES_DSN: str

    # ── SQL 执行参数 ──────────────────────────────────
    SQL_MAX_ROWS: int
    SQL_TIMEOUT_SECONDS: int
    SQL_MAX_RETRY: int

    # ── 缓存 ──────────────────────────────────────────
    REDIS_URL: str
    CACHE_TTL_SECONDS: int

    # ── 向量存储 ──────────────────────────────────────
    QDRANT_URL: str
    QDRANT_API_KEY: str
    QDRANT_COLLECTION: str

    # ── Embedding ─────────────────────────────────────
    EMBEDDING_API_KEY: str
    EMBEDDING_BASE_URL: str
    EMBEDDING_MODEL: str
    EMBEDDING_DIM: int

    # ── LLM ───────────────────────────────────────────
    LLM_API_KEY: str
    LLM_BASE_URL: str
    LLM_MODEL: str
    LLM_MODEL_PROVIDER: str
    LLM_TIMEOUT_SECONDS: int
    LLM_MAX_RETRIES: int

    # ── 图表推荐 ──────────────────────────────────────
    CHART_SAMPLE_ROWS: int = 10

    # ── computed ──────────────────────────────────────
    @property
    def allowed_origins(self) -> list[str]:
        return [
            item.strip()
            for item in self.ALLOWED_ORIGINS.split(",")
            if item.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
