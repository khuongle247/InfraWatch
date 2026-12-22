from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, contains_eager

from app.core.exceptions import ResourceNotFoundError
from app.integrations.prometheus.client import PrometheusClient
from app.models.infrastructure import Container, Node
from app.schemas.common import WarningItem
from app.schemas.container import ContainerDetail, ContainerItem, ContainerLatestMetrics
from app.schemas.enums import ContainerStatus, NodeStatus
from app.schemas.metrics import (
    ContainerInstantMetricsQuery, ContainerRangeMetricsQuery, InstantMetricsResponse, RangeMetricsResponse,
)
from app.schemas.node import NodeSummary
from app.services.metrics import fetch_metrics, fetch_range_metrics, instant_value
from app.services.node_service import InventoryPage, named_item, paginate, select_inventory_rows
from app.services.node_telemetry import NodeTelemetry, container_expressions, container_key


def _container_inventory_query() -> Select[tuple[Container]]:
    return (
        select(Container)
        .join(Container.node)
        .where(Node.deleted_at.is_(None))
        .options(contains_eager(Container.node))
    )


async def _container_rows(
    containers: Sequence[Container], telemetry: NodeTelemetry,
) -> tuple[list[tuple[Container, ContainerStatus]], dict[str, NodeStatus]]:
    if not containers:
        return [], {}

    node_samples = await telemetry.nodes()
    node_statuses = {
        node_id: telemetry.node_status(node_samples, node_id)
        for node_id in {container.node.node_id for container in containers}
    }
    samples = (None, None, None)
    if NodeStatus.UP in node_statuses.values():
        samples = await telemetry.containers()

    rows = []
    for container in containers:
        node_id = container.node.node_id
        status = telemetry.container_status(samples, node_statuses[node_id], (node_id, container.runtime_id))
        rows.append((container, status))
    return rows, node_statuses


class ContainerService:
    def __init__(self, db: Session | AsyncSession, prometheus: PrometheusClient):
        self.db = db
        self.prometheus = prometheus

    async def list_containers(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        node_ids: Sequence[UUID] | None = None,
        environment_ids: Sequence[UUID] | None = None,
        statuses: Sequence[ContainerStatus] | None = None,
        search_query: str | None = None,
        sort_specs: Sequence[tuple[str, str]] = (("name", "asc"),),
        include_latest_metrics: bool = False,
    ) -> InventoryPage[ContainerItem]:
        statement = _container_inventory_query()
        if node_ids:
            statement = statement.where(Container.node_id.in_(node_ids))
        if environment_ids:
            statement = statement.where(Node.environment_id.in_(environment_ids))
        if search_query:
            statement = statement.where(or_(
                Container.name.icontains(search_query, autoescape=True),
                Container.runtime_id.icontains(search_query, autoescape=True),
                Container.image.icontains(search_query, autoescape=True),
            ))

        containers = await select_inventory_rows(self.db, statement)
        telemetry = NodeTelemetry(self.prometheus)
        rows, _ = await _container_rows(containers, telemetry)
        selected, pagination = paginate(rows, statuses, sort_specs, page, page_size)
        items = [named_item(ContainerItem, *row) for row in selected]
        if include_latest_metrics and items:
            keys = [(container.node.node_id, container.runtime_id) for container, _ in selected]
            cpu_samples, memory_samples = await telemetry.container_metrics(set(keys))
            cpu_samples = cpu_samples or {}
            memory_samples = memory_samples or {}
            for item, key in zip(items, keys, strict=True):
                cpu = cpu_samples.get(key)
                memory = memory_samples.get(key)
                item.latest_metrics = None
                if cpu is not None or memory is not None:
                    item.latest_metrics = ContainerLatestMetrics(
                        cpu_usage_percent=cpu.value if cpu is not None else None,
                        memory_usage_bytes=int(memory.value) if memory is not None else None,
                        collected_at=max(sample.collected_at for sample in (cpu, memory) if sample),
                    )
        return InventoryPage(items, pagination, telemetry.warnings)

    async def require_container(self, container_id: UUID) -> Container:
        statement = _container_inventory_query().where(Container.id == container_id)
        containers = await select_inventory_rows(self.db, statement)
        if not containers:
            raise ResourceNotFoundError(message=f"Không tìm thấy container {container_id}.")
        return containers[0]

    async def instant_metrics(
        self, container_id: UUID, params: ContainerInstantMetricsQuery,
    ) -> InstantMetricsResponse:
        container = await self.require_container(container_id)
        identity = (container.node.node_id, container.runtime_id)
        results = await fetch_metrics(
            container_expressions(*identity), params.metric_keys, self.prometheus.query, datetime.now(UTC),
        )
        metrics = {}
        for key, samples in results:
            matches = (sample for sample in samples if container_key(sample) == identity)
            latest = max(matches, key=lambda sample: sample.timestamp, default=None)
            metrics[key] = instant_value(params.units[key], latest)
        return InstantMetricsResponse(target_id=container.id, target_type="container", metrics=metrics)

    async def range_metrics(
        self, container_id: UUID, params: ContainerRangeMetricsQuery,
    ) -> RangeMetricsResponse:
        container = await self.require_container(container_id)
        identity = (container.node.node_id, container.runtime_id)
        return await fetch_range_metrics(
            self.prometheus, params, container_expressions(*identity),
            target_id=container.id, target_type="container",
            matches=lambda row: container_key(row) == identity,
        )

    async def get_container_by_id(self, *, container_id: UUID) -> tuple[ContainerDetail, list[WarningItem]]:
        container = await self.require_container(container_id)
        telemetry = NodeTelemetry(self.prometheus)
        rows, node_statuses = await _container_rows([container], telemetry)
        _, status = rows[0]
        node = named_item(NodeSummary, container.node, node_statuses[container.node.node_id])
        detail = ContainerDetail.model_validate({**vars(container), "status": status, "node": node})
        return detail, telemetry.warnings
