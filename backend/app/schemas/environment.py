from datetime import datetime
from typing import Any, Generic, Optional, TypeVar
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from .enums import EnvironmentType


class EnvironmentBase(BaseModel):
    name: str = Field(..., max_length=100)
    type: EnvironmentType
    description: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EnvironmentCreate(EnvironmentBase):
    pass


class EnvironmentUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    type: Optional[EnvironmentType] = None
    description: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


class EnvironmentResponse(EnvironmentBase):
    id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


T = TypeVar("T")

class NodeCounts(BaseModel):
    total: int = 0
    up: int = 0
    down: int = 0
    unknown: int = 0

class EnvironmentSummary(BaseModel):
    id: UUID
    name: str
    type: EnvironmentType
    description: str | None = None
    node_counts: NodeCounts
    created_at: datetime
    updated_at: datetime

class EnvironmentDetail(EnvironmentSummary):
    metadata: dict[str, Any] = Field(default_factory=dict)

class EnvironmentUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=500)
    metadata: dict[str, Any] | None = None

class MetaPagination(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int

class MetaData(BaseModel):
    request_id: str
    pagination: MetaPagination | None = None
    warnings: list[dict[str, str]] | None = None

class SingleResponse(BaseModel, Generic[T]):
    data: T
    meta: MetaData

class PaginatedResponse(BaseModel, Generic[T]):
    data: list[T]
    meta: MetaData
