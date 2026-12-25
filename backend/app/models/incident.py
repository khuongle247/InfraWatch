import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    asc,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from .enums import IncidentEventTypeEnum, IncidentStatusEnum, SeverityEnum

if TYPE_CHECKING:
    from .user import User


class Incident(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(
            "status <> 'RESOLVED' OR (resolution_note IS NOT NULL AND length(btrim(resolution_note)) >= 5)",
            name="ck_incidents_resolution_note",
        ),
        Index("idx_incidents_env_status_created", "environment_id", "status", desc("created_at")),
    )

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("environments.id"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[SeverityEnum] = mapped_column(
        Enum(SeverityEnum, name="severity_enum"),
        nullable=False,
    )
    status: Mapped[IncidentStatusEnum] = mapped_column(
        Enum(IncidentStatusEnum, name="incident_status_enum"),
        nullable=False,
        default=IncidentStatusEnum.DETECTED,
        server_default=text("'DETECTED'"),
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Các mốc thời gian KPI (T0 -> T4 & Tstop)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    impact_stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assignee_id])
    linked_alerts: Mapped[list["IncidentAlert"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    events: Mapped[list["IncidentEvent"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
        order_by=lambda: (IncidentEvent.created_at.asc(), IncidentEvent.id.asc()),
    )


class IncidentAlert(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "incident_alerts"
    __table_args__ = (
        Index("uq_incident_alerts_pair", "incident_id", "alert_fingerprint", unique=True),
    )

    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    alert_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    alert_name: Mapped[str] = mapped_column(String(150), nullable=False)
    labels_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    linked_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    incident: Mapped["Incident"] = relationship(back_populates="linked_alerts")


class IncidentEvent(Base, CreatedAtMixin):
    __tablename__ = "incident_events"
    __table_args__ = (
        CheckConstraint(
            "event_type NOT IN ('STATUS_CHANGED', 'REOPENED') OR "
            "(from_status IS NOT NULL AND to_status IS NOT NULL AND from_status <> to_status)",
            name="ck_incident_events_transition",
        ),
        Index("idx_incident_events_incident_created", "incident_id", asc("created_at")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[IncidentEventTypeEnum] = mapped_column(
        Enum(IncidentEventTypeEnum, name="incident_event_type_enum"),
        nullable=False,
    )
    from_status: Mapped[IncidentStatusEnum | None] = mapped_column(
        Enum(IncidentStatusEnum, name="incident_status_enum"),
        nullable=True,
    )
    to_status: Mapped[IncidentStatusEnum | None] = mapped_column(
        Enum(IncidentStatusEnum, name="incident_status_enum"),
        nullable=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    incident: Mapped["Incident"] = relationship(back_populates="events")
