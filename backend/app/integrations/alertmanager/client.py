from httpx import AsyncClient
from pydantic import BaseModel, Field, TypeAdapter

from app.core.config import settings


class AlertStatus(BaseModel):
    state: str = "active"
    inhibited_by: list[str] = Field(default_factory=list, alias="inhibitedBy")
    silenced_by: list[str] = Field(default_factory=list, alias="silencedBy")


class OpenAlert(BaseModel):
    labels: dict[str, str]
    status: AlertStatus = Field(default_factory=AlertStatus)


_OPEN_ALERTS = TypeAdapter(list[OpenAlert])


async def fetch_open_alerts(client: AsyncClient) -> list[OpenAlert]:
    response = await client.get(f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts")
    response.raise_for_status()
    return _OPEN_ALERTS.validate_json(response.content)
