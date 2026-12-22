import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import joinedload, selectinload

from app.models.infrastructure import Container, Node, Service
from app.schemas.enums import ContainerStatus, NodeStatus, ServiceStatus
from app.services.node_telemetry import NodeTelemetry

ENVIRONMENT_LABELS = {"local server": "local", "aws cloud": "cloud", "hcm core dc": "dc"}


@dataclass
class ServiceHealth:
    rows: list[tuple[Service, ServiceStatus]]
    node_statuses: dict[UUID, NodeStatus]
    container_statuses: dict[UUID, ContainerStatus]


def environment_labels(environment_id: UUID, name: str) -> tuple[str, ...]:
    name = name.casefold()
    labels = (str(environment_id), name)
    return (*labels, ENVIRONMENT_LABELS[name]) if name in ENVIRONMENT_LABELS else labels


def service_environment_labels(service: Service) -> tuple[str, ...]:
    return environment_labels(service.environment_id, service.environment.name)


def evaluate_service_status(
    service: Service, resources, probes, latencies, *, allow_unscoped: bool = True,
) -> ServiceStatus:
    configured = bool(service.endpoint_url and service.is_monitored)
    probe = latency = None
    if configured:
        scopes = service_environment_labels(service)
        if allow_unscoped:
            scopes = (*scopes, "")
        keys = [str(service.id), *((scope, service.endpoint_url) for scope in scopes)]
        probe = next((probes[key] for key in keys if probes and key in probes), None)
        latency = next((latencies[key] for key in keys if latencies and key in latencies), None)
    return NodeTelemetry.service_status(resources, configured, probe, latency)


def service_inventory_options():
    return (
        joinedload(Service.environment).lazyload("*"),
        selectinload(Service.nodes.and_(Node.deleted_at.is_(None))),
        selectinload(Service.containers).joinedload(Container.node),
    )


async def get_service_health(services: Sequence[Service], telemetry: NodeTelemetry) -> ServiceHealth:
    linked_nodes = {
        service.id: [node for node in service.nodes if node.deleted_at is None]
        for service in services
    }
    linked_containers = {
        service.id: [container for container in service.containers if container.node.deleted_at is None]
        for service in services
    }
    containers_by_id = {
        container.id: container for containers in linked_containers.values() for container in containers
    }
    nodes_by_id = {node.id: node for nodes in linked_nodes.values() for node in nodes}
    nodes_by_id.update({container.node_id: container.node for container in containers_by_id.values()})
    has_probes = any(service.endpoint_url and service.is_monitored for service in services)
    if nodes_by_id and has_probes:
        node_samples, (probes, latencies) = await asyncio.gather(telemetry.nodes(), telemetry.probes())
    else:
        node_samples = await telemetry.nodes() if nodes_by_id else {}
        probes, latencies = await telemetry.probes() if has_probes else ({}, {})

    node_statuses = {
        node_id: telemetry.node_status(node_samples, node.node_id) for node_id, node in nodes_by_id.items()
    }
    container_samples = (None, None, None)
    if any(node_statuses[container.node_id] == NodeStatus.UP for container in containers_by_id.values()):
        container_samples = await telemetry.containers()
    container_statuses = {
        container.id: telemetry.container_status(
            container_samples, node_statuses[container.node_id], (container.node.node_id, container.runtime_id),
        )
        for container in containers_by_id.values()
    }

    rows = []
    for service in services:
        resources: list[NodeStatus | ContainerStatus] = [
            node_statuses[node.id] for node in linked_nodes[service.id]
        ]
        resources.extend(container_statuses[container.id] for container in linked_containers[service.id])
        rows.append((service, evaluate_service_status(service, resources, probes, latencies)))
    return ServiceHealth(rows, node_statuses, container_statuses)
