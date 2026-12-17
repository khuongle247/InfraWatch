"""Read-only checks for Service creation and partial updates."""

from collections.abc import Sequence
from typing import TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppValidationError, ResourceConflictError, ResourceNotFoundError
from app.models.infrastructure import Container, Environment, Node, Service
from app.services.node_service import NodeService, select_inventory_rows

_Resource = TypeVar("_Resource", Node, Container)


async def validate_environment(db: Session | AsyncSession, environment_id: UUID) -> None:
    # Environment has no deleted_at. Selecting the PK avoids loading its inventory.
    statement = select(Environment.id).where(Environment.id == environment_id)
    if not await select_inventory_rows(db, statement.execution_options(autoflush=False)):
        raise AppValidationError(
            details=[{"field": "environment_id", "issue": f"Không tìm thấy môi trường {environment_id}."}],
        )


async def get_service_or_404(
    db: Session | AsyncSession, service_id: UUID, *, for_update: bool = False,
) -> Service:
    statement = select(Service).where(Service.id == service_id, Service.deleted_at.is_(None))
    if for_update:
        # Serialize PATCHes before reading the mappings each request will reconcile.
        statement = (
            statement.with_for_update()
            .options(selectinload(Service.nodes), selectinload(Service.containers))
            .execution_options(populate_existing=True)
        )
    services = await select_inventory_rows(db, statement.execution_options(autoflush=False))
    if not services:
        raise ResourceNotFoundError(message=f"Không tìm thấy dịch vụ {service_id}.")
    return services[0]


def service_name_conflict() -> ResourceConflictError:
    return ResourceConflictError(
        message="Tên dịch vụ đã tồn tại trong môi trường này.",
        details=[{"field": "name", "issue": "Tên dịch vụ bị trùng."}],
    )


async def validate_service_name(
    db: Session | AsyncSession,
    environment_id: UUID,
    name: str,
    *,
    exclude_service_id: UUID | None = None,
) -> None:
    """Match the exact comparison and partial predicate of uq_services_env_name."""
    statement = select(Service.id).where(
        Service.environment_id == environment_id,
        Service.name == name,
        Service.deleted_at.is_(None),
    )
    if exclude_service_id is not None:
        statement = statement.where(Service.id != exclude_service_id)
    if await select_inventory_rows(db, statement.execution_options(autoflush=False)):
        raise service_name_conflict()


def _validated_resources(
    field: str, ids: Sequence[UUID], resources: Sequence[_Resource],
) -> list[_Resource]:
    """Report every missing ID once, or return all resources in request order."""
    by_id = {resource.id: resource for resource in resources}
    errors = [
        {"field": field, "issue": f"Không tìm thấy tài nguyên {resource_id}."}
        for resource_id in ids if resource_id not in by_id
    ]
    if errors:
        raise AppValidationError(details=errors)
    return [by_id[resource_id] for resource_id in ids]


async def validate_node_ids(
    db: Session | AsyncSession, node_ids: Sequence[UUID],
) -> list[Node]:
    ids = list(dict.fromkeys(node_ids))
    if not ids:
        return []

    # API-009 already supports service mappings spanning multiple environments.
    statement = NodeService.node_query().where(Node.id.in_(ids))
    nodes = await select_inventory_rows(db, statement.execution_options(autoflush=False))
    return _validated_resources("node_ids", ids, nodes)


async def validate_container_ids(
    db: Session | AsyncSession, container_ids: Sequence[UUID],
) -> list[Container]:
    ids = list(dict.fromkeys(container_ids))
    if not ids:
        return []

    statement = (
        select(Container)
        .join(Container.node)
        .where(Container.id.in_(ids), Node.deleted_at.is_(None))
    )
    containers = await select_inventory_rows(db, statement.execution_options(autoflush=False))
    return _validated_resources("container_ids", ids, containers)
