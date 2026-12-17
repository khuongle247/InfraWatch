from datetime import datetime
from typing import Annotated, Optional
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from .alert import AlertHistoryResponse
from .common import SingleResponse, UTCDateTime
from .container import ContainerResponse
from .enums import NodeStatus, ServiceProtocol, ServiceStatus
from .node import NodeSummary


_ServiceName = Annotated[str, Field(min_length=2, max_length=120)]
_ServiceEndpoint = Annotated[str, Field(max_length=500)]


# --- services ---
class ServiceBase(BaseModel):
    name: str = Field(..., max_length=120)
    protocol: ServiceProtocol = Field(default=ServiceProtocol.HTTP)
    endpoint_url: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    is_monitored: bool = Field(default=True)


class ServiceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _ServiceName
    environment_id: UUID
    description: str | None = None
    protocol: ServiceProtocol = ServiceProtocol.HTTP
    endpoint_url: _ServiceEndpoint | None = None
    node_ids: list[UUID] = Field(default_factory=list, description="Danh sách Node vận hành service")
    container_ids: list[UUID] = Field(default_factory=list, description="Danh sách Container chạy service")


class ServiceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # MISSING keeps omitted fields out of PATCH data, including non-nullable fields.
    name: _ServiceName | MISSING = MISSING
    description: str | None | MISSING = MISSING
    protocol: ServiceProtocol | MISSING = MISSING
    endpoint_url: _ServiceEndpoint | None | MISSING = MISSING
    # Preserve explicit null separately from an empty list of mappings.
    node_ids: list[UUID] | None | MISSING = MISSING
    container_ids: list[UUID] | None | MISSING = MISSING


# Keep the original import names pointing to the API request schemas.
ServiceCreate = ServiceCreateRequest
ServiceUpdate = ServiceUpdateRequest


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


class ServiceNodeSummary(NodeSummary):
    # ORM nodes have no telemetry status until the inventory layer supplies it.
    status: NodeStatus = NodeStatus.UNKNOWN


class ServiceDetail(ServiceItem):
    status: ServiceStatus = ServiceStatus.UNKNOWN
    nodes: list[ServiceNodeSummary] = Field(default_factory=list)
    containers: list[ContainerResponse] = Field(default_factory=list)
    alerts: list[AlertHistoryResponse] = Field(default_factory=list)


ServiceDetailResponse = SingleResponse[ServiceDetail]
