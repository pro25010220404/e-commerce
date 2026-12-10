from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """应用配置：优先读环境变量，其次读 backend/.env。"""

    app_env: str = "dev"
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'yanxuan.db'}"
    # 仅用于本地演示，生产环境必须通过 AUTH_SECRET 覆盖
    auth_secret: str = "yanxuan-local-dev-secret-change-me-2026"
    token_ttl_minutes: int = 1440
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    upload_dir: str = str(BASE_DIR / "data" / "uploads")
    task_backend: str = "local"
    # 任务失败后的指数退避基数（秒）：delay = base * 2^(attempt-1)
    task_retry_base_seconds: float = 0.2
    celery_broker_url: str = "redis://127.0.0.1:6379/0"
    celery_result_backend: str = "redis://127.0.0.1:6379/1"
    asr_provider: str = "mock"
    llm_provider: str = "mock"
    # LiteLLM 模式才需要；key 只从环境变量读取，禁止写进代码
    llm_model: str = ""
    llm_api_key: str = ""
    llm_api_base: str = ""
    embedding_provider: str = "mock"
    daily_ai_budget_cents: int = 3000
    auto_create_tables: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
