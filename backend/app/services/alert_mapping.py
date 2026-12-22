from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UpstreamError
from app.integrations.alertmanager.client import AlertGroup, AlertStatus, OpenAlert
from app.models.enums import IncidentStatusEnum
from app.models.incident import Incident, IncidentAlert
from app.schemas.alert import (
    ActiveAlertState, AlertDetail, AlertGroupItem, AlertItem, AlertSummaryResponse, EnvironmentAlertCounts,
)
from app.schemas.enums import AlertState, Severity
from app.services.alert_inventory import resolve_inventories


def normalize_state(status: AlertStatus) -> ActiveAlertState | None:
    state = status.state.casefold()
    if status.inhibited_by or state == "inhibited":
        return AlertState.INHIBITED
    if status.silenced_by or state in ("suppressed", "silenced"):
        return AlertState.SUPPRESSED
    if state in ("active", "firing"):
        return AlertState.FIRING
    # Alertmanager may still be evaluating the alert (unprocessed).
    return None


def normalize_severity(value: str) -> Severity | None:
    try:
        return Severity(value.upper())
    except ValueError:
        # Preserve the original label without assigning an incorrect severity.
        return None


def _alert_item(alert: OpenAlert, state: ActiveAlertState) -> AlertItem:
    labels, annotations = alert.labels, alert.annotations
    name = labels.get("alertname", "")
    try:
        return AlertItem(
            fingerprint=alert.fingerprint, alertname=name,
            severity=normalize_severity(labels.get("severity", "")), state=state,
            inhibited_by=alert.status.inhibited_by,
            instance=labels.get("instance") or labels.get("node_id", ""),
            summary=annotations.get("summary") or name, description=annotations.get("description"),
            labels=labels, annotations=annotations, starts_at=alert.starts_at,
            ends_at=alert.ends_at, updated_at=alert.updated_at,
        )
    except ValueError as exc:
        raise UpstreamError("Dữ liệu cảnh báo từ Alertmanager không hợp lệ.") from exc


async def _attach_links(db: AsyncSession, items: list[AlertItem]) -> None:
    inventories = await resolve_inventories(db, [item.labels for item in items])
    for item, inventory in zip(items, inventories, strict=True):
        item.environment_id = inventory.environment_id
        item.node_id = inventory.node_id
        item.service_id = inventory.service_id

    fingerprints = {item.fingerprint for item in items if item.environment_id is not None}
    if not fingerprints:
        return
    # A fingerprint can recur. Prefer the latest link to an open incident in the same environment.
    links = await db.execute(
        select(Incident.environment_id, IncidentAlert.alert_fingerprint, Incident.id)
        .join(IncidentAlert, IncidentAlert.incident_id == Incident.id)
        .where(
            IncidentAlert.alert_fingerprint.in_(fingerprints),
            Incident.status.not_in([IncidentStatusEnum.RESOLVED, IncidentStatusEnum.CLOSED]),
        )
        .order_by(IncidentAlert.linked_at.desc(), Incident.id)
    )
    incidents = {}
    for env_id, fingerprint, incident_id in links:
        incidents.setdefault((env_id, fingerprint), incident_id)
    for item in items:
        item.incident_id = incidents.get((item.environment_id, item.fingerprint))


def _current_items(alerts: Sequence[OpenAlert]) -> list[AlertItem]:
    return [
        _alert_item(alert, state) for alert in alerts
        if (state := normalize_state(alert.status)) is not None
    ]


async def map_alerts(db: AsyncSession, alerts: Sequence[OpenAlert]) -> list[AlertItem]:
    items = _current_items(alerts)
    await _attach_links(db, items)
    return items


async def map_alert_groups(db: AsyncSession, groups: Sequence[AlertGroup]) -> list[AlertGroupItem]:
    result = [
        AlertGroupItem(labels=group.labels, receiver=group.receiver.name, alerts=_current_items(group.alerts))
        for group in groups
    ]
    await _attach_links(db, [item for group in result for item in group.alerts])
    return result


async def map_alert_detail(db: AsyncSession, alert: OpenAlert) -> AlertDetail | None:
    items = await map_alerts(db, [alert])
    if not items:
        return None
    return AlertDetail(
        **items[0].model_dump(), silenced_by=alert.status.silenced_by,
        receivers=[receiver.name for receiver in alert.receivers],
        generator_url=alert.generator_url,
    )


class _SummaryItem(NamedTuple):
    environment_id: UUID | None
    severity: Severity | None
    state: ActiveAlertState


async def map_alert_summary(
    db: AsyncSession, alerts: Sequence[OpenAlert], *, environment_id: UUID | None, include_inhibited: bool,
) -> AlertSummaryResponse:
    # The summary needs no incident lookup or mandatory AlertItem fingerprint.
    if not alerts:
        return summarize_alerts([])
    inventories = await resolve_inventories(db, [alert.labels for alert in alerts])
    items = []
    for alert, inventory in zip(alerts, inventories, strict=True):
        if environment_id is not None and inventory.environment_id != environment_id:
            continue
        state = normalize_state(alert.status)
        if state is not None:
            severity = normalize_severity(alert.labels.get("severity", ""))
            items.append(_SummaryItem(inventory.environment_id, severity, state))
    return summarize_alerts(items, include_inhibited=include_inhibited)


def summarize_alerts(
    items: Sequence[AlertItem | _SummaryItem], *, include_inhibited: bool = False,
) -> AlertSummaryResponse:
    totals = Counter()
    by_environment: dict[UUID | None, Counter[Severity]] = defaultdict(Counter)
    included = {AlertState.FIRING}
    if include_inhibited:
        included.add(AlertState.INHIBITED)
    for item in items:
        if item.state not in included:
            continue
        # Keep both breakdowns additive when the source omits severity or uses a custom label.
        severity = item.severity or Severity.INFO
        totals[severity] += 1
        by_environment[item.environment_id][severity] += 1
    return AlertSummaryResponse(
        total=totals.total(), by_severity={severity: totals[severity] for severity in Severity},
        by_environment=[
            EnvironmentAlertCounts(
                environment_id=env_id, total=counts.total(),
                by_severity={severity: counts[severity] for severity in Severity},
            )
            for env_id, counts in by_environment.items()
        ],
    )
