from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="GTAE_", extra="ignore")

    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/gtae"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = ""
    celery_result_backend: str = ""

    api_prefix: str = "/api/v1"
    default_working_hours_start: int = 9
    default_working_hours_end: int = 17

    def __init__(self, **data):
        super().__init__(**data)
        if not self.celery_broker_url:
            self.celery_broker_url = self.redis_url
        if not self.celery_result_backend:
            self.celery_result_backend = self.redis_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
