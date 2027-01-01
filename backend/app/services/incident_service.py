from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError, TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.exceptions import (
    AppValidationError, ResourceConflictError, ResourceNotFoundError, ServiceUnavailableError,
)
from app.models.alert import AlertHistory
from app.models.enums import AlertStateEnum, IncidentEventTypeEnum, IncidentStatusEnum, SeverityEnum
from app.models.incident import Incident, IncidentAlert, IncidentEvent
from app.models.user import User
from app.repositories.incident_repository import (
    count_incident_events, list_incident_events, lock_incident, set_transition_actor,
)
from app.schemas.common import PaginationInfo, normalize_utc
from app.schemas.incident import (
    INCIDENT_LIST_SORT_FIELDS, IncidentCreateRequest, IncidentDetail, IncidentItem, IncidentLinkedAlert,
    IncidentLinkAlertsRequest, IncidentListQuery, IncidentSummaryQuery, IncidentSummaryResponse,
    IncidentTimelineItem, IncidentTimelineQuery, IncidentUpdateRequest,
)
from app.services.alert_mapping import normalize_severity
from app.services.incident_validation import (
    get_incident_or_404, validate_assignee, validate_create, validate_new_links, validate_transition,
)
from app.services.node_service import InventoryPage
from app.utils.query_parser import parse_enum_list, parse_uuid_list, validate_sort_param

_DATABASE_ERRORS = (OperationalError, InterfaceError, SQLAlchemyTimeoutError, OSError)


def _incident_scope(query: IncidentSummaryQuery):
    filters = []
    if environments := parse_uuid_list(query.environment_id):
        filters.append(Incident.environment_id.in_(environments))
    if query.from_time is not None:
        filters.append(Incident.created_at >= query.from_time)
    if query.to_time is not None:
        filters.append(Incident.created_at < query.to_time)
    return filters


def _incident_filters(query: IncidentListQuery):
    filters = _incident_scope(query)
    for column, values in (
        (Incident.assignee_id, parse_uuid_list(query.assignee_id, "assignee_id")),
        (Incident.status, parse_enum_list(query.status, IncidentStatusEnum, "status")),
        (Incident.severity, parse_enum_list(query.severity, SeverityEnum, "severity")),
    ):
        if values:
            filters.append(column.in_(values))
    if term := (query.q or "").strip():
        filters.append(or_(
            Incident.title.icontains(term, autoescape=True),
            Incident.description.icontains(term, autoescape=True),
        ))
    return filters


def _incident_order(query: IncidentListQuery):
    order = []
    for field, direction in validate_sort_param(query.sort, INCIDENT_LIST_SORT_FIELDS):
        column = getattr(Incident, field)
        descending = direction == "desc"
        if field == "severity":
            # PostgreSQL's severity_enum starts with CRITICAL, the highest priority.
            descending = not descending
        order.append(column.desc() if descending else column.asc())
    return [*order, Incident.id.asc()]


async def list_incidents(db: AsyncSession, query: IncidentListQuery) -> InventoryPage[IncidentItem]:
    filters = _incident_filters(query)
    offset = (query.page - 1) * query.page_size
    statement = (
        select(Incident)
        .options(joinedload(Incident.assignee).load_only(User.id, User.full_name))
        .where(*filters).order_by(*_incident_order(query))
        .offset(offset).limit(query.page_size)
    )
    try:
        total = await db.scalar(select(func.count()).select_from(Incident).where(*filters))
        rows = (await db.scalars(statement)).all() if offset < total else []
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
    pagination = PaginationInfo(
        page=query.page, page_size=query.page_size, total_items=total,
        total_pages=(total + query.page_size - 1) // query.page_size,
    )
    return InventoryPage([IncidentItem.model_validate(row) for row in rows], pagination, warnings=[])


async def get_incident_summary(db: AsyncSession, query: IncidentSummaryQuery) -> IncidentSummaryResponse:
    # One snapshot for both distributions, with at most 5 x 3 grouped rows.
    statement = (
        select(Incident.status, Incident.severity, func.count())
        .where(*_incident_scope(query))
        .group_by(Incident.status, Incident.severity)
    )
    try:
        rows = await db.execute(statement)
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc

    by_status = {status: 0 for status in IncidentStatusEnum}
    by_severity = {severity: 0 for severity in SeverityEnum}
    for status, severity, count in rows:
        by_status[status] += count
        by_severity[severity] += count
    return IncidentSummaryResponse(
        total=sum(by_status.values()),
        open=sum(by_status[s] for s in (
            IncidentStatusEnum.DETECTED, IncidentStatusEnum.ACKNOWLEDGED, IncidentStatusEnum.INVESTIGATING,
        )),
        by_status=by_status, by_severity=by_severity,
    )


async def get_incident_timeline(
    db: AsyncSession, incident_id: UUID, query: IncidentTimelineQuery,
) -> InventoryPage[IncidentTimelineItem]:
    offset = (query.page - 1) * query.page_size
    try:
        total = await count_incident_events(db, incident_id)
        if total is None:
            raise ResourceNotFoundError(f"Không tìm thấy sự cố {incident_id}.")
        events = []
        if offset < total:
            events = await list_incident_events(
                db, incident_id, offset=offset, limit=query.page_size, descending=query.sort == "-created_at",
            )
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
    pagination = PaginationInfo(
        page=query.page, page_size=query.page_size, total_items=total,
        total_pages=(total + query.page_size - 1) // query.page_size,
    )
    return InventoryPage([IncidentTimelineItem.model_validate(event) for event in events], pagination, warnings=[])


def _linked_alert(alert: AlertHistory, incident_id: UUID) -> IncidentLinkedAlert:
    return IncidentLinkedAlert(
        fingerprint=alert.fingerprint, alertname=alert.alertname, severity=alert.severity,
        state=alert.status, environment_id=alert.environment_id, node_id=alert.node_id,
        service_id=alert.service_id, instance=alert.instance, summary=alert.summary,
        description=alert.description, labels=alert.labels, annotations=alert.annotations,
        starts_at=alert.starts_at, ends_at=alert.ends_at, updated_at=alert.ends_at or alert.created_at,
        incident_id=incident_id,
    )


def _snapshot(incident: Incident, link: IncidentAlert) -> IncidentLinkedAlert:
    labels = link.labels_snapshot
    return IncidentLinkedAlert(
        fingerprint=link.alert_fingerprint, alertname=link.alert_name,
        severity=normalize_severity(labels.get("severity", "")), state=None,
        environment_id=incident.environment_id, instance=labels.get("instance", ""),
        summary=link.alert_name, labels=labels, annotations={}, starts_at=None,
        updated_at=link.linked_at, incident_id=incident.id,
    )


def _seconds(start: datetime, end: datetime | None) -> int | None:
    return int((normalize_utc(end) - normalize_utc(start)).total_seconds()) if end is not None else None


def _detail(incident: Incident, assignee: User | None, alerts: list[IncidentLinkedAlert]) -> IncidentDetail:
    return IncidentDetail(
        id=incident.id, code=incident.code, title=incident.title, description=incident.description,
        status=incident.status, severity=incident.severity, environment_id=incident.environment_id,
        assignee=assignee, resolution_note=incident.resolution_note, started_at=incident.started_at,
        created_by=incident.created_by, created_at=incident.created_at, acknowledged_at=incident.acknowledged_at,
        impact_stopped_at=incident.impact_stopped_at, resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        mtta_seconds=_seconds(incident.created_at, incident.acknowledged_at),
        mttr_seconds=_seconds(incident.started_at, incident.resolved_at),
        linked_alerts=sorted(alerts, key=lambda alert: alert.fingerprint),
    )


async def get_incident_detail(db: AsyncSession, incident_id: UUID) -> IncidentDetail:
    try:
        incident = await get_incident_or_404(db, incident_id)
        # Links store a fingerprint, not an occurrence ID. Exclude later deliveries
        # but keep resolutions applied in place to the original history row.
        links = await db.execute(
            select(IncidentAlert, AlertHistory)
            .outerjoin(AlertHistory, and_(
                AlertHistory.fingerprint == IncidentAlert.alert_fingerprint,
                AlertHistory.environment_id == incident.environment_id,
                AlertHistory.created_at <= IncidentAlert.linked_at,
            ))
            .where(IncidentAlert.incident_id == incident_id)
            .ext(distinct_on(IncidentAlert.id))
            .order_by(IncidentAlert.id, AlertHistory.starts_at.desc(), AlertHistory.id)
        )
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
    alerts = [
        _linked_alert(alert, incident_id) if alert is not None else _snapshot(incident, link)
        for link, alert in links
    ]
    return _detail(incident, incident.assignee, alerts)


@asynccontextmanager
async def _incident_link_transaction(db: AsyncSession) -> AsyncIterator[None]:
    """Authentication may have opened the request transaction already."""
    try:
        yield
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        error = exc.driver_exception
        if getattr(error, "sqlstate", None) == "23505":
            raise ResourceConflictError("Mã sự cố hoặc liên kết cảnh báo đã tồn tại.") from exc
        if getattr(error, "sqlstate", None) == "23503":
            raise AppValidationError("Tài nguyên tham chiếu không còn tồn tại.") from exc
        if getattr(error, "constraint_name", None) == "ck_incident_alert_environment":
            raise AppValidationError(details=[{
                "field": "alert_fingerprints", "issue": "Cảnh báo không còn thuộc môi trường của sự cố.",
            }]) from exc
        raise
    except _DATABASE_ERRORS as exc:
        await db.rollback()
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
    except Exception:
        await db.rollback()
        raise


def _new_link(alert: AlertHistory, actor_id: UUID | None, now: datetime) -> IncidentAlert:
    return IncidentAlert(
        alert_fingerprint=alert.fingerprint, alert_name=alert.alertname, labels_snapshot=dict(alert.labels),
        linked_by=actor_id, linked_at=now,
    )


async def create_incident(
    db: AsyncSession, payload: IncidentCreateRequest, actor_id: UUID | None,
) -> IncidentDetail:
    async with _incident_link_transaction(db):
        assignee, alerts = await validate_create(db, payload)
        now = datetime.now(UTC)
        start = payload.started_at or min((a.starts_at for a in alerts), default=now)
        stopped = None
        if alerts and all(a.status == AlertStateEnum.RESOLVED and a.ends_at for a in alerts):
            stopped = max(a.ends_at for a in alerts)

        incident = Incident(
            code=f"INC-{now.year}-{uuid4().hex[:12].upper()}",
            environment_id=payload.environment_id, title=payload.title, description=payload.description,
            severity=SeverityEnum(payload.severity), status=IncidentStatusEnum.DETECTED,
            assignee_id=payload.assignee_id, created_by=actor_id, started_at=normalize_utc(start),
            created_at=now, updated_at=now, impact_stopped_at=stopped,
            linked_alerts=[_new_link(a, actor_id, now) for a in alerts],
            events=[IncidentEvent(
                event_type=IncidentEventTypeEnum.CREATED, to_status=IncidentStatusEnum.DETECTED,
                actor_id=actor_id, created_at=now,
            )],
        )
        db.add(incident)
        await db.flush()
        return _detail(incident, assignee, [_linked_alert(a, incident.id) for a in alerts])


async def link_alerts_to_incident(
    db: AsyncSession, incident_id: UUID, payload: IncidentLinkAlertsRequest, actor_id: UUID | None,
) -> IncidentDetail:
    async with _incident_link_transaction(db):
        # Serialize link requests and status changes on this incident until commit.
        incident = await lock_incident(db, incident_id)
        if incident is None:
            raise ResourceNotFoundError(f"Không tìm thấy sự cố {incident_id}.")
        alerts = await validate_new_links(db, incident, payload.alert_fingerprints)

        now = datetime.now(UTC)
        incident.updated_at = now
        for alert in alerts:
            link = _new_link(alert, actor_id, now)
            link.incident_id = incident_id
            db.add(link)
            db.add(IncidentEvent(
                incident_id=incident_id, event_type=IncidentEventTypeEnum.ALERT_LINKED,
                actor_id=actor_id, note=f"Linked alert {link.alert_name} ({link.alert_fingerprint})",
                created_at=now,
            ))
        await db.flush()
        return await get_incident_detail(db, incident_id)


def _transition(incident: Incident, target: IncidentStatusEnum, now: datetime) -> None:
    validate_transition(incident.status, target)
    if incident.status == IncidentStatusEnum.DETECTED and incident.acknowledged_at is None:
        incident.acknowledged_at = now
    if target == IncidentStatusEnum.RESOLVED:
        incident.resolved_at = now
    elif target == IncidentStatusEnum.CLOSED:
        incident.closed_at = now
    elif incident.status == IncidentStatusEnum.RESOLVED:
        incident.resolved_at = None
    incident.status = target


async def update_incident(
    db: AsyncSession, incident_id: UUID, payload: IncidentUpdateRequest, actor_id: UUID | None,
) -> IncidentDetail:
    """The locking read starts a transaction or joins the one opened by authentication."""
    try:
        incident = await lock_incident(db, incident_id)
        if incident is None:
            raise ResourceNotFoundError(f"Không tìm thấy sự cố {incident_id}.")

        fields = payload.model_dump(exclude_unset=True)
        target = fields.pop("status", None)
        comment = fields.pop("comment", None)
        if "assignee_id" in fields:
            await validate_assignee(db, payload.assignee_id)
        if "severity" in fields:
            fields["severity"] = SeverityEnum(fields["severity"])
        if target is not None:
            await set_transition_actor(db, actor_id)
            _transition(incident, IncidentStatusEnum(target), datetime.now(UTC))

        changed = []
        for name, value in fields.items():
            if getattr(incident, name) != value:
                setattr(incident, name, value)
                if name != "resolution_note" or target != IncidentStatusEnum.RESOLVED:
                    changed.append(name)
        if comment:
            incident.updated_at = datetime.now(UTC)
        # The trigger records the transition first. Additional events use statement
        # time because the transaction may have started before waiting for the lock.
        await db.flush()
        if changed:
            db.add(IncidentEvent(
                incident_id=incident_id, actor_id=actor_id, event_type=IncidentEventTypeEnum.UPDATED,
                note="Đã cập nhật " + ", ".join(changed), created_at=func.statement_timestamp(),
            ))
        if comment:
            db.add(IncidentEvent(
                incident_id=incident_id, actor_id=actor_id, event_type=IncidentEventTypeEnum.NOTE_ADDED,
                note=comment, created_at=func.statement_timestamp(),
            ))
        await db.flush()
        detail = await get_incident_detail(db, incident_id)
        await db.commit()
        return detail
    except IntegrityError as exc:
        await db.rollback()
        error = exc.driver_exception
        if getattr(error, "constraint_name", None) == "ck_incidents_resolution_note":
            raise AppValidationError(details=[{
                "field": "resolution_note", "issue": "Sự cố đã giải quyết cần ghi chú ít nhất 5 ký tự.",
            }]) from exc
        if getattr(error, "sqlstate", None) == "23503":
            raise AppValidationError("Tài nguyên tham chiếu không còn tồn tại.") from exc
        if getattr(error, "sqlstate", None) == "23505":
            raise ResourceConflictError() from exc
        raise
    except _DATABASE_ERRORS as exc:
        await db.rollback()
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
    except Exception:
        await db.rollback()
        raise
