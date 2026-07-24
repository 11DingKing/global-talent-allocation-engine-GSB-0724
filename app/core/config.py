from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration, sourced from environment / .env file.

    Monetary values are always integer cents; times are IANA timezone strings.
    """

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    PROJECT_NAME: str = "Global Talent Allocation Engine"
    API_V1_STR: str = "/api/v1"

    # PostgreSQL 16
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "talent_engine"
    DATABASE_URL: Optional[str] = None

    # Redis / Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: Optional[str] = None
    CELERY_RESULT_BACKEND: Optional[str] = None
    CELERY_TASK_ALWAYS_EAGER: bool = False

    # Default scoring weights (must sum to 100)
    DEFAULT_WEIGHT_DOMAIN: int = 25
    DEFAULT_WEIGHT_TIMEZONE: int = 20
    DEFAULT_WEIGHT_BUDGET: int = 20
    DEFAULT_WEIGHT_RATING: int = 20
    DEFAULT_WEIGHT_LOAD: int = 15

    # Business hours used for timezone overlap (local 24h clock)
    WORK_HOURS_START: int = 9
    WORK_HOURS_END: int = 18

    def get_database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    def get_celery_broker(self) -> str:
        return self.CELERY_BROKER_URL or self.REDIS_URL

    def get_celery_backend(self) -> str:
        return self.CELERY_RESULT_BACKEND or self.REDIS_URL

    def get_default_weights(self) -> dict[str, int]:
        return {
            "domain": self.DEFAULT_WEIGHT_DOMAIN,
            "timezone": self.DEFAULT_WEIGHT_TIMEZONE,
            "budget": self.DEFAULT_WEIGHT_BUDGET,
            "rating": self.DEFAULT_WEIGHT_RATING,
            "load": self.DEFAULT_WEIGHT_LOAD,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
