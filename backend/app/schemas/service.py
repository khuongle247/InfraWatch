from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from .common import UTCDateTime
from .enums import ServiceProtocol, ServiceStatus


# --- services ---
class ServiceBase(BaseModel):
    name: str = Field(..., max_length=120)
    protocol: ServiceProtocol = Field(default=ServiceProtocol.HTTP)
    endpoint_url: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    is_monitored: bool = Field(default=True)


class ServiceCreate(ServiceBase):
    environment_id: UUID
    node_ids: list[UUID] = Field(default_factory=list, description="Danh sách Node vận hành service")
    container_ids: list[UUID] = Field(default_factory=list, description="Danh sách Container chạy service")


class ServiceUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    protocol: Optional[ServiceProtocol] = None
    endpoint_url: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    is_monitored: Optional[bool] = None
    node_ids: Optional[list[UUID]] = None
    container_ids: Optional[list[UUID]] = None


class ServiceResponse(ServiceBase):
    id: UUID
    environment_id: UUID
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# --- (service_nodes & service_containers) ---
class ServiceNodeLink(BaseModel):
    service_id: UUID
    node_id: UUID
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ServiceContainerLink(BaseModel):
    service_id: UUID
    container_id: UUID
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class ServiceItem(ServiceBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    environment_id: UUID
    status: ServiceStatus
    created_at: UTCDateTime
    updated_at: UTCDateTime
