import asyncio
from collections import Counter, defaultdict
from collections.abc import Sequence
from uuid import UUID

from httpx import AsyncClient, HTTPError, InvalidURL
from pydantic import BaseModel, TypeAdapter
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ResourceNotFoundError
from app.models.alert import AlertHistory
from app.models.infrastructure import Service
from app.schemas.alert import AlertHistoryResponse
from app.schemas.common import WarningItem
from app.schemas.container import ContainerItem
from app.schemas.enums import ContainerStatus, ServiceProtocol, ServiceStatus
from app.schemas.node import NodeSummary
from app.schemas.service import ServiceDetail, ServiceItem
from app.services.node_service import InventoryPage, named_item, paginate, select_inventory_rows
from app.services.node_telemetry import NodeTelemetry, PrometheusClient, environment_label
from app.services.service_telemetry import (
    ServiceHealth, get_service_health, service_environment_labels, service_inventory_options,
)


class _OpenAlert(BaseModel):
    labels: dict[str, str]


_OPEN_ALERTS = TypeAdapter(list[_OpenAlert])


async def _get_open_alerts() -> list[_OpenAlert] | None:
    try:
        async with AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts")
            response.raise_for_status()
        return _OPEN_ALERTS.validate_json(response.content)
    except (HTTPError, InvalidURL, TimeoutError, ValueError):
        return None


def _count_service_alerts(services: Sequence[Service], alerts: list[_OpenAlert]) -> Counter[str]:
    scopes_by_id = {str(service.id): service_environment_labels(service) for service in services}
    ids_by_name: dict[tuple[str, str], set[str]] = defaultdict(set)
    for service in services:
        service_id = str(service.id)
        for scope in scopes_by_id[service_id]:
            ids_by_name[scope, service.name].add(service_id)

    counts: Counter[str] = Counter()
    for alert in alerts:
        scope = environment_label(alert.labels)
        if service_id := alert.labels.get("service_id", "").casefold():
            if service_id in scopes_by_id and (not scope or scope in scopes_by_id[service_id]):
                counts[service_id] += 1
        else:
            candidates = ids_by_name.get((scope, alert.labels.get("service_name", "")), ())
            if len(candidates) == 1:
                counts[next(iter(candidates))] += 1
    return counts


class ServiceInventory:
    def __init__(self, db: Session | AsyncSession, prometheus: PrometheusClient):
        self.db = db
        self.prometheus = prometheus

    @staticmethod
    def _active_services():
        return select(Service).where(Service.deleted_at.is_(None)).options(*service_inventory_options())

    async def _monitor_services(
        self, services: Sequence[Service],
    ) -> tuple[ServiceHealth, Counter[str] | None, list[WarningItem]]:
        telemetry = NodeTelemetry(self.prometheus)
        if not services:
            return ServiceHealth([], {}, {}), Counter(), telemetry.warnings

        health, alerts = await asyncio.gather(get_service_health(services, telemetry), _get_open_alerts())
        if alerts is None:
            telemetry.warnings.append(WarningItem(
                code="ALERTMANAGER_UNAVAILABLE",
                message="Không lấy được số alert hiện hành từ Alertmanager.",
            ))
            return health, None, telemetry.warnings
        counts = _count_service_alerts(services, alerts) if alerts else Counter()
        return health, counts, telemetry.warnings

    async def list_services(
        self,
        *,
        page: int,
        page_size: int,
        environment_ids: Sequence[UUID] | None,
        statuses: Sequence[ServiceStatus] | None,
        protocols: Sequence[ServiceProtocol] | None,
        search_query: str | None,
        sort_specs: Sequence[tuple[str, str]],
    ) -> InventoryPage[ServiceItem]:
        statement = self._active_services()
        if environment_ids:
            statement = statement.where(Service.environment_id.in_(environment_ids))
        if protocols:
            statement = statement.where(Service.protocol.in_([protocol.value for protocol in protocols]))
        if search_query:
            statement = statement.where(or_(
                Service.name.icontains(search_query, autoescape=True),
                Service.endpoint_url.icontains(search_query, autoescape=True),
            ))

        services = await select_inventory_rows(self.db, statement)
        health, counts, warnings = await self._monitor_services(services)
        selected, pagination = paginate(health.rows, statuses, sort_specs, page, page_size)
        items = [
            ServiceItem.model_validate({
                **vars(service), "status": status,
                "open_alert_count": counts[str(service.id)] if counts is not None else None,
            })
            for service, status in selected
        ]
        return InventoryPage(items, pagination, warnings)

    async def get_service_by_id(self, *, service_id: UUID) -> tuple[ServiceDetail, list[WarningItem]]:
        services = await select_inventory_rows(self.db, self._active_services().where(Service.id == service_id))
        if not services:
            raise ResourceNotFoundError(message=f"Không tìm thấy service {service_id}.")

        history = await select_inventory_rows(self.db, (
            select(AlertHistory)
            .where(AlertHistory.service_id == service_id)
            .order_by(AlertHistory.starts_at.desc(), AlertHistory.id)
        ))
        health, counts, warnings = await self._monitor_services(services)
        service, status = health.rows[0]
        nodes = [
            named_item(NodeSummary, node, health.node_statuses[node.id])
            for node in sorted(service.nodes, key=lambda node: node.node_id)
            if node.deleted_at is None
        ]
        containers = [
            named_item(ContainerItem, container, health.container_statuses.get(container.id, ContainerStatus.UNKNOWN))
            for container in sorted(service.containers, key=lambda container: (container.name, container.id))
        ]
        detail = ServiceDetail.model_validate({
            **vars(service), "status": status,
            "open_alert_count": counts[str(service.id)] if counts is not None else None,
            "nodes": nodes, "containers": containers,
            "alerts": [AlertHistoryResponse.model_validate(alert) for alert in history],
        })
        return detail, warnings
