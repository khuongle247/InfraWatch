from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import AlertHistory
from app.models.enums import AlertStateEnum, SeverityEnum
from app.models.incident import Incident, IncidentAlert
from app.models.infrastructure import Environment, Node, Service


class AlertmanagerAlert(BaseModel):
    fingerprint: str = Field(pattern=r"^[0-9A-Fa-f]{16}$")
    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    annotations: dict[str, str] = Field(default_factory=dict)
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime | None = Field(default=None, alias="endsAt")

    @model_validator(mode="after")
    def validate_history_fields(self):
        if not 0 < len(self.labels.get("alertname", "")) <= 150:
            raise ValueError("alertname must contain between 1 and 150 characters")
        if not 0 < len(self.labels.get("instance", "")) <= 255:
            raise ValueError("instance must contain between 1 and 255 characters")
        if self.labels.get("severity", "info").upper() not in SeverityEnum.__members__:
            raise ValueError("Invalid alert severity")
        if self.status == "resolved" and (self.ends_at is None or self.ends_at < self.starts_at):
            raise ValueError("A resolved alert requires endsAt on or after startsAt")
        return self


class AlertmanagerWebhookPayload(BaseModel):
    alerts: list[AlertmanagerAlert]


async def resolve_inventory(db, labels):
    node = await db.scalar(select(Node).where(
        Node.node_id == (labels.get("node_id") or labels["instance"]), Node.deleted_at.is_(None)
    ))
    service = environment = None
    try:
        service_id = UUID(labels.get("service_id", ""))
    except ValueError:
        service_id = None
    if service_id:
        service = await db.scalar(select(Service).where(
            Service.id == service_id, Service.deleted_at.is_(None)
        ))
    env_name = labels.get("environment") or labels.get("env")
    if env_name:
        environment = await db.scalar(select(Environment.id).where(Environment.name == env_name))
    environment_ids = {x for x in (
        environment, node.environment_id if node else None, service.environment_id if service else None
    ) if x is not None}
    if len(environment_ids) > 1:
        return None, None, None
    return next(iter(environment_ids), None), node.id if node else None, service.id if service else None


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


async def record_alerts(db: AsyncSession, alerts: list[AlertmanagerAlert]) -> None:
    fingerprints = set()
    for alert in sorted(alerts, key=lambda item: (item.fingerprint, item.starts_at)):
        environment_id, node_id, service_id = await resolve_inventory(db, alert.labels)
        status = AlertStateEnum[alert.status.upper()]
        values = insert(AlertHistory).values(
            fingerprint=alert.fingerprint,
            alertname=alert.labels["alertname"],
            severity=SeverityEnum[alert.labels.get("severity", "info").upper()],
            status=status,
            environment_id=environment_id,
            node_id=node_id,
            service_id=service_id,
            instance=alert.labels["instance"],
            summary=alert.annotations.get("summary") or alert.labels["alertname"],
            description=alert.annotations.get("description"),
            labels=alert.labels,
            annotations=alert.annotations,
            starts_at=alert.starts_at,
            ends_at=alert.ends_at if status == AlertStateEnum.RESOLVED else None,
        )
        await db.execute(values.on_conflict_do_update(
            constraint="uq_alert_history_occurrence",
            set_={"status": values.excluded.status, "ends_at": values.excluded.ends_at},
            where=AlertHistory.status != AlertStateEnum.RESOLVED,
        ))
        if status == AlertStateEnum.RESOLVED:
            fingerprints.add(alert.fingerprint)
    if fingerprints:
        await update_impact_stopped(db, fingerprints)
    await db.commit()
