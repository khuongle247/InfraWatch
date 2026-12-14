from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from .enums import AlertState, Severity


class AlertHistoryBase(BaseModel):
    fingerprint: str = Field(pattern=r"^[0-9A-Fa-f]{16}$")
    alertname: str = Field(..., max_length=150)
    severity: Severity
    status: Literal[AlertState.FIRING, AlertState.RESOLVED]
    instance: str = Field(..., max_length=255)
    summary: str
    description: Optional[str] = None
    labels: dict[str, Any] = Field(default_factory=dict)
    annotations: dict[str, Any] = Field(default_factory=dict)
    starts_at: datetime
    ends_at: Optional[datetime] = None


class AlertHistoryCreate(AlertHistoryBase):
    environment_id: Optional[UUID] = None
    node_id: Optional[UUID] = None
    service_id: Optional[UUID] = None


class AlertHistoryUpdate(BaseModel):
    status: Literal[AlertState.FIRING, AlertState.RESOLVED] | None = None
    ends_at: Optional[datetime] = None


class AlertHistoryResponse(AlertHistoryBase):
    id: UUID
    environment_id: Optional[UUID] = None
    node_id: Optional[UUID] = None
    service_id: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
