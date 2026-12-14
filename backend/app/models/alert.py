import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, String, Text, UniqueConstraint, desc, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin
from .enums import AlertStateEnum, SeverityEnum


class AlertHistory(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "alert_history"
    __table_args__ = (
        CheckConstraint("status IN ('FIRING', 'RESOLVED')", name="ck_alert_history_status"),
        CheckConstraint("fingerprint ~ '^[0-9A-Fa-f]{16}$'", name="ck_alert_history_fingerprint"),
        UniqueConstraint("fingerprint", "starts_at", name="uq_alert_history_occurrence"),
        Index("idx_alert_history_fingerprint_status", "fingerprint", "status"),
        Index("idx_alert_history_env_starts_at", "environment_id", desc("starts_at")),
    )

    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    alertname: Mapped[str] = mapped_column(String(150), nullable=False)
    severity: Mapped[SeverityEnum] = mapped_column(
        Enum(SeverityEnum, name="severity_enum"),
        nullable=False,
    )
    status: Mapped[AlertStateEnum] = mapped_column(
        Enum(AlertStateEnum, name="alert_state_enum"),
        nullable=False,
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("environments.id", ondelete="SET NULL"),
        nullable=True,
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("nodes.id", ondelete="SET NULL"),
        nullable=True,
    )
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="SET NULL"),
        nullable=True,
    )
    instance: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    labels: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    annotations: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
