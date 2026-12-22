from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, FiniteFloat, NonNegativeInt

from app.schemas.environment import NodeCounts


class OverviewQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID | None = None


class ContainerCounts(BaseModel):
    total: NonNegativeInt
    running: NonNegativeInt
    exited: NonNegativeInt
    unknown: NonNegativeInt


class ServiceCounts(BaseModel):
    total: NonNegativeInt
    up: NonNegativeInt
    down: NonNegativeInt
    degraded: NonNegativeInt
    unknown: NonNegativeInt


class AlertCounts(BaseModel):
    firing: NonNegativeInt
    critical: NonNegativeInt
    warning: NonNegativeInt
    info: NonNegativeInt
    inhibited: NonNegativeInt


class IncidentCounts(BaseModel):
    open: NonNegativeInt
    detected: NonNegativeInt
    acknowledged: NonNegativeInt
    investigating: NonNegativeInt


class AverageResourceUsage(BaseModel):
    cpu_usage_percent: FiniteFloat | None
    memory_usage_percent: FiniteFloat | None
    disk_usage_percent: FiniteFloat | None


class SourceHealth(BaseModel):
    status: Literal["UP", "DOWN"]
    latency_ms: NonNegativeInt
    error: str | None


class DataSources(BaseModel):
    postgresql: SourceHealth
    prometheus: SourceHealth
    alertmanager: SourceHealth


class MonitoringOverviewResponse(BaseModel):
    nodes: NodeCounts | None
    containers: ContainerCounts | None
    services: ServiceCounts | None
    alerts: AlertCounts | None
    incidents: IncidentCounts | None
    avg_resource_usage: AverageResourceUsage | None
    data_sources: DataSources
