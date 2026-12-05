"""Application settings, loaded from environment variables (see ../.env.example)."""
import hashlib
import os
from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalise_db_url(url: str) -> str:
    """Hosted Postgres (Neon, Supabase, Vercel) hands out postgres:// URLs; SQLAlchemy needs the psycopg driver named."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Amazon Opportunity Intelligence"
    environment: str = "development"

    # Also accepts POSTGRES_URL, the older name some Vercel database integrations use.
    database_url: str = Field("postgresql+psycopg://aoi:aoi@localhost:5432/aoi",
                              validation_alias=AliasChoices("DATABASE_URL", "POSTGRES_URL"))
    # Direct (non-pooled) connection for migrations. Neon on Vercel sets this automatically.
    database_url_unpooled: str = Field("", validation_alias=AliasChoices("DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING"))
    # Run database migrations when the app starts. Default: on when running on Vercel, off locally.
    auto_migrate: bool | None = None

    # CORS: comma-separated list of allowed frontend origins
    cors_origins: str = "http://localhost:3000"

    # --- Authentication (Supabase) ---
    # When neither is set, the API runs in single-user demo mode (no login).
    supabase_url: str = ""
    supabase_jwt_secret: str = ""  # legacy HS256 secret; JWKS via supabase_url is preferred

    # --- Simple password sign-in (single owner) ---
    # Set APP_PASSWORD to require a password for the whole app (recommended for any public deployment).
    app_password: str = ""
    app_secret: str = ""  # signs sign-in tokens; derived from the password when empty
    session_days: int = 30

    # --- Data providers ---
    keepa_api_key: str = ""
    keepa_domain_id: int = 10  # Keepa domain 10 = amazon.in
    keepa_timeout_seconds: float = 30.0
    # Supplier web search (Phase 6): Brave Search API, an authorised web search API. Optional.
    brave_search_api_key: str = ""

    # --- AI (Anthropic Claude API) ---
    # Without a key every AI feature is switched off and says so; the app never shows made-up AI output.
    anthropic_api_key: str = ""
    ai_model: str = "claude-opus-5-5"
    ai_effort: str = "medium"  # low | medium | high | xhigh | max
    ai_max_reviews_per_group: int = 400

    # Seed simulated demo data on first start when the products table is empty
    seed_demo_data: bool = True

    @field_validator("database_url", "database_url_unpooled")
    @classmethod
    def _normalise(cls, v: str) -> str:
        return normalise_db_url(v)

    @property
    def serverless(self) -> bool:
        return bool(os.environ.get("VERCEL"))

    @property
    def migrate_on_start(self) -> bool:
        return self.serverless if self.auto_migrate is None else self.auto_migrate

    @property
    def migration_database_url(self) -> str:
        return self.database_url_unpooled or self.database_url

    @property
    def auth_mode(self) -> str:
        if self.supabase_url or self.supabase_jwt_secret:
            return "supabase"
        if self.app_password:
            return "password"
        return "none"

    @property
    def auth_enabled(self) -> bool:
        return self.auth_mode != "none"

    @property
    def token_secret(self) -> str:
        return self.app_secret or hashlib.sha256(f"aoi-session:{self.app_password}".encode()).hexdigest()

    @property
    def ai_enabled(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
