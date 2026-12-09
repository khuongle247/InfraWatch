from datetime import datetime
from typing import Optional
from uuid import UUID

from .common import UTCDateTime
from .enums import ContainerStatus
from pydantic import BaseModel, ConfigDict, Field


class ContainerBase(BaseModel):
    runtime_id: str = Field(..., max_length=128)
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
    id: UUID
    node_id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class ContainerItem(ContainerResponse):
    status: ContainerStatus
    started_at: UTCDateTime | None = None
    created_at: UTCDateTime
    updated_at: UTCDateTime
