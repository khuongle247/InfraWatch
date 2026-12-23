from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.infrastructure import Environment, Node, Service, ServiceNode
from app.services.service_telemetry import environment_labels


@dataclass(frozen=True)
class AlertInventory:
    environment_id: UUID | None = None
    node_id: UUID | None = None
    service_id: UUID | None = None


def _service_id(labels: dict[str, str]) -> UUID | None:
    try:
        return UUID(labels["service_id"]) if labels.get("service_id") else None
    except ValueError:
        return None


def _node_key(labels: dict[str, str]) -> str:
    return labels.get("node_id") or labels.get("instance", "")


async def resolve_inventories(
    db: AsyncSession, label_sets: Sequence[dict[str, str]],
) -> list[AlertInventory]:
    """Resolve a batch in input order without querying once per alert."""
    if not label_sets:
        return []

    environments = defaultdict(set)
    for env_id, name in await db.execute(select(Environment.id, Environment.name)):
        for alias in environment_labels(env_id, name):
            environments[alias].add(env_id)

    node_keys = {_node_key(labels) for labels in label_sets}
    nodes = {row.node_id: row for row in await db.execute(
        select(Node.node_id, Node.id, Node.environment_id)
        .where(Node.deleted_at.is_(None), Node.node_id.in_(node_keys - {""}))
    )}
    service_ids = {_service_id(labels) for labels in label_sets} - {None}
    names = {labels["service_name"] for labels in label_sets if labels.get("service_name")}
    services = {}
    by_name = {}
    if service_ids or names:
        for row in await db.execute(select(Service.id, Service.name, Service.environment_id).where(
            Service.deleted_at.is_(None), or_(Service.id.in_(service_ids), Service.name.in_(names)),
        )):
            services[row.id] = row
            by_name[row.environment_id, row.name] = row.id

    # A node may run several services. Only infer a link when it is unique.
    by_node = defaultdict(set)
    unlabelled = {
        nodes[_node_key(labels)].id for labels in label_sets
        if not labels.get("service_id") and not labels.get("service_name") and _node_key(labels) in nodes
    }
    if unlabelled:
        for node_id, env_id, service_id in await db.execute(
            select(ServiceNode.node_id, Service.environment_id, Service.id)
            .join(Service, Service.id == ServiceNode.service_id)
            .where(ServiceNode.node_id.in_(unlabelled), Service.deleted_at.is_(None))
        ):
            by_node[node_id, env_id].add(service_id)

    result = []
    for labels in label_sets:
        node = nodes.get(_node_key(labels))
        service = services.get(_service_id(labels))
        scopes = {obj.environment_id for obj in (node, service) if obj is not None}
        if env_label := labels.get("environment_id"):
            explicit_scope = environments.get(env_label.casefold())
            if not explicit_scope:
                result.append(AlertInventory())
                continue
            scopes.update(explicit_scope)
        for key in ("environment", "env"):
            scopes.update(environments.get(labels.get(key, "").casefold(), ()))
        if len(scopes) != 1:
            result.append(AlertInventory())
            continue
        env_id = scopes.pop()
        node_id = node.id if node else None
        service_id = service.id if service else None
        if not labels.get("service_id"):
            if name := labels.get("service_name"):
                service_id = by_name.get((env_id, name))
            elif node_id and len(links := by_node[node_id, env_id]) == 1:
                service_id = next(iter(links))
        result.append(AlertInventory(env_id, node_id, service_id))
    return result
