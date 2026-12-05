from datetime import datetime
from typing import Any, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from .enums import NotificationChannelType


# --- audit_logs ---
class AuditLogCreate(BaseModel):
    user_id: Optional[UUID] = None
    action: str = Field(..., max_length=100)
    target_resource: str = Field(..., max_length=120)
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: Optional[UUID] = None


class AuditLogResponse(AuditLogCreate):
    id: int  # BIGSERIAL
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- notification_channels ---
class NotificationChannelBase(BaseModel):
    name: str = Field(..., max_length=100)
    channel_type: NotificationChannelType
    config_json: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = Field(default=True)


class NotificationChannelCreate(NotificationChannelBase):
    pass


class NotificationChannelUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    channel_type: Optional[NotificationChannelType] = None
    config_json: Optional[dict[str, Any]] = None
    is_active: Optional[bool] = None


class NotificationChannelResponse(NotificationChannelBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)