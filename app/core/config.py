from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    PROJECT_NAME: str = "Global Talent Allocation Engine"
    API_V1_STR: str = "/api/v1"

    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "talent_engine"
    DATABASE_URL: Optional[str] = None

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: Optional[str] = None
    CELERY_RESULT_BACKEND: Optional[str] = None

    DEFAULT_WEIGHT_DOMAIN: int = 25
    DEFAULT_WEIGHT_TIMEZONE: int = 20
    DEFAULT_WEIGHT_BUDGET: int = 20
    DEFAULT_WEIGHT_RATING: int = 20
    DEFAULT_WEIGHT_LOAD: int = 15

    def get_database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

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

    model_config = {"env_file": ".env", "case_sensitive": True}


settings = Settings()
