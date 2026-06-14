from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://aide:aide_secret@localhost:5432/aide"
    database_url_sync: str = "postgresql://aide:aide_secret@localhost:5432/aide"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "code_chunks"

    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "aide_minio"
    s3_secret_key: str = "aide_minio_secret"
    s3_bucket: str = "aide-workspaces"
    s3_region: str = "us-east-1"

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    default_llm_provider: str = "openai"
    default_llm_model: str = "gpt-4o"

    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    api_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:3000"
    workspace_root: str = "/data/workspaces"

    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536

    terminal_enabled: bool = True
    terminal_timeout_seconds: int = 120
    terminal_max_memory_mb: int = 512


settings = Settings()
