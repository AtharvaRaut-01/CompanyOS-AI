from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_DOCUMENT_MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024


class Settings(BaseSettings):
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_MODEL: str = DEFAULT_GEMINI_MODEL
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
    DATABASE_URL: SecretStr | None = None
    JWT_SECRET_KEY: SecretStr | None = None
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, gt=0, le=1440)
    DOCUMENT_STORAGE_DIR: str = "private_document_storage"
    DOCUMENT_MAX_UPLOAD_SIZE_BYTES: int = Field(
        default=DEFAULT_DOCUMENT_MAX_UPLOAD_SIZE_BYTES,
        gt=0,
    )
    DOCUMENT_WORKER_POLL_INTERVAL_SECONDS: float = Field(default=5.0, gt=0)
    DOCUMENT_MAX_INGESTION_ATTEMPTS: int = Field(default=3, ge=1)
    DOCUMENT_CHUNK_TARGET_TOKENS: int = Field(default=700, ge=1)
    DOCUMENT_CHUNK_OVERLAP_TOKENS: int = Field(default=100, ge=0)
    DOCUMENT_CHUNK_MIN_TOKENS: int = Field(default=100, ge=1)
    DOCUMENT_CHUNK_MAX_TOKENS: int = Field(default=800, ge=1)
    DOCUMENT_EMBEDDING_BATCH_SIZE: int = Field(default=8, ge=1, le=100)
    DOCUMENT_EMBEDDING_MAX_RETRIES: int = Field(default=3, ge=0, le=10)
    DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS: float = Field(default=1.0, ge=0)
    DOCUMENT_EMBEDDING_MAX_RETRY_BACKOFF_SECONDS: float = Field(default=30.0, gt=0)
    DOCUMENT_WORKER_LEASE_SECONDS: int = Field(default=300, ge=30)
    DOCUMENT_WORKER_LEASE_RENEWAL_SECONDS: int = Field(default=60, ge=1)
    CHAT_HISTORY_TOKEN_BUDGET: int = Field(default=2400, ge=0, le=20_000)
    CHAT_HISTORY_MAX_MESSAGES: int = Field(default=24, ge=0, le=200)

    @model_validator(mode="after")
    def validate_document_processing_settings(self) -> "Settings":
        if self.DOCUMENT_CHUNK_TARGET_TOKENS < self.DOCUMENT_CHUNK_MIN_TOKENS:
            raise ValueError("DOCUMENT_CHUNK_TARGET_TOKENS must be at least the minimum chunk size.")
        if self.DOCUMENT_CHUNK_TARGET_TOKENS > self.DOCUMENT_CHUNK_MAX_TOKENS:
            raise ValueError("DOCUMENT_CHUNK_TARGET_TOKENS cannot exceed the maximum chunk size.")
        if self.DOCUMENT_CHUNK_OVERLAP_TOKENS >= self.DOCUMENT_CHUNK_TARGET_TOKENS:
            raise ValueError("DOCUMENT_CHUNK_OVERLAP_TOKENS must be smaller than the target chunk size.")
        if (
            self.DOCUMENT_WORKER_LEASE_RENEWAL_SECONDS
            >= self.DOCUMENT_WORKER_LEASE_SECONDS
        ):
            raise ValueError("Worker lease renewal must be shorter than the lease.")
        if (
            self.DOCUMENT_EMBEDDING_MAX_RETRY_BACKOFF_SECONDS
            < self.DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS
        ):
            raise ValueError("Maximum embedding retry backoff cannot be below the base backoff.")
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
