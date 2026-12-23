from collections.abc import Callable
from datetime import datetime

from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError, ServiceUnavailableError
from app.integrations.alertmanager.client import AlertmanagerClient, OpenAlert
from app.schemas.alert import (
    ALERT_LIST_SORT_FIELDS, AlertDetail, AlertGroupItem, AlertGroupQuery, AlertItem, AlertListQuery,
    AlertSummaryQuery, AlertSummaryResponse,
)
from app.schemas.common import PaginationInfo, normalize_utc
from app.schemas.enums import AlertState, Severity
from app.services.alert_mapping import (
    map_alert_detail, map_alert_groups, map_alert_summary, map_alerts, normalize_severity, normalize_state,
)
from app.services.node_service import InventoryPage
from app.utils.query_parser import parse_enum_list, parse_str_list, parse_uuid_list, validate_sort_param

SEVERITY_PRIORITY = {Severity.CRITICAL: 3, Severity.WARNING: 2, Severity.INFO: 1}
_DATABASE_ERRORS = (OperationalError, InterfaceError, SQLAlchemyTimeoutError, OSError)


def _alert_filter(query: AlertGroupQuery) -> Callable[[AlertItem], bool]:
    """Parse the filters once for all alerts in this request."""
    filters = {
        "environment_id": parse_uuid_list(query.environment_id),
        "severity": parse_enum_list(query.severity, Severity, "severity"),
        "state": parse_enum_list(query.state, AlertState, "state"),
    }
    include_inhibited = True
    search = ""
    if isinstance(query, AlertListQuery):
        filters.update(
            node_id=parse_uuid_list(query.node_id, "node_id"),
            service_id=parse_uuid_list(query.service_id, "service_id"),
            alertname=parse_str_list(query.alertname),
        )
        include_inhibited = query.include_inhibited
        search = (query.q or "").strip().casefold()
    allowed = {field: set(values) for field, values in filters.items() if values}

    def matches(item: AlertItem) -> bool:
        if not include_inhibited and item.state == AlertState.INHIBITED:
            return False
        if any(getattr(item, field) not in values for field, values in allowed.items()):
            return False
        return not search or any(search in text.casefold() for text in (item.alertname, item.summary, item.instance))

    return matches


def _sort_alerts(items: list[AlertItem], sort: str) -> None:
    # Stable sorts keep pages deterministic when Alertmanager changes the input order.
    items.sort(key=lambda item: item.fingerprint)
    for field, direction in reversed(validate_sort_param(sort, ALERT_LIST_SORT_FIELDS)):
        descending = direction == "desc"
        if field == "severity":
            items.sort(key=lambda item: SEVERITY_PRIORITY.get(item.severity, 0), reverse=descending)
        elif field == "starts_at":
            dated = [item for item in items if item.starts_at is not None]
            missing = [item for item in items if item.starts_at is None]
            items[:] = sorted(dated, key=lambda item: item.starts_at, reverse=descending) + missing
        else:
            items.sort(key=lambda item: item.alertname, reverse=descending)


async def list_alerts(
    db: AsyncSession, client: AlertmanagerClient, query: AlertListQuery,
) -> InventoryPage[AlertItem]:
    alerts = await client.get_alerts()
    try:
        items = await map_alerts(db, alerts)
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc

    selected = list(filter(_alert_filter(query), items))
    _sort_alerts(selected, query.sort)
    total = len(selected)
    start = (query.page - 1) * query.page_size
    pagination = PaginationInfo(
        page=query.page, page_size=query.page_size, total_items=total,
        total_pages=(total + query.page_size - 1) // query.page_size,
    )
    return InventoryPage(selected[start:start + query.page_size], pagination, warnings=[])


async def list_alert_groups(
    db: AsyncSession, client: AlertmanagerClient, query: AlertGroupQuery,
) -> list[AlertGroupItem]:
    groups = await client.get_alert_groups()
    if not groups:
        return []
    try:
        mapped = await map_alert_groups(db, groups)
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc

    matches = _alert_filter(query)
    result = []
    for group in mapped:
        group.alerts = list(filter(matches, group.alerts))
        if group.alerts:
            result.append(group)
    return result


def _latest_alerts(alerts: list[OpenAlert]) -> list[OpenAlert]:
    # Break exact time/severity ties consistently even if upstream reorders the records.
    state_priority = {AlertState.INHIBITED: 3, AlertState.SUPPRESSED: 2, AlertState.FIRING: 1}

    def priority(alert: OpenAlert):
        return (
            normalize_utc(alert.starts_at or datetime.min),
            normalize_utc(alert.updated_at or datetime.min),
            SEVERITY_PRIORITY.get(normalize_severity(alert.labels.get("severity", "")), 0),
            state_priority.get(normalize_state(alert.status), 0),
            sorted(alert.labels.items()),
        )

    latest: dict[str | int, OpenAlert] = {}
    for index, alert in enumerate(alerts):
        # An integer key keeps each unidentified alert separate from all string fingerprints.
        key = (alert.fingerprint or "").strip().casefold() or index
        previous = latest.get(key)
        if previous is None or priority(alert) > priority(previous):
            latest[key] = alert
    return list(latest.values())


async def get_alert_summary(
    db: AsyncSession, client: AlertmanagerClient, query: AlertSummaryQuery,
) -> AlertSummaryResponse:
    alerts = _latest_alerts(await client.get_alerts())
    try:
        return await map_alert_summary(
            db, alerts, environment_id=query.environment_id, include_inhibited=query.include_inhibited,
        )
    except _DATABASE_ERRORS as exc:
        raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc


async def get_alert_detail(
    db: AsyncSession, client: AlertmanagerClient, fingerprint: str,
) -> AlertDetail:
    fingerprint = fingerprint.lower()
    matches = [
        alert for alert in await client.get_alerts()
        if (alert.fingerprint or "").lower() == fingerprint and normalize_state(alert.status) is not None
    ]
    if matches:
        alert = _latest_alerts(matches)[0]
        try:
            detail = await map_alert_detail(db, alert)
        except _DATABASE_ERRORS as exc:
            raise ServiceUnavailableError(code="DATABASE_UNAVAILABLE") from exc
        if detail is not None:
            return detail
    raise ResourceNotFoundError(f"Không tìm thấy cảnh báo hiện hành có fingerprint {fingerprint}.")
