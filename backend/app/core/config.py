from typing import List, Union
from pydantic import PositiveFloat, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "InfraWatch Backend API"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    API_V1_STR: str = "/api/v1"
    DEBUG: bool = False
    AUTH_ENABLED: bool = False
    JWT_SECRET_KEY: SecretStr | None = None
    ALERTMANAGER_WEBHOOK_TOKEN: SecretStr | None = None
    SERVICE_LATENCY_WARNING_MS: PositiveFloat | None = 2000.0


    DATABASE_URL: str 
    
    # Host & Port
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    LOG_LEVEL: str = "INFO"

    # Prometheus Integration Settings
    PROMETHEUS_URL: str = "http://prometheus:9090"
    PROMETHEUS_TIMEOUT_SECONDS: PositiveFloat = 5.0
    PROMETHEUS_NODE_JOB_REGEX: str = "node-exporter-(local|cloud|dc)"

    # Alertmanager Integration Settings
    ALERTMANAGER_URL: str = "http://alertmanager:9093"
    ALERTMANAGER_TIMEOUT: PositiveFloat = 5.0

    # CORS Origins (Allow requests from frontend dashboard)
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()

