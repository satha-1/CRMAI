
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Load settings from environment variables and .env file
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )

    service_name: str = "service-skeleton"
    database_url: str
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
