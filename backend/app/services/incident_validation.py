"""Read-only checks for incident references and BR-009."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.exceptions import (
    AppValidationError, InvalidStateTransitionError, ResourceConflictError, ResourceNotFoundError,
)
from app.models.alert import AlertHistory
from app.models.enums import IncidentStatusEnum as Status
from app.models.incident import Incident, IncidentAlert
from app.models.user import User
from app.schemas.incident import IncidentCreateRequest
from app.services.service_validation import validate_environment


ALLOWED_TRANSITIONS = {
    Status.DETECTED: {Status.ACKNOWLEDGED, Status.INVESTIGATING, Status.RESOLVED},
    Status.ACKNOWLEDGED: {Status.INVESTIGATING, Status.RESOLVED},
    Status.INVESTIGATING: {Status.RESOLVED},
    Status.RESOLVED: {Status.CLOSED, Status.INVESTIGATING},
    Status.CLOSED: set(),
}


def validate_transition(current: Status, target: Status) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidStateTransitionError(
            details=[{"field": "status", "issue": f"Không thể chuyển từ {current.value} sang {target.value}."}],
        )


async def validate_assignee(db: AsyncSession, assignee_id: UUID | None) -> User | None:
    if assignee_id is None:
        return None
    assignee = await db.get(User, assignee_id)
    if assignee is None:
        raise AppValidationError(
            details=[{"field": "assignee_id", "issue": f"Không tìm thấy người xử lý {assignee_id}."}],
        )
    return assignee


async def get_incident_or_404(db: AsyncSession, incident_id: UUID) -> Incident:
    incident = await db.scalar(
        select(Incident).where(Incident.id == incident_id)
        .options(joinedload(Incident.assignee).load_only(User.id, User.full_name))
    )
    if incident is None:
        raise ResourceNotFoundError(f"Không tìm thấy sự cố {incident_id}.")
    return incident


async def latest_alerts(
    db: AsyncSession, environment_id: UUID, fingerprints: Sequence[str],
) -> dict[str, AlertHistory]:
    """Prefer the latest occurrence in scope. Keep a foreign match only to report a BR-009 error."""
    if not fingerprints:
        return {}
    key = func.lower(AlertHistory.fingerprint)
    rows = await db.scalars(
        select(AlertHistory)
        .where(key.in_(fingerprints))
        .ext(distinct_on(key))
        .order_by(
            key, (AlertHistory.environment_id == environment_id).desc().nulls_last(),
            AlertHistory.starts_at.desc(), AlertHistory.id,
        )
    )
    return {row.fingerprint.lower(): row for row in rows.all()}


async def validate_alerts(
    db: AsyncSession, environment_id: UUID, fingerprints: Sequence[str],
) -> list[AlertHistory]:
    keys = [fp.lower() for fp in fingerprints]
    seen = set()
    for key in keys:
        if key in seen:
            raise ResourceConflictError(
                message="Không thể liên kết cùng cảnh báo hai lần với một sự cố.",
                details=[{"field": "alert_fingerprints", "issue": f"Fingerprint bị trùng: {key}."}],
            )
        seen.add(key)

    alerts = await latest_alerts(db, environment_id, keys)
    errors = []
    for key in keys:
        if key not in alerts:
            issue = f"Không tìm thấy cảnh báo {key} trong lịch sử."
        elif alerts[key].environment_id != environment_id:
            issue = f"Cảnh báo {key} không thuộc môi trường của sự cố."
        else:
            continue
        errors.append({"field": "alert_fingerprints", "issue": issue})
    if errors:
        raise AppValidationError(details=errors)
    return [alerts[key] for key in keys]


async def validate_new_links(
    db: AsyncSession, incident: Incident, fingerprints: Sequence[str],
) -> list[AlertHistory]:
    if incident.status == Status.CLOSED:
        raise InvalidStateTransitionError("Không thể liên kết thêm cảnh báo vào sự cố đã đóng.")

    alerts = await validate_alerts(db, incident.environment_id, fingerprints)
    existing = (await db.scalars(
        select(IncidentAlert.alert_fingerprint).where(
            IncidentAlert.incident_id == incident.id,
            func.lower(IncidentAlert.alert_fingerprint).in_([fp.lower() for fp in fingerprints]),
        )
    )).all()
    if existing:
        raise ResourceConflictError(
            message="Cảnh báo đã được liên kết với sự cố này.",
            details=[
                {"field": "alert_fingerprints", "issue": f"Fingerprint đã liên kết: {fp}."}
                for fp in sorted(existing)
            ],
        )
    return alerts


async def validate_create(
    db: AsyncSession, payload: IncidentCreateRequest,
) -> tuple[User | None, list[AlertHistory]]:
    await validate_environment(db, payload.environment_id)
    assignee = await validate_assignee(db, payload.assignee_id)
    alerts = await validate_alerts(db, payload.environment_id, payload.alert_fingerprints)
    return assignee, alerts
