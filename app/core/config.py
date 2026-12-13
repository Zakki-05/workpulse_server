from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULT_SECRET_KEY = "dev-only-insecure-secret-key-change-me"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "WorkPulse"
    APP_ENV: str = "development"
    DEBUG: bool = False
    SECRET_KEY: str = Field(default=_INSECURE_DEFAULT_SECRET_KEY)
    API_V1_PREFIX: str = "/api/v1"

    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:80,http://localhost"

    DATABASE_URL: str = "postgresql+asyncpg://workpulse:workpulse_dev_password@localhost:5432/workpulse"
    DATABASE_URL_SYNC: str = "postgresql+psycopg://workpulse:workpulse_dev_password@localhost:5432/workpulse"
    DB_POOL_SIZE: int = 3
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT: int = 15
    DB_POOL_RECYCLE: int = 300
    DB_DISABLE_PREPARED_STATEMENTS: bool = False

    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_RATE_LIMIT_FAIL_OPEN: bool = True
    TRUSTED_PROXY_IPS: str = "127.0.0.1,::1"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REFRESH_TOKEN_REMEMBER_DAYS: int = 30

    @model_validator(mode="after")
    def validate_production_secret(self) -> "Settings":
        if self.APP_ENV.lower() == "production":
            if not self.SECRET_KEY or self.SECRET_KEY == _INSECURE_DEFAULT_SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "SECRET_KEY must be set to a strong secret (>= 32 characters) when APP_ENV is 'production'."
                )
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def trusted_proxy_ips_set(self) -> frozenset[str]:
        return frozenset(ip.strip() for ip in self.TRUSTED_PROXY_IPS.split(",") if ip.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
