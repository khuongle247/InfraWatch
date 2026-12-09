from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from .common import UTCDateTime
from .enums import EnvironmentType, NodeStatus
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress


# --- node_tags ---
class NodeTagBase(BaseModel):
    tag_key: str = Field(..., max_length=80)
    tag_value: str = Field(..., max_length=255)


class NodeTagCreate(NodeTagBase):
    node_id: UUID


class NodeTagUpdate(BaseModel):
    tag_value: str = Field(..., max_length=255)


class NodeTagResponse(NodeTagBase):
    id: UUID
    node_id: UUID

    model_config = ConfigDict(from_attributes=True)


# --- nodes ---
class NodeBase(BaseModel):
    node_id: str = Field(..., max_length=120, description="Khóa định danh khớp nhãn instance trên Prometheus")
    hostname: str = Field(..., max_length=255)
    ip_address: IPvAnyAddress
    provider: Optional[str] = Field(None, max_length=50)
    region: Optional[str] = Field(None, max_length=80)
    dc: Optional[str] = Field(None, max_length=80)
    rack: Optional[str] = Field(None, max_length=80)
    os_info: Optional[str] = Field(None, max_length=150)
    agent_version: Optional[str] = Field(None, max_length=50)
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_monitored: bool = Field(default=True)


class NodeCreate(NodeBase):
    environment_id: UUID


class NodeUpdate(BaseModel):
    hostname: Optional[str] = Field(None, max_length=255)
    ip_address: Optional[IPvAnyAddress] = None
    provider: Optional[str] = Field(None, max_length=50)
    region: Optional[str] = Field(None, max_length=80)
    dc: Optional[str] = Field(None, max_length=80)
    rack: Optional[str] = Field(None, max_length=80)
    os_info: Optional[str] = Field(None, max_length=150)
    agent_version: Optional[str] = Field(None, max_length=50)
    metadata: Optional[dict[str, Any]] = None
    is_monitored: Optional[bool] = None
    last_seen_at: Optional[datetime] = None


class NodeResponse(NodeBase):
    id: UUID
    environment_id: UUID
    last_seen_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None
    tags: list[NodeTagResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

class NodeListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    environment_id: str | None = None
    env_type: str | None = None
    status: str | None = None
    provider: str | None = None
    region: str | None = None
    dc: str | None = None
    rack: str | None = None
    include: str | None = None
    q: str | None = None
    sort: str = "node_id"


class NodeLatestMetrics(BaseModel):
    cpu_usage_percent: float | None
    memory_usage_percent: float | None
    collected_at: UTCDateTime | None


class NodeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    node_id: str
    hostname: str
    status: NodeStatus


class NodeItem(NodeSummary):
    ip_address: str
    environment_id: UUID
    env_type: EnvironmentType
    provider: str | None
    region: str | None
    dc: str | None
    rack: str | None
    os_info: str | None
    last_seen_at: UTCDateTime | None
    latest_metrics: NodeLatestMetrics | None = None


class NodeDetail(NodeItem):
    agent_version: str | None
    is_monitored: bool
    metadata: dict[str, Any]
    tags: list[NodeTagResponse]
    labels: dict[str, str]
    created_at: UTCDateTime
    updated_at: UTCDateTime


class NodeFilterOptions(BaseModel):
    providers: list[str]
    regions: list[str]
    dcs: list[str]
    racks: list[str]
    statuses: list[NodeStatus]


class NodeGroupLeaf(BaseModel):
    total: int
    up: int
    down: int
    unknown: int
    nodes: list[NodeSummary]


class RackGroup(NodeGroupLeaf):
    rack: str | None


class RegionGroup(NodeGroupLeaf):
    region: str | None


class DCGroup(BaseModel):
    dc: str | None
    racks: list[RackGroup]


class ProviderGroup(BaseModel):
    provider: str | None
    regions: list[RegionGroup]


class DCGrouping(BaseModel):
    group_by: Literal["dc_rack"] = "dc_rack"
    groups: list[DCGroup]


class ProviderGrouping(BaseModel):
    group_by: Literal["provider_region"] = "provider_region"
    groups: list[ProviderGroup]


NodeGroupedResponse = Annotated[DCGrouping | ProviderGrouping, Field(discriminator="group_by")]
