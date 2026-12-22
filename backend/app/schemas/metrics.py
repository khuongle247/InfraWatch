import re
from datetime import datetime, timedelta
from math import ceil
from typing import Annotated, ClassVar, Literal, Self
from uuid import UUID

from pydantic import BeforeValidator, BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.schemas.common import UTCDateTime

NODE_METRIC_UNITS = {
    "cpu_usage_percent": "percent",
    "memory_usage_percent": "percent",
    "disk_usage_percent": "percent",
    "network_receive_bytes_per_sec": "bytes_per_second",
    "network_transmit_bytes_per_sec": "bytes_per_second",
    "disk_read_bytes_per_sec": "bytes_per_second",
    "disk_write_bytes_per_sec": "bytes_per_second",
    "temperature_celsius": "celsius",
}
CONTAINER_METRIC_UNITS = {
    "container_cpu_usage_percent": "percent",
    "container_memory_usage_bytes": "bytes",
}
MIN_STEP_SECONDS = 15
# Prometheus durations are signed 64-bit nanoseconds.
MAX_STEP_SECONDS = (2**63 - 1) // 1_000_000_000
MAX_RANGE = timedelta(days=30)
MAX_POINTS = 1440
TARGET_POINTS = 300


class InstantMetricValue(BaseModel):
    value: FiniteFloat | None
    unit: str
    timestamp: UTCDateTime | None


class InstantMetricsResponse(BaseModel):
    target_id: UUID
    target_type: Literal["node", "container"]
    metrics: dict[str, InstantMetricValue]


class TimeSeriesPoint(BaseModel):
    timestamp: UTCDateTime
    value: FiniteFloat | None


class MetricSeries(BaseModel):
    metric: str
    unit: str
    points: list[TimeSeriesPoint] = Field(max_length=MAX_POINTS)


class RangeMetricsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    target_id: UUID
    target_type: Literal["node", "container"]
    from_time: UTCDateTime = Field(alias="from")
    to_time: UTCDateTime = Field(alias="to")
    step_seconds: int = Field(ge=MIN_STEP_SECONDS)
    series: list[MetricSeries]


class _MetricsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    units: ClassVar[dict[str, str]]
    metrics: str

    @field_validator("metrics")
    @classmethod
    def validate_metrics(cls, value: str) -> str:
        keys = dict.fromkeys(part.strip() for part in value.split(","))
        if any(key not in cls.units for key in keys):
            raise ValueError("Danh sách chứa metric trống hoặc không thuộc phạm vi tài nguyên.")
        return ",".join(keys)

    @property
    def metric_keys(self) -> list[str]:
        return self.metrics.split(",")


class InstantMetricsQuery(_MetricsQuery):
    units = NODE_METRIC_UNITS
    metrics: str = ",".join(NODE_METRIC_UNITS)


class ContainerInstantMetricsQuery(_MetricsQuery):
    units = CONTAINER_METRIC_UNITS
    metrics: str = ",".join(CONTAINER_METRIC_UNITS)


def _parse_step(value: int | str | None) -> int | None:
    if value is None or type(value) is int:
        return value
    match = re.fullmatch(r"([0-9]+)([smh]?)", value) if isinstance(value, str) else None
    if not match:
        raise ValueError("Step phải là số giây nguyên hoặc thời lượng như 15s, 1m, 5m, 1h.")
    return int(match[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[match[2]]


StepSeconds = Annotated[int, Field(ge=MIN_STEP_SECONDS, le=MAX_STEP_SECONDS)]


class RangeMetricsQuery(_MetricsQuery):
    units = NODE_METRIC_UNITS
    from_time: datetime = Field(alias="from")
    to_time: datetime = Field(alias="to")
    step: Annotated[
        StepSeconds | None,
        BeforeValidator(_parse_step, json_schema_input_type=StepSeconds | str | None),
    ] = Field(default=None, description="Số giây hoặc thời lượng (15s, 1m, 5m, 1h). Tối thiểu 15 giây.")

    @field_validator("from_time", "to_time", mode="before")
    @classmethod
    def require_utc(cls, value: str) -> str:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value
        ):
            raise ValueError("Thời gian phải theo ISO 8601 UTC với hậu tố Z.")
        return value

    @property
    def step_seconds(self) -> int:
        if self.step is not None:
            return self.step
        return max(MIN_STEP_SECONDS, ceil((self.to_time - self.from_time).total_seconds() / TARGET_POINTS))

    @property
    def points(self) -> int:
        return ceil((self.to_time - self.from_time).total_seconds() / self.step_seconds)

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.from_time >= self.to_time:
            raise ValueError("Thời điểm from phải trước to.")
        if self.to_time - self.from_time > MAX_RANGE:
            raise PydanticCustomError("range_too_large", "Khoảng thời gian tối đa là 30 ngày.")
        if self.points > MAX_POINTS:
            raise PydanticCustomError("range_too_large", "Mỗi chuỗi được phép có tối đa 1.440 điểm.")
        return self


class ContainerRangeMetricsQuery(RangeMetricsQuery):
    units = CONTAINER_METRIC_UNITS
