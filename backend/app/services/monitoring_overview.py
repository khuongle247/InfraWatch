import asyncio
from collections import Counter
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass
from statistics import fmean
from time import perf_counter
from typing import TypeVar
from uuid import UUID

import httpx
from asyncpg import PostgresError
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.integrations.alertmanager.client import OpenAlert, fetch_open_alerts
from app.integrations.prometheus.client import PrometheusClient, PrometheusError, PrometheusTimeoutError, Sample
from app.models.enums import IncidentStatusEnum
from app.models.incident import Incident
from app.models.infrastructure import Environment, Node, Service
from app.schemas.common import WarningItem
from app.schemas.enums import ContainerStatus, NodeStatus, ServiceStatus
from app.schemas.environment import NodeCounts
from app.schemas.overview import (
    AlertCounts, AverageResourceUsage, ContainerCounts, DataSources, IncidentCounts,
    MonitoringOverviewResponse, ServiceCounts, SourceHealth,
)
from app.services.node_telemetry import NodeTelemetry, environment_label, node_job_matcher, node_metric_queries
from app.services.service_telemetry import environment_labels, evaluate_service_status, service_inventory_options


@dataclass
class Inventory:
    nodes: Sequence[Node]
    services: Sequence[Service]
    incidents: IncidentCounts
    scopes: tuple[str, ...]


@dataclass
class OverviewSamples:
    nodes: dict[str, Sample] | None
    containers: tuple
    probes: tuple
    resources: tuple[dict[str, Sample] | None, ...]


async def get_incident_summary(db: AsyncSession, environment_id: UUID | None) -> IncidentCounts:
    statement = select(Incident.status, func.count()).group_by(Incident.status)
    if environment_id is not None:
        statement = statement.where(Incident.environment_id == environment_id)
    counts = dict((await db.execute(statement)).all())
    detected = counts.get(IncidentStatusEnum.DETECTED, 0)
    acknowledged = counts.get(IncidentStatusEnum.ACKNOWLEDGED, 0)
    investigating = counts.get(IncidentStatusEnum.INVESTIGATING, 0)
    return IncidentCounts(
        open=detected + acknowledged + investigating, detected=detected,
        acknowledged=acknowledged, investigating=investigating,
    )


async def _load_inventory(db: AsyncSession, environment_id: UUID | None) -> Inventory:
    nodes = select(Node).where(Node.deleted_at.is_(None)).options(selectinload(Node.containers))
    services = select(Service).where(Service.deleted_at.is_(None)).options(*service_inventory_options())
    scopes = ()
    if environment_id is not None:
        nodes = nodes.where(Node.environment_id == environment_id)
        services = services.where(Service.environment_id == environment_id)
        name = await db.scalar(select(Environment.name).where(Environment.id == environment_id))
        if name is not None:
            scopes = environment_labels(environment_id, name)
    # A single session must issue its SQL statements sequentially.
    return Inventory(
        nodes=(await db.scalars(nodes)).all(),
        services=(await db.scalars(services)).all(),
        incidents=await get_incident_summary(db, environment_id),
        scopes=scopes,
    )


async def _read_prometheus(telemetry: NodeTelemetry) -> OverviewSamples:
    cpu, memory = node_metric_queries()
    root = f'{node_job_matcher()},mountpoint="/"'
    disk = f"100 * (1 - node_filesystem_free_bytes{{{root}}} / node_filesystem_size_bytes{{{root}}})"
    # Reduce to one value per node before averaging, so each node has equal weight.
    nodes, containers, probes, *resources = await asyncio.gather(
        telemetry.nodes(), telemetry.containers(), telemetry.probes(),
        telemetry.fetch(f"avg by (node_id) ({cpu})", raw=False),
        telemetry.fetch(f"avg by (node_id) ({memory})", raw=False),
        telemetry.fetch(f"max by (node_id) ({disk})", raw=False),
    )
    return OverviewSamples(nodes, tuple(containers), tuple(probes), tuple(resources))


async def _read_alerts() -> list[OpenAlert]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        return await fetch_open_alerts(client)


def get_node_summary(statuses: dict[UUID, NodeStatus]) -> NodeCounts:
    counts = Counter(statuses.values())
    return NodeCounts(
        total=len(statuses), up=counts[NodeStatus.UP], down=counts[NodeStatus.DOWN],
        unknown=counts[NodeStatus.UNKNOWN],
    )


def get_container_summary(statuses: dict[UUID, ContainerStatus]) -> ContainerCounts:
    counts = Counter(statuses.values())
    running, exited = counts[ContainerStatus.RUNNING], counts[ContainerStatus.EXITED]
    return ContainerCounts(
        total=len(statuses), running=running, exited=exited, unknown=len(statuses) - running - exited,
    )


def get_service_summary(
    inventory: Inventory, nodes: dict[UUID, NodeStatus], containers: dict[UUID, ContainerStatus],
    probes: tuple, *, scoped: bool,
) -> ServiceCounts:
    counts = Counter()
    for service in inventory.services:
        resources = [nodes[node.id] for node in service.nodes if node.id in nodes]
        resources.extend(containers[c.id] for c in service.containers if c.id in containers)
        status = evaluate_service_status(service, resources, *probes, allow_unscoped=not scoped)
        counts[status] += 1
    return ServiceCounts(
        total=len(inventory.services), up=counts[ServiceStatus.UP], down=counts[ServiceStatus.DOWN],
        degraded=counts[ServiceStatus.DEGRADED], unknown=counts[ServiceStatus.UNKNOWN],
    )


def get_alert_summary(alerts: list[OpenAlert], scope: Inventory | None) -> AlertCounts:
    if scope is not None:
        node_ids = {node.node_id for node in scope.nodes}
        service_ids = {str(service.id) for service in scope.services}
    firing = inhibited = 0
    severities = Counter()
    for alert in alerts:
        labels = alert.labels
        if scope is not None:
            env = environment_label(labels)
            if env:
                if env not in scope.scopes:
                    continue
            elif labels.get("service_id"):
                if labels["service_id"].casefold() not in service_ids:
                    continue
            elif (labels.get("node_id") or labels.get("instance")) not in node_ids:
                continue
        state = alert.status.state.casefold()
        if alert.status.inhibited_by or state == "inhibited":
            inhibited += 1
        elif state in ("active", "firing") and not alert.status.silenced_by:
            firing += 1
            severities[labels.get("severity", "info").casefold()] += 1
    return AlertCounts(
        firing=firing, inhibited=inhibited, critical=severities["critical"],
        warning=severities["warning"], info=severities["info"],
    )


def get_average_resource_usage(samples: OverviewSamples, inventory: Inventory | None) -> AverageResourceUsage | None:
    if all(group is None for group in samples.resources):
        return None
    allowed = {node.node_id for node in inventory.nodes} if inventory is not None else None

    def average(group):
        values = [s.value for key, s in (group or {}).items() if allowed is None or key in allowed]
        return fmean(values) if values else None

    cpu, memory, disk = samples.resources
    return AverageResourceUsage(
        cpu_usage_percent=average(cpu), memory_usage_percent=average(memory), disk_usage_percent=average(disk),
    )


T = TypeVar("T")


def _failure(code: str, exc: Exception) -> str:
    # Upstream exceptions can contain credentials, SQL or private URLs.
    if isinstance(exc, (httpx.TimeoutException, PrometheusTimeoutError, TimeoutError)):
        reason = "Hết thời gian chờ phản hồi."
    elif isinstance(exc, httpx.HTTPStatusError):
        reason = f"HTTP {exc.response.status_code}."
    elif isinstance(exc, ValidationError):
        reason = "Phản hồi không hợp lệ."
    elif isinstance(exc, PrometheusError):
        reason = "Không truy vấn được dữ liệu Prometheus."
    else:
        reason = "Không thể kết nối hoặc đọc dữ liệu."
    return f"{code}: {reason}"


async def _measure(code: str, operation: Awaitable[T]) -> tuple[T | None, SourceHealth]:
    start = perf_counter()
    error = None
    try:
        result = await operation
    except (SQLAlchemyError, PostgresError, OSError, httpx.HTTPError, httpx.InvalidURL,
            ValidationError, PrometheusError) as exc:
        result = None
        error = _failure(code, exc)
    return result, SourceHealth(
        status="DOWN" if error else "UP", latency_ms=round((perf_counter() - start) * 1000), error=error,
    )


async def get_monitoring_overview(
    db: AsyncSession, client: PrometheusClient, environment_id: UUID | None = None,
) -> tuple[MonitoringOverviewResponse, list[WarningItem]]:
    telemetry = NodeTelemetry(client)
    (inventory, pg), (samples, prom), (alerts, am) = await asyncio.gather(
        _measure("DATABASE_UNAVAILABLE", asyncio.wait_for(_load_inventory(db, environment_id), timeout=5)),
        _measure("PROMETHEUS_UNAVAILABLE", _read_prometheus(telemetry)),
        _measure("ALERTMANAGER_UNAVAILABLE", _read_alerts()),
    )
    # NodeTelemetry preserves successful batches even when another query fails.
    if telemetry.first_error:
        prom.status = "DOWN"
        prom.error = _failure("PROMETHEUS_UNAVAILABLE", telemetry.first_error)

    scoped = environment_id is not None
    data = MonitoringOverviewResponse(
        nodes=None, containers=None, services=None, alerts=None, incidents=None, avg_resource_usage=None,
        data_sources=DataSources(postgresql=pg, prometheus=prom, alertmanager=am),
    )
    if inventory is not None:
        node_statuses = {
            node.id: telemetry.node_status(samples.nodes if samples else None, node.node_id)
            for node in inventory.nodes
        }
        container_statuses = {
            c.id: telemetry.container_status(
                samples.containers if samples else (None, None, None),
                node_statuses[node.id], (node.node_id, c.runtime_id),
            )
            for node in inventory.nodes for c in node.containers
        }
        data.nodes = get_node_summary(node_statuses)
        data.containers = get_container_summary(container_statuses)
        data.services = get_service_summary(
            inventory, node_statuses, container_statuses, samples.probes if samples else (None, None), scoped=scoped,
        )
        data.incidents = inventory.incidents
    # Without the inventory, a filtered request must never fall back to global data.
    if not scoped or inventory is not None:
        if samples is not None:
            data.avg_resource_usage = get_average_resource_usage(samples, inventory)
        if alerts is not None:
            data.alerts = get_alert_summary(alerts, inventory if scoped else None)
    warnings = [
        WarningItem(code=code, message=message)
        for source, code, message in (
            (pg, "DATABASE_UNAVAILABLE", "Không thể đọc danh mục tài nguyên và sự cố từ PostgreSQL."),
            (prom, "PROMETHEUS_UNAVAILABLE", "Không lấy được một phần hoặc toàn bộ dữ liệu giám sát."),
            (am, "ALERTMANAGER_UNAVAILABLE", "Không lấy được cảnh báo từ Alertmanager."),
        ) if source.status == "DOWN"
    ]
    return data, warnings
