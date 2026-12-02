from datetime import datetime
from typing import Any, Optional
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