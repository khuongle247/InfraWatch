from datetime import datetime
from typing import Any, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .enums import IncidentEventType, IncidentStatus, Severity


# --- incident_alerts ---
class IncidentAlertCreate(BaseModel):
    alert_fingerprint: str = Field(..., max_length=64)
    alert_name: str = Field(..., max_length=150)
    labels_snapshot: dict[str, Any] = Field(default_factory=dict)


class IncidentAlertResponse(IncidentAlertCreate):
    id: UUID
    incident_id: UUID
    linked_by: Optional[UUID] = None
    linked_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- incident_events ---
class IncidentEventCreate(BaseModel):
    event_type: IncidentEventType
    from_status: Optional[IncidentStatus] = None
    to_status: Optional[IncidentStatus] = None
    note: Optional[str] = None

    @model_validator(mode="after")
    def validate_transition(self) -> "IncidentEventCreate":
        if self.event_type in {IncidentEventType.STATUS_CHANGED, IncidentEventType.REOPENED}:
            if self.from_status is None or self.to_status is None or self.from_status == self.to_status:
                raise ValueError("Sự kiện chuyển trạng thái cần hai trạng thái khác nhau")
        return self


class IncidentEventResponse(IncidentEventCreate):
    id: int  # BIGSERIAL
    incident_id: UUID
    actor_id: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- incidents ---
class IncidentBase(BaseModel):
    title: str = Field(..., max_length=255)
    description: Optional[str] = None
    severity: Severity
    started_at: datetime = Field(..., description="Mốc T0: Thời điểm sự cố bắt đầu phát sinh")


class IncidentCreate(IncidentBase):
    environment_id: UUID
    assignee_id: Optional[UUID] = None
    alerts: list[IncidentAlertCreate] = Field(default_factory=list, description="Danh sách alert gắn kèm khi tạo")


class IncidentUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = None
    severity: Optional[Severity] = None
    status: Optional[IncidentStatus] = None
    assignee_id: Optional[UUID] = None
    resolution_note: Optional[str] = None

    @model_validator(mode="after")
    def validate_resolution_note(self) -> "IncidentUpdate":
        if self.status == IncidentStatus.RESOLVED and len((self.resolution_note or "").strip()) < 5:
            raise ValueError("Bắt buộc phải nhập resolution_note khi chuyển trạng thái sự cố sang RESOLVED")
        return self


class IncidentResponse(IncidentBase):
    id: UUID
    code: str
    environment_id: UUID
    status: IncidentStatus
    assignee_id: Optional[UUID] = None
    created_by: Optional[UUID] = None
    resolution_note: Optional[str] = None
    created_at: datetime
    acknowledged_at: Optional[datetime] = None
    impact_stopped_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    updated_at: datetime
    linked_alerts: list[IncidentAlertResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
