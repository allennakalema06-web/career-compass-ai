"""Application configuration loaded from environment and .env."""

from pathlib import Path

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = BASE_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "CareerCompass AI"
    app_version: str = "0.1.0"
    app_env: str = "development"
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_level: str = "INFO"
    # Comma-separated trusted host patterns for proxy/HTTPS termination and
    # Host-header validation.  Empty disallows all non-local Host headers in
    # production.  Populate with your production domain(s) before deploying.
    trusted_hosts: str = ""

    # LLM
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    default_model: str = "gpt-4o-mini"
    default_temperature: float = 0.2
    default_max_tokens: int = Field(default=2500, ge=1, le=8192)
    request_timeout_seconds: float = Field(default=60.0, gt=0, le=120)
    max_retries: int = Field(default=3, ge=0, le=5)
    max_graph_steps: int = Field(default=10, ge=1, le=100)
    max_revisions_per_workflow: int = Field(default=1, ge=0, le=5)

    # AI provider configuration (platform-configured; end users never supply
    # provider credentials).  provider_name selects the active adapter; the
    # OpenAI adapter reads OPENAI_API_KEY above.  Additional adapters can be
    # registered without changing the service layer.
    provider_name: str = "openai"
    provider_base_url: str | None = None
    provider_model: str | None = None  # overrides default_model when set
    # Comma-separated allowlist of model IDs the platform permits.  Empty means
    # the platform default model only.
    allowed_model_ids: str = ""

    # API abuse and resource controls (SQLite MVP; window counts are shared by
    # app instances that use the same local SQLite database file).
    max_request_body_bytes: int = Field(default=65536, ge=1024, le=2_097_152)
    max_workflow_args_bytes: int = Field(default=16384, ge=256, le=262_144)
    max_workflow_args_depth: int = Field(default=8, ge=1, le=32)
    max_workflow_args_items: int = Field(default=128, ge=1, le=4096)
    max_revision_notes_chars: int = Field(default=2000, ge=1, le=20_000)
    auth_rate_limit_window_seconds: int = Field(default=300, ge=1, le=86_400)
    login_ip_requests_per_window: int = Field(default=10, ge=1, le=10_000)
    login_username_requests_per_window: int = Field(default=5, ge=1, le=10_000)
    registration_ip_requests_per_window: int = Field(default=5, ge=1, le=10_000)
    chat_requests_per_minute: int = Field(default=20, ge=1, le=10_000)
    stream_requests_per_minute: int = Field(default=10, ge=1, le=10_000)
    guided_requests_per_window: int = Field(default=10, ge=1, le=10_000)
    guided_rate_limit_window_seconds: int = Field(default=300, ge=1, le=86_400)
    approval_requests_per_minute: int = Field(default=30, ge=1, le=10_000)
    daily_user_request_limit: int = Field(default=100, ge=1, le=100_000)
    daily_user_token_limit: int = Field(default=1_000_000, ge=1, le=100_000_000)
    external_tool_timeout_seconds: float = Field(default=8.0, gt=0, le=30)
    max_concurrent_tool_executions: int = Field(default=4, ge=1, le=64)
    tool_queue_wait_seconds: float = Field(default=2.0, gt=0, le=30)
    max_external_tool_response_bytes: int = Field(default=262144, ge=1024, le=1_048_576)

    # LangSmith observability (optional)
    langchain_tracing_v2: bool = False
    langchain_endpoint: str = "https://api.smith.langchain.com"
    langchain_api_key: str = ""
    langchain_project: str = "career-compass-ai"

    # Paths
    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    sqlite_db_path: Path = BASE_DIR / "data" / "career_compass.db"
    checkpoint_db_path: Path = BASE_DIR / "data" / "career_compass_checkpoints.sqlite"

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    # DATABASE_URL overrides the default local SQLite file. When unset, the
    # application uses ``sqlite_db_path`` below. PostgreSQL URLs must use the
    # ``postgresql+psycopg://`` scheme and require the ``psycopg[binary]``
    # driver (and langgraph-checkpoint-postgres for durable PostgreSQL
    # checkpoints).  ``psycopg[binary]`` is not a hard dependency because it is
    # not available offline in every environment; install it for production.
    database_url: str | None = None

    # Connection pooling (applied to PostgreSQL; SQLite uses a single-file
    # StaticPool).
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)
    database_echo: bool = False

    @computed_field  # type: ignore[misc]
    @property
    def effective_database_url(self) -> str:
        """Resolve the database URL, defaulting to a local SQLite file."""
        if self.database_url:
            return self.database_url
        return f"sqlite:///{self.sqlite_db_path}"

    @computed_field  # type: ignore[misc]
    @property
    def is_postgresql(self) -> bool:
        url = self.effective_database_url
        return url.startswith(("postgresql+", "postgres://"))

    # RAG
    embedding_model_name: str = "all-MiniLM-L6-v2"
    chunk_size: int = 800
    chunk_overlap: int = 150
    retrieval_top_k: int = 4
    # Maximum L2 distance for a semantic result to be considered relevant.
    # sentence-transformers all-MiniLM-L6-v2 via ChromaDB L2: lower is more
    # similar.  Results above this threshold are treated as "no relevant
    # evidence" so the system can honestly acknowledge gaps instead of
    # surfacing the nearest unrelated match.
    retrieval_relevance_threshold: float = 1.3


settings = Settings()


def ensure_dirs() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)


ensure_dirs()
