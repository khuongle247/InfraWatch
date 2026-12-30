from typing import Literal

from pydantic import BaseModel, field_validator

from .common import UTCDateTime
from .enums import HealthStatus


class DependencyHealth(BaseModel):
    status: Literal["UP", "DOWN"]
    latency_ms: int | None
    version: str | None = None
    error: str | None = None


class HealthCheckResponse(BaseModel):
    status: HealthStatus
    version: str
    uptime_seconds: int
    timestamp: UTCDateTime
    dependencies: dict[str, DependencyHealth]

    @field_validator("dependencies")
    @classmethod
    def validate_dependencies(cls, value: dict[str, DependencyHealth]) -> dict[str, DependencyHealth]:
        if value.keys() != {"postgresql", "prometheus", "alertmanager"}:
            raise ValueError("API-042 yêu cầu đúng ba dịch vụ postgresql, prometheus và alertmanager.")
        return value
