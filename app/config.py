from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Database
    database_url: str
    database_url_sync: str

    # Redis / Celery
    redis_url: str
    celery_broker_url: str
    celery_result_backend: str

    # Bank API
    bank_api_base_url: str
    bank_api_timeout: float = 10.0   # seconds
    bank_api_retries: int = 3

    # Celery beat schedule (seconds)
    acquiring_sync_interval: int = 60


settings = Settings()
