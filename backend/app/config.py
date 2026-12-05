"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed environment settings; model IDs are always env-driven."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    demo_mode: bool = True
    database_url: str = f"sqlite:///{(ROOT_DIR / 'jobsaathi.db').as_posix()}"
    jwt_secret: str = "dev-jobsaathi-change-me-in-prod-32chars"
    jwt_expire_minutes: int = 720
    company_name: str = "CoolBreeze Appliances"

    # Google / Gemini configuration
    google_genai_use_vertexai: bool = False
    google_cloud_project: str = ""
    google_cloud_location: str = "us-central1"
    gemini_api_key: str = ""
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_flash_model: str = "gemini-3.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"

    # Knowledge provider
    knowledge_provider: str = "local"  # local | vertex_search
    vertex_search_datastore: str = ""

    # Storage and limits
    upload_dir: str = str(ROOT_DIR / "uploads")
    gcs_bucket: str = ""
    store_audio: bool = False
    max_session_minutes: int = 10
    max_sessions_per_user_per_hour: int = 20
    idle_timeout_seconds: int = 120
    max_upload_bytes: int = 8 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

