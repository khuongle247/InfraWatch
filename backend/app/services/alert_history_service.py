from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import Insert, distinct_on, insert
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ServiceUnavailableError
from app.models.alert import AlertHistory
from app.models.enums import AlertStateEnum, SeverityEnum
from app.models.incident import Incident, IncidentAlert
from app.schemas.alert import AlertHistoryItem, AlertHistoryQuery, AlertmanagerWebhookAlert
from app.schemas.common import PaginationInfo
from app.services.alert_inventory import AlertInventory, resolve_inventories
from app.services.node_service import InventoryPage
from app.utils.query_parser import parse_enum_list, parse_str_list, parse_uuid_list, validate_sort_param


def _history_filters(query: AlertHistoryQuery):
    filters = []
    for column, values in (
        (AlertHistory.environment_id, parse_uuid_list(query.environment_id)),
        (AlertHistory.node_id, parse_uuid_list(query.node_id, "node_id")),
        (AlertHistory.severity, parse_enum_list(query.severity, SeverityEnum, "severity")),
        (AlertHistory.status, parse_enum_list(query.status, AlertStateEnum, "status")),
        (AlertHistory.fingerprint, parse_str_list(query.fingerprint)),
    ):
        if values:
            filters.append(column.in_(values))
    if query.from_time is not None:
        filters.append(AlertHistory.starts_at >= query.from_time)
    if query.to_time is not None:
        filters.append(AlertHistory.starts_at < query.to_time)
    if search := (query.q or "").strip():
        filters.append(or_(
            AlertHistory.alertname.icontains(search, autoescape=True),
            AlertHistory.summary.icontains(search, autoescape=True),
        ))
    return filters


def _history_order(query: AlertHistoryQuery):
    order = []
    for field, direction in validate_sort_param(query.sort, query.sort_fields):
        column = getattr(AlertHistory, field)
        descending = direction == "desc"
        if field == "severity":
            # PostgreSQL declares CRITICAL, WARNING, INFO in descending priority.
            descending = not descending
        order.append((column.desc() if descending else column.asc()).nulls_last())
    return [*order, AlertHistory.id.asc()]


async def list_alert_history(db: AsyncSession, query: AlertHistoryQuery) -> InventoryPage[AlertHistoryItem]:
    filters = _history_filters(query)
    offset = (query.page - 1) * query.page_size
    statement = (
        select(AlertHistory).where(*filters).order_by(*_history_order(query))
        .offset(offset).limit(query.page_size)
    )
    try:
        total = await db.scalar(select(func.count()).select_from(AlertHistory).where(*filters))
        rows = (await db.scalars(statement)).all() if offset < total else []
    except (OperationalError, InterfaceError, SQLAlchemyTimeoutError, OSError) as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc

    pagination = PaginationInfo(
        page=query.page, page_size=query.page_size, total_items=total,
        total_pages=(total + query.page_size - 1) // query.page_size,
    )
    return InventoryPage([AlertHistoryItem.model_validate(row) for row in rows], pagination, warnings=[])


def _history_statement(alert: AlertmanagerWebhookAlert, inventory: AlertInventory) -> Insert:
    status = AlertStateEnum[alert.status.upper()]
    statement = insert(AlertHistory).values(
        fingerprint=alert.fingerprint,
        alertname=alert.labels["alertname"],
        severity=alert.severity,
        status=status,
        environment_id=inventory.environment_id,
        node_id=inventory.node_id,
        service_id=inventory.service_id,
        instance=alert.labels["instance"],
        summary=alert.annotations["summary"],
        description=alert.annotations.get("description"),
        labels=alert.labels,
        annotations=alert.annotations,
        starts_at=alert.starts_at,
        ends_at=alert.ends_at if status == AlertStateEnum.RESOLVED else None,
    )
    # PostgreSQL arbitrates concurrent deliveries on (fingerprint, starts_at).
    if status == AlertStateEnum.FIRING:
        return statement.on_conflict_do_nothing(constraint="uq_alert_history_occurrence")

    # A resolution can arrive first. Never overwrite the original alert or reopen it.
    return statement.on_conflict_do_update(
        constraint="uq_alert_history_occurrence",
        set_={"status": statement.excluded.status, "ends_at": statement.excluded.ends_at},
        where=AlertHistory.status == AlertStateEnum.FIRING,
    )


async def update_impact_stopped(db, fingerprints):
    incidents = (await db.scalars(
        select(Incident)
        .where(Incident.impact_stopped_at.is_(None), Incident.linked_alerts.any(
            IncidentAlert.alert_fingerprint.in_(fingerprints)
        ))
        .order_by(Incident.id)
        .with_for_update()
    )).all()
    for incident in incidents:
        linked = select(IncidentAlert.alert_fingerprint).where(IncidentAlert.incident_id == incident.id)
        latest = (
            select(AlertHistory.fingerprint, AlertHistory.status, AlertHistory.ends_at)
            .where(AlertHistory.environment_id == incident.environment_id, AlertHistory.fingerprint.in_(linked))
            .ext(distinct_on(AlertHistory.fingerprint))
            .order_by(AlertHistory.fingerprint, AlertHistory.starts_at.desc())
            .subquery()
        )
        count, resolved, latest_end = (await db.execute(select(
            select(func.count()).select_from(linked.subquery()).scalar_subquery(),
            func.count().filter(latest.c.status == AlertStateEnum.RESOLVED, latest.c.ends_at.is_not(None)),
            func.max(latest.c.ends_at),
        ))).one()
        if count and count == resolved:
            incident.impact_stopped_at = latest_end


async def record_alerts(db: AsyncSession, alerts: list[AlertmanagerWebhookAlert]) -> int:
    """Count all accepted deliveries, including idempotent retries, after the batch commits."""
    resolved = set()
    # Acquire conflicting rows in a consistent order across concurrent batches.
    ordered = sorted(alerts, key=lambda item: (item.fingerprint, item.starts_at))
    inventories = await resolve_inventories(db, [alert.labels for alert in ordered])
    for alert, inventory in zip(ordered, inventories, strict=True):
        await db.execute(_history_statement(alert, inventory))
        if alert.status == "resolved":
            resolved.add(alert.fingerprint)
    if resolved:
        await update_impact_stopped(db, resolved)
    await db.commit()
    return len(ordered)
