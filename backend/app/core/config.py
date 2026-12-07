"""Application settings, loaded from environment variables / backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # App
    app_name: str = "EventPass API"
    environment: str = "development"
    api_port: int = 1269
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/eventpass_dev"
    test_database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/eventpass_test"

    # Auth
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    dev_auth_header: bool = True

    # External APIs
    google_maps_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"   # alias: current Flash-Lite (fast, enough for short text)
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"   # override for a proxy
    sslcommerz_store_id: str = ""
    sslcommerz_store_password: str = ""
    sslcommerz_sandbox: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
