from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.incident import Incident, IncidentEvent


async def count_incident_events(db: AsyncSession, incident_id: UUID) -> int | None:
    """A missing incident has no group. An existing one without events has a count of zero."""
    return await db.scalar(
        select(func.count(IncidentEvent.id))
        .select_from(Incident)
        .outerjoin(IncidentEvent, IncidentEvent.incident_id == Incident.id)
        .where(Incident.id == incident_id)
        .group_by(Incident.id)
    )


async def list_incident_events(
    db: AsyncSession, incident_id: UUID, *, offset: int, limit: int, descending: bool,
) -> Sequence[IncidentEvent]:
    order = desc if descending else asc
    statement = (
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident_id)
        .order_by(order(IncidentEvent.created_at), order(IncidentEvent.id))
        .offset(offset).limit(limit)
    )
    return (await db.scalars(statement)).all()


async def lock_incident(db: AsyncSession, incident_id: UUID) -> Incident | None:
    """Read the latest committed state after waiting for any concurrent writer."""
    return await db.scalar(
        select(Incident).where(Incident.id == incident_id)
        .with_for_update().execution_options(populate_existing=True)
    )


async def set_transition_actor(db: AsyncSession, actor_id: UUID | None) -> None:
    # Local to this transaction, including on pooled connections.
    await db.scalar(select(func.set_config("infrawatch.actor_id", str(actor_id) if actor_id else "", True)))
