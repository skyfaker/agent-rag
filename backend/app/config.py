from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # `.env` is used by Docker Compose; `.env.local` can override it for
    # development directly from the backend directory.
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), extra="ignore")

    app_name: str = "Knowledge Agent"
    environment: str = "development"
    database_url: str = "sqlite+aiosqlite:///./data/app.db"
    redis_url: str = "redis://redis:6379/0"
    tasks_mode: str = "celery"
    cors_origins: str = "http://localhost:5173,http://localhost"

    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_secure: bool = False
    minio_bucket: str = "knowledge-files"
    local_storage_dir: str = "./data/storage"
    storage_backend: str = "minio"
    import_dir: str = "/data/import"
    liteparse_ocr_enabled: bool = False

    log_level: str = "INFO"
    log_dir: str = "./data/logs"
    log_file: str = "app.log"
    log_rotation: str = "00:00"
    log_retention: str = "7 days"
    log_compression: str = "zip"

    elasticsearch_url: str = "http://elasticsearch:9200"
    elasticsearch_index: str = "knowledge-chunks"
    milvus_uri: str = "http://milvus:19530"
    milvus_collection: str = "knowledge_chunks"
    embedding_dim: int = 1536

    openai_base_url: str = ""
    openai_api_key: str = ""
    chat_model: str = "gpt-4o-mini"

    # Embedding is configured independently because it may be served by a
    # local vLLM instance while chat generation uses another endpoint.
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_api_format: str = "openai"
    embedding_query_input_type: str = "query"
    embedding_document_input_type: str = "document"
    embedding_timeout: float = 60.0

    @property
    def allowed_origins(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


settings = Settings()
