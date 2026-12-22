from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .common import UTCDateTime
from .enums import ContainerStatus
from .node import NodeSummary


class ContainerBase(BaseModel):
    runtime_id: str = Field(..., max_length=128, description="Container ID assigned by Docker or containerd.")
    name: str = Field(..., max_length=255)
    image: Optional[str] = Field(None, max_length=255)
    started_at: Optional[datetime] = None


class ContainerCreate(ContainerBase):
    node_id: UUID


class ContainerUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    image: Optional[str] = Field(None, max_length=255)
    started_at: Optional[datetime] = None


class ContainerResponse(ContainerBase):
    id: UUID = Field(description="Inventory UUID used by the container detail endpoint.")
    node_id: UUID = Field(description="UUID of the host node stored in nodes.id.")
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ContainerListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    node_id: str | None = Field(None, description="Comma-separated host node UUIDs from nodes.id.")
    environment_id: str | None = Field(None, description="Comma-separated environment UUIDs.")
    status: str | None = Field(None, description="Comma-separated ContainerStatus values, such as RUNNING,EXITED.")
    include: str | None = Field(None, description="Use latest_metrics to include CPU and memory data.")
    q: str | None = Field(None, description="Case-insensitive substring of the name, runtime ID, or image.")
    sort: str = Field(
        "name",
        description="Sort by name, status, or started_at. Separate fields with commas and prefix '-' for descending order.",
    )


class ContainerLatestMetrics(BaseModel):
    cpu_usage_percent: float | None = Field(
        description="CPU usage as a percentage of one vCPU core. Usage across multiple cores can exceed 100%.",
    )
    memory_usage_bytes: int | None = Field(description="Memory working set in bytes.")
    collected_at: UTCDateTime | None = Field(description="Latest available CPU or memory sample timestamp in UTC.")


class ContainerItem(ContainerResponse):
    status: ContainerStatus
    started_at: UTCDateTime | None = None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    latest_metrics: ContainerLatestMetrics | None = None


class ContainerDetail(ContainerItem):
    node: NodeSummary = Field(description="Inventory summary of the node hosting this container.")
