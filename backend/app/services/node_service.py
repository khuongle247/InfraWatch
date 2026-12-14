
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Generic, TypeVar

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import ResourceNotFoundError, ServiceUnavailableError
from app.models.infrastructure import Container, Environment, Node, Service, ServiceNode
from app.schemas.common import PaginationInfo, WarningItem
from app.schemas.container import ContainerItem
from app.schemas.node import (
    DCGroup, DCGrouping, NodeDetail, NodeFilterOptions, NodeItem, NodeLatestMetrics,
    NodeSummary, ProviderGroup, ProviderGrouping, RackGroup, RegionGroup,
)
from app.schemas.service import ServiceItem
from app.services.node_telemetry import NodeTelemetry, PrometheusClient

T = TypeVar("T")


@dataclass
class InventoryPage(Generic[T]):
    items: list[T]
    pagination: PaginationInfo
    warnings: list[WarningItem]


def paginate(rows, statuses, sort_specs, page, page_size):
    if statuses:
        rows = [row for row in rows if row[1] in statuses]
    rows.sort(key=lambda row: row[0].id)
    for field, direction in reversed(sort_specs):
        def value(row):
            return row[1] if field == "status" else getattr(row[0], field)

        present = [row for row in rows if value(row) is not None]
        missing = [row for row in rows if value(row) is None]
        rows = sorted(present, key=value, reverse=direction == "desc") + missing
    start = (page - 1) * page_size
    total = len(rows)
    return rows[start:start + page_size], PaginationInfo(
        page=page, page_size=page_size, total_items=total,
        total_pages=(total + page_size - 1) // page_size,
    )


def node_item(node, status):
    return NodeItem(
        id=node.id, node_id=node.node_id, hostname=node.hostname,
        ip_address=str(node.ip_address).split("/", 1)[0],
        environment_id=node.environment_id, env_type=node.environment.type,
        status=status, provider=node.provider, region=node.region, dc=node.dc,
        rack=node.rack, os_info=node.os_info, last_seen_at=node.last_seen_at,
    )


def named_item(schema, row, status):
    return schema.model_validate({**vars(row), "status": status})


async def select_inventory_rows(
    db: Session | AsyncSession, statement: Select[tuple[T]],
) -> Sequence[T]:
    try:
        if isinstance(db, AsyncSession):
            return (await db.scalars(statement)).all()
        return await run_in_threadpool(lambda: db.scalars(statement).all())
    except (OperationalError, InterfaceError, TimeoutError) as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc


class NodeService:
    def __init__(self, db: Session | AsyncSession, prometheus: PrometheusClient):
        self.db = db
        self.telemetry = NodeTelemetry(prometheus)

    async def select_all(self, statement):
        return await select_inventory_rows(self.db, statement)

    @staticmethod
    def node_query(environment_ids=None):
        statement = select(Node).where(Node.deleted_at.is_(None))
        if environment_ids:
            statement = statement.where(Node.environment_id.in_(environment_ids))
        return statement

    async def require_node(self, node_id, *, detail=False):
        statement = self.node_query().where(Node.id == node_id)
        if detail:
            statement = statement.options(joinedload(Node.environment), selectinload(Node.tags))
        nodes = await self.select_all(statement)
        if not nodes:
            raise ResourceNotFoundError(message=f"Không tìm thấy node {node_id}.")
        return nodes[0]

    async def node_rows(self, nodes):
        samples = await self.telemetry.nodes() if nodes else {}
        return [(node, self.telemetry.node_status(samples, node.node_id)) for node in nodes]

    async def list_nodes(
        self, *, page, page_size, environment_id, env_types, statuses, providers,
        regions, dcs, racks, include_latest_metrics, search_query, sort_specs,
    ):
        statement = self.node_query(environment_id).options(joinedload(Node.environment))
        filters = (
            (Node.provider, providers), (Node.region, regions),
            (Node.dc, dcs), (Node.rack, racks),
        )
        for column, values in filters:
            if values:
                statement = statement.where(column.in_(values))
        if env_types:
            statement = statement.where(Node.environment.has(
                Environment.type.in_([value.value for value in env_types])
            ))
        if search_query:
            statement = statement.where(or_(*[
                column.icontains(search_query, autoescape=True)
                for column in (Node.node_id, Node.hostname, func.host(Node.ip_address))
            ]))

        rows = await self.node_rows(await self.select_all(statement))
        selected, pagination = paginate(rows, statuses, sort_specs, page, page_size)
        items = [node_item(*row) for row in selected]
        if include_latest_metrics and items:
            cpu, memory = await self.telemetry.metrics({item.node_id for item in items})
            for item in items:
                item.latest_metrics = None
                if cpu is None or memory is None:
                    continue
                c, m = cpu.get(item.node_id), memory.get(item.node_id)
                if c or m:
                    item.latest_metrics = NodeLatestMetrics(
                        cpu_usage_percent=c.value if c else None,
                        memory_usage_percent=m.value if m else None,
                        collected_at=datetime.fromtimestamp(
                            max(sample.timestamp for sample in (c, m) if sample), UTC
                        ),
                    )
        return InventoryPage(items, pagination, self.telemetry.warnings)

    async def get_filter_options(self, *, environment_id):
        nodes = await self.select_all(self.node_query(environment_id))
        fields = {}
        for field in ("provider", "region", "dc", "rack"):
            fields[f"{field}s"] = sorted({
                value for node in nodes if (value := getattr(node, field)) and value.strip()
            })
        rows = await self.node_rows(nodes)
        return NodeFilterOptions(
            **fields, statuses=sorted({status for _, status in rows})
        ), self.telemetry.warnings

    async def get_grouped_nodes(self, *, environment_id, statuses, group_by):
        nodes = await self.select_all(self.node_query(environment_id).order_by(Node.node_id))
        rows = await self.node_rows(nodes)
        is_dc = group_by == "dc_rack"
        outer, inner = ("dc", "rack") if is_dc else ("provider", "region")
        tree = {}
        for node, status in rows:
            if statuses and status not in statuses:
                continue
            parent, leaf = (
                value if value and value.strip() else None
                for value in (getattr(node, outer), getattr(node, inner))
            )
            tree.setdefault(parent, {}).setdefault(leaf, []).append(
                named_item(NodeSummary, node, status)
            )

        def label_order(label):
            return label is None, label or ""

        groups = []
        for label in sorted(tree, key=label_order):
            leaves = []
            for key in sorted(tree[label], key=label_order):
                summaries = tree[label][key]
                counts = Counter(node.status for node in summaries)
                stats = dict(
                    total=len(summaries), up=counts["UP"], down=counts["DOWN"],
                    unknown=counts["UNKNOWN"], nodes=summaries,
                )
                leaves.append(RackGroup(rack=key, **stats) if is_dc else RegionGroup(region=key, **stats))
            groups.append(DCGroup(dc=label, racks=leaves) if is_dc else ProviderGroup(provider=label, regions=leaves))
        result = DCGrouping(groups=groups) if is_dc else ProviderGrouping(groups=groups)
        return result, self.telemetry.warnings

    async def get_node_by_id(self, *, node_id):
        node = await self.require_node(node_id, detail=True)
        samples = await self.telemetry.nodes()
        sample = (samples or {}).get(node.node_id)
        item = node_item(node, self.telemetry.node_status(samples, node.node_id))
        detail = NodeDetail(
            **item.model_dump(exclude_unset=True), agent_version=node.agent_version,
            is_monitored=node.is_monitored, metadata=node.metadata_,
            tags=sorted(node.tags, key=lambda tag: tag.tag_key),
            labels=sample.labels if sample else {}, created_at=node.created_at, updated_at=node.updated_at,
        )
        return detail, self.telemetry.warnings

    async def list_node_containers(self, *, node_id, page, page_size, statuses, search_query, sort_specs):
        node = await self.require_node(node_id)
        statement = select(Container).where(Container.node_id == node_id)
        if search_query:
            statement = statement.where(or_(
                Container.name.icontains(search_query, autoescape=True),
                Container.image.icontains(search_query, autoescape=True),
            ))
        containers = await self.select_all(statement)
        samples = await self.telemetry.nodes() if containers else {}
        parent_status = self.telemetry.node_status(samples, node.node_id)
        telemetry = await self.telemetry.containers() if parent_status == "UP" else (None, None, None)
        rows = [
            (container, self.telemetry.container_status(
                telemetry, parent_status, (node.node_id, container.runtime_id)
            ))
            for container in containers
        ]
        selected, pagination = paginate(rows, statuses, sort_specs, page, page_size)
        return InventoryPage(
            [named_item(ContainerItem, *row) for row in selected], pagination, self.telemetry.warnings
        )

    async def list_node_services(self, *, node_id, page, page_size, statuses, search_query, sort_specs):
        await self.require_node(node_id)
        statement = (
            select(Service)
            .join(ServiceNode, ServiceNode.service_id == Service.id)
            .where(ServiceNode.node_id == node_id, Service.deleted_at.is_(None))
            .options(selectinload(Service.nodes), selectinload(Service.containers).joinedload(Container.node))
        )
        if search_query:
            statement = statement.where(Service.name.icontains(search_query, autoescape=True))
        services = await self.select_all(statement)
        node_samples = await self.telemetry.nodes() if services else {}
        container_samples = (None, None, None)
        if any(
            container.node.deleted_at is None
            and self.telemetry.node_status(node_samples, container.node.node_id) == "UP"
            for service in services for container in service.containers
        ):
            container_samples = await self.telemetry.containers()
        probes, latencies = await self.telemetry.probes() if any(
            service.endpoint_url and service.is_monitored for service in services
        ) else ({}, {})

        rows = []
        for service in services:
            resources = [
                self.telemetry.node_status(node_samples, node.node_id)
                for node in service.nodes if node.deleted_at is None
            ]
            resources.extend(
                self.telemetry.container_status(
                    container_samples, self.telemetry.node_status(node_samples, container.node.node_id),
                    (container.node.node_id, container.runtime_id),
                )
                for container in service.containers if container.node.deleted_at is None
            )
            probe_configured = bool(service.endpoint_url and service.is_monitored)
            probe = latency = None
            if probe_configured:
                probe = (probes or {}).get(str(service.id)) or (probes or {}).get(service.endpoint_url)
                latency = (latencies or {}).get(str(service.id)) or (latencies or {}).get(service.endpoint_url)
            rows.append((service, self.telemetry.service_status(resources, probe_configured, probe, latency)))

        selected, pagination = paginate(rows, statuses, sort_specs, page, page_size)
        return InventoryPage(
            [named_item(ServiceItem, *row) for row in selected], pagination, self.telemetry.warnings
        )
