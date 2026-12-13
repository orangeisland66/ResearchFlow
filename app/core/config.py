from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """环境变量不区分大小写；只在这里读取环境，避免业务模块到处 getenv。"""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_name: str = "ResearchFlow"
    app_env: Literal["development", "production", "test"] = "development"
    database_url: str = "sqlite:///./storage/researchflow.db"
    upload_dir: Path = Path("storage/uploads")
    checkpoint_path: str = "storage/checkpoints.sqlite"
    max_file_size: int = Field(20 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(500, ge=1)
    chunk_size: int = Field(800, ge=100, le=10000)
    chunk_overlap: int = Field(120, ge=0)
    llm_provider: Literal["demo", "deepseek"] = "demo"
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    vision_base_url: str = ""
    vision_model: str = ""
    vision_api_key: str = ""
    embedding_provider: Literal["hash", "bge"] = "hash"
    embedding_model: str = "BAAI/bge-m3"
    reranker_provider: Literal["none", "bge"] = "none"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    model_device: str = "cpu"
    model_local_only: bool = False
    retrieval_candidates: int = Field(50, ge=5, le=500)
    chat_context_chars: int = Field(24000, ge=12000, le=100000)
    chat_history_chars: int = Field(6000, ge=0, le=20000)
    lexical_corpus_limit: int = Field(10000, ge=1)
    task_backend: Literal["local", "celery"] = "local"
    redis_url: str = "redis://localhost:6379/0"
    metrics_cache: bool = False
    metrics_cache_ttl: int = Field(10, ge=1, le=120)
    query_vector_cache: bool = False
    query_cache_url: str | None = None
    query_cache_ttl: int = Field(600, ge=1, le=86400)
    task_timeout: int = Field(600, ge=10)
    token_ttl_hours: int = Field(24, ge=1, le=720)
    allow_registration: bool = True
    langfuse_enabled: bool = False
    pdf_browser_path: str = ""
    pdf_timeout_seconds: int = Field(60, ge=5, le=180)

    @model_validator(mode="after")
    def validate_runtime(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP 必须小于 CHUNK_SIZE")
        if self.llm_provider == "deepseek" and not self.deepseek_api_key:
            raise ValueError("DeepSeek 模式需要 DEEPSEEK_API_KEY")
        if self.app_env == "production":
            if not self.database_url.startswith("postgresql") or self.task_backend != "celery":
                raise ValueError("production 模式需要 PostgreSQL 和 Celery")
            if self.llm_provider == "demo" or self.embedding_provider == "hash":
                raise ValueError("production 模式不能使用离线演示 Provider")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
