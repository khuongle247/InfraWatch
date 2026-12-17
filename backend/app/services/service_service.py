from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppValidationError, ServiceUnavailableError
from app.models.alert import AlertHistory
from app.models.enums import ServiceProtocolEnum
from app.models.infrastructure import Service
from app.schemas.service import ServiceCreateRequest, ServiceDetail, ServiceUpdateRequest
from app.services.service_validation import (
    get_service_or_404,
    service_name_conflict,
    validate_container_ids,
    validate_environment,
    validate_node_ids,
    validate_service_name,
)


_REFERENCE_FIELDS = {
    "services_environment_id_fkey": "environment_id",
    "service_nodes_node_id_fkey": "node_ids",
    "service_containers_container_id_fkey": "container_ids",
}


@asynccontextmanager
async def _service_transaction(db: AsyncSession) -> AsyncIterator[None]:
    """Finish the request transaction, which authentication may already have started."""
    try:
        yield
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        # Another transaction can claim the name or delete a reference after validation.
        error = exc.driver_exception
        sqlstate = getattr(error, "sqlstate", None)
        constraint = getattr(error, "constraint_name", None)
        if sqlstate == "23505" and constraint == "uq_services_env_name":
            raise service_name_conflict() from exc
        if sqlstate == "23503" and constraint in _REFERENCE_FIELDS:
            raise AppValidationError(
                details=[{"field": _REFERENCE_FIELDS[constraint], "issue": "Tài nguyên không còn tồn tại."}],
            ) from exc
        raise
    except (OperationalError, InterfaceError, TimeoutError) as exc:
        await db.rollback()
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
    except Exception:
        await db.rollback()
        raise


async def create_service(db: AsyncSession, payload: ServiceCreateRequest) -> ServiceDetail:
    """Create the service and both sets of mappings in the request's transaction."""
    async with _service_transaction(db):
        await validate_environment(db, payload.environment_id)
        await validate_service_name(db, payload.environment_id, payload.name)
        nodes = await validate_node_ids(db, payload.node_ids)
        containers = await validate_container_ids(db, payload.container_ids)

        service = Service(
            environment_id=payload.environment_id,
            name=payload.name,
            description=payload.description,
            protocol=ServiceProtocolEnum(payload.protocol.value),
            endpoint_url=payload.endpoint_url,
            nodes=nodes,
            containers=containers,
        )
        db.add(service)
        # SQLAlchemy writes the service first, then the two secondary tables.
        await db.flush()
        # Read the populated defaults and assigned collections before commit can expire them.
        return ServiceDetail.model_validate(service)


async def update_service(
    db: AsyncSession, service_id: UUID, payload: ServiceUpdateRequest,
) -> ServiceDetail:
    async with _service_transaction(db):
        service = await get_service_or_404(db, service_id, for_update=True)
        changes = payload.model_dump(exclude_unset=True)
        if "name" in changes and changes["name"] != service.name:
            await validate_service_name(
                db, service.environment_id, changes["name"], exclude_service_id=service.id,
            )

        # Omitted or null mappings are unchanged. Only [] clears a collection.
        node_ids = changes.pop("node_ids", None)
        container_ids = changes.pop("container_ids", None)
        nodes = await validate_node_ids(db, node_ids) if node_ids is not None else None
        containers = await validate_container_ids(db, container_ids) if container_ids is not None else None

        if "protocol" in changes:
            service.protocol = ServiceProtocolEnum(changes["protocol"])
        for field in ("name", "description", "endpoint_url"):
            if field in changes:
                setattr(service, field, changes[field])

        # Loaded collections and validated rows share the session's identity map.
        # SQLAlchemy only inserts/deletes links whose membership changed.
        if nodes is not None:
            service.nodes = nodes
        if containers is not None:
            service.containers = containers

        if db.is_modified(service, include_collections=True):
            # A mapping-only change otherwise never triggers an UPDATE on services.
            service.updated_at = func.statement_timestamp()
            await db.flush()
            await db.refresh(service, attribute_names=["updated_at"])

        alerts = await db.scalars(
            select(AlertHistory)
            .where(AlertHistory.service_id == service.id)
            .order_by(AlertHistory.starts_at.desc())
        )
        return ServiceDetail.model_validate({**vars(service), "alerts": alerts.all()})
