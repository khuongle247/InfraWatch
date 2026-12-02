from datetime import datetime
from typing import Any, Optional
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