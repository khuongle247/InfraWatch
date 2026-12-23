from datetime import datetime
from typing import TypeVar

from httpx import AsyncClient, InvalidURL, RequestError, TimeoutException
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.core.config import settings
from app.core.exceptions import ServiceUnavailableError, UpstreamError, UpstreamTimeoutError


class Receiver(BaseModel):
    name: str


class AlertStatus(BaseModel):
    state: str = "active"
    inhibited_by: list[str] = Field(default_factory=list, alias="inhibitedBy")
    silenced_by: list[str] = Field(default_factory=list, alias="silencedBy")


class OpenAlert(BaseModel):
    labels: dict[str, str]
    status: AlertStatus = Field(default_factory=AlertStatus)
    annotations: dict[str, str] = Field(default_factory=dict)
    fingerprint: str | None = None
    starts_at: datetime | None = Field(default=None, alias="startsAt")
    ends_at: datetime | None = Field(default=None, alias="endsAt")
    updated_at: datetime | None = Field(default=None, alias="updatedAt")
    generator_url: str | None = Field(default=None, alias="generatorURL")
    receivers: list[Receiver] = Field(default_factory=list)


class AlertGroup(BaseModel):
    labels: dict[str, str]
    receiver: Receiver
    alerts: list[OpenAlert]


_OPEN_ALERTS = TypeAdapter(list[OpenAlert])
_ALERT_GROUPS = TypeAdapter(list[AlertGroup])
T = TypeVar("T")


class AlertmanagerClient:
    async def get_alerts(self) -> list[OpenAlert]:
        return await self._request("alerts", _OPEN_ALERTS)

    async def get_alert_groups(self) -> list[AlertGroup]:
        return await self._request("alerts/groups", _ALERT_GROUPS)

    async def _request(self, endpoint: str, adapter: TypeAdapter[T]) -> T:
        url = f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/{endpoint}"
        try:
            async with AsyncClient(timeout=settings.ALERTMANAGER_TIMEOUT) as client:
                response = await client.get(url)
        except TimeoutException as exc:
            raise UpstreamTimeoutError("Truy vấn Alertmanager vượt quá thời gian chờ.") from exc
        except (RequestError, InvalidURL) as exc:
            raise ServiceUnavailableError(
                code="ALERTMANAGER_UNAVAILABLE", message="Không thể kết nối tới Alertmanager.",
            ) from exc

        if not response.is_success:
            raise UpstreamError(f"Alertmanager trả về HTTP {response.status_code}.")
        try:
            return adapter.validate_json(response.content)
        except ValidationError as exc:
            raise UpstreamError("Phản hồi từ Alertmanager không hợp lệ.") from exc
