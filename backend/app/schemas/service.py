from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from .alert import AlertHistoryResponse
from .common import UTCDateTime
from .container import ContainerItem
from .enums import ServiceProtocol, ServiceStatus
from .node import NodeSummary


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


SERVICE_LIST_SORT_FIELDS = {"name", "status", "created_at"}


class ServiceListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    environment_id: str | None = Field(None, description="Comma-separated environment UUIDs.")
    status: str | None = Field(None, description="Comma-separated ServiceStatus values.")
    protocol: str | None = Field(None, description="Comma-separated ServiceProtocol values.")
    q: str | None = Field(None, description="Case-insensitive substring of the name or endpoint URL.")
    sort: str = Field(
        "name",
        description="Sort by name, status, or created_at. Separate fields with commas and prefix '-' for descending order.",
    )

    @field_validator("environment_id", "status", "protocol", "sort")
    @classmethod
    def validate_filter_or_sort(cls, value: str | None, info: ValidationInfo) -> str | None:
        # Import lazily because the query parser's API exceptions also import schemas.
        from app.core.exceptions import AppValidationError
        from app.utils.query_parser import parse_enum_list, parse_uuid_list, validate_sort_param

        if value is None:
            return None
        try:
            match info.field_name:
                case "environment_id":
                    parse_uuid_list(value)
                case "status":
                    parse_enum_list(value, ServiceStatus, "status")
                case "protocol":
                    parse_enum_list(value, ServiceProtocol, "protocol")
                case "sort":
                    validate_sort_param(value, SERVICE_LIST_SORT_FIELDS)
        except AppValidationError as exc:
            issue = exc.details[0]["issue"] if exc.details else exc.message
            raise ValueError(issue) from exc
        return value


class ServiceItem(ServiceBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    environment_id: UUID
    status: ServiceStatus
    open_alert_count: int | None = Field(
        None, ge=0, description="Number of open alerts, or null when the alert source is unavailable."
    )
    created_at: UTCDateTime
    updated_at: UTCDateTime


class ServiceDetail(ServiceItem):
    nodes: list[NodeSummary] = Field(default_factory=list)
    containers: list[ContainerItem] = Field(default_factory=list)
    alerts: list[AlertHistoryResponse] = Field(default_factory=list)
