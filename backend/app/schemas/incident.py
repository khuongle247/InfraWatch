from datetime import datetime
from typing import Annotated, Any, Literal, Optional
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field, NonNegativeInt, ValidationInfo, field_validator, model_validator

from .alert import AlertItem, Fingerprint, HistoryStatus
from .common import ISODateTime, PaginatedResponse, SingleResponse, UTCDateTime
from .enums import IncidentEventType, IncidentStatus, Severity


# --- API-028 ---
class IncidentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=5, max_length=255)
    description: str | None = None
    severity: Severity
    environment_id: UUID
    assignee_id: UUID | None = None
    started_at: ISODateTime | None = Field(
        default=None,
        description="T0. Nếu bỏ trống, lấy thời điểm cảnh báo sớm nhất hoặc thời điểm tạo sự cố thủ công.",
    )
    alert_fingerprints: list[Fingerprint] = Field(default_factory=list)


class IncidentUpdateRequest(BaseModel):
    """API-031. Bỏ qua trường để giữ nguyên giá trị, gửi assignee_id null để bỏ phân công."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Annotated[str, Field(min_length=5, max_length=255)] | MISSING = MISSING
    description: str | None = None
    severity: Severity | MISSING = MISSING
    status: IncidentStatus | MISSING = MISSING
    assignee_id: UUID | None = None
    impact_stopped_at: ISODateTime | None = None
    resolution_note: str | None = Field(
        None, validate_default=True, description="Bắt buộc khi chuyển sang RESOLVED, tối thiểu 5 ký tự.",
    )
    comment: Annotated[str, Field(min_length=1)] | MISSING = MISSING

    @field_validator("resolution_note")
    @classmethod
    def validate_resolution_note(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.data.get("status") == IncidentStatus.RESOLVED and len(value or "") < 5:
            raise ValueError("Khi giải quyết sự cố, resolution_note phải có ít nhất 5 ký tự.")
        return value

    @model_validator(mode="after")
    def require_changes(self) -> "IncidentUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Cần gửi ít nhất một trường để cập nhật sự cố.")
        return self


# --- API-033 ---
class IncidentLinkAlertsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_fingerprints: list[Fingerprint] = Field(
        min_length=1, examples=[["a1b2c3d4e5f67890", "b2c3d4e5f6789012"]],
        description="Mỗi fingerprint gồm 16 ký tự hex và không được trùng trong cùng yêu cầu.",
    )

    @field_validator("alert_fingerprints")
    @classmethod
    def validate_unique_fingerprints(cls, value: list[str]) -> list[str]:
        if len({fp.lower() for fp in value}) != len(value):
            raise ValueError("Danh sách alert_fingerprints không được chứa fingerprint trùng nhau.")
        return value


# --- API-029, shared scope with API-027 ---
class IncidentSummaryQuery(BaseModel):
    """Lọc theo môi trường và thời điểm tạo Incident."""

    model_config = ConfigDict(extra="forbid")

    environment_id: str | None = Field(None, description="UUID môi trường, phân tách nhiều UUID bằng dấu phẩy.")
    from_time: ISODateTime | None = Field(None, alias="from", description="Đầu khoảng, bao gồm mốc này.")
    to_time: ISODateTime | None = Field(None, alias="to", description="Cuối khoảng, loại trừ mốc này.")

    @field_validator("environment_id")
    @classmethod
    def validate_environment(cls, value: str | None) -> str | None:
        from app.core.exceptions import AppValidationError
        from app.utils.query_parser import parse_uuid_list

        try:
            parse_uuid_list(value)
        except AppValidationError as exc:
            raise ValueError(exc.details[0]["issue"]) from exc
        return value

    @field_validator("to_time")
    @classmethod
    def validate_range(cls, value: datetime | None, info: ValidationInfo) -> datetime | None:
        start = info.data.get("from_time")
        if start is not None and value is not None and start >= value:
            raise ValueError("Thời điểm from phải trước to.")
        return value


class IncidentSummaryResponse(BaseModel):
    total: NonNegativeInt
    open: NonNegativeInt = Field(description="Tổng DETECTED, ACKNOWLEDGED và INVESTIGATING.")
    by_status: dict[IncidentStatus, NonNegativeInt]
    by_severity: dict[Severity, NonNegativeInt]


# --- API-027 ---
INCIDENT_LIST_SORT_FIELDS = {"created_at", "updated_at", "severity", "status"}


class IncidentListQuery(IncidentSummaryQuery):
    """Các giá trị trong cùng một bộ lọc được phân tách bằng dấu phẩy."""

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    status: str | None = Field(None, description="DETECTED, ACKNOWLEDGED, INVESTIGATING, RESOLVED, CLOSED.")
    severity: str | None = Field(None, description="CRITICAL, WARNING, INFO.")
    assignee_id: str | None = Field(None, description="UUID người xử lý.")
    q: str | None = Field(None, description="Tìm trong tiêu đề và mô tả, không phân biệt hoa thường.")
    sort: str = Field(
        "-created_at",
        description="created_at, updated_at, severity, status. Dùng dấu phẩy để ghép trường và tiền tố - để giảm dần.",
    )

    @field_validator("assignee_id", "status", "severity", "sort")
    @classmethod
    def validate_filter_or_sort(cls, value: str | None, info: ValidationInfo) -> str | None:
        # Import lazily because the API exceptions also import schemas.
        from app.core.exceptions import AppValidationError
        from app.utils.query_parser import parse_enum_list, parse_uuid_list, validate_sort_param

        if value is None:
            return None
        field = info.field_name
        try:
            if field == "sort":
                validate_sort_param(value, INCIDENT_LIST_SORT_FIELDS)
            elif field == "status":
                parse_enum_list(value, IncidentStatus, field)
            elif field == "severity":
                parse_enum_list(value, Severity, field)
            else:
                parse_uuid_list(value, field)
        except AppValidationError as exc:
            raise ValueError(exc.details[0]["issue"] if exc.details else exc.message) from exc
        return value


class IncidentAssignee(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str


class _IncidentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    title: str
    description: str | None
    status: IncidentStatus
    severity: Severity
    environment_id: UUID
    assignee: IncidentAssignee | None
    started_at: UTCDateTime
    created_at: UTCDateTime


class IncidentItem(_IncidentSummary):
    updated_at: UTCDateTime


# --- API-028, API-030, API-031, API-033 ---
class IncidentLinkedAlert(AlertItem):
    # A linked occurrence remains visible after it leaves the active alert list.
    state: HistoryStatus | None = Field(description="Null khi chỉ còn bản chụp nhãn lúc liên kết.")


class IncidentDetail(_IncidentSummary):
    created_by: UUID | None = None
    resolution_note: str | None
    acknowledged_at: UTCDateTime | None
    impact_stopped_at: UTCDateTime | None
    resolved_at: UTCDateTime | None
    closed_at: UTCDateTime | None
    mtta_seconds: int | None
    mttr_seconds: int | None
    linked_alerts: list[IncidentLinkedAlert]


IncidentListResponse = PaginatedResponse[IncidentItem]
IncidentDetailResponse = SingleResponse[IncidentDetail]


# --- incident_alerts ---
class IncidentAlertCreate(BaseModel):
    alert_fingerprint: str = Field(..., max_length=64)
    alert_name: str = Field(..., max_length=150)
    labels_snapshot: dict[str, Any] = Field(default_factory=dict)


class IncidentAlertResponse(IncidentAlertCreate):
    id: UUID
    incident_id: UUID
    linked_by: Optional[UUID] = None
    linked_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- incident_events ---
class IncidentEventCreate(BaseModel):
    event_type: IncidentEventType
    from_status: Optional[IncidentStatus] = None
    to_status: Optional[IncidentStatus] = None
    note: Optional[str] = None

    @model_validator(mode="after")
    def validate_transition(self) -> "IncidentEventCreate":
        if self.event_type in {IncidentEventType.STATUS_CHANGED, IncidentEventType.REOPENED}:
            if self.from_status is None or self.to_status is None or self.from_status == self.to_status:
                raise ValueError("Sự kiện chuyển trạng thái cần hai trạng thái khác nhau")
        return self


class IncidentEventResponse(IncidentEventCreate):
    id: int  # BIGSERIAL
    incident_id: UUID
    actor_id: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- API-032 ---
class IncidentTimelineQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    sort: Literal["created_at", "-created_at"] = "created_at"


class IncidentTimelineItem(IncidentEventResponse):
    created_at: UTCDateTime


IncidentTimelineResponse = PaginatedResponse[IncidentTimelineItem]


# --- incidents ---
class IncidentBase(BaseModel):
    title: str = Field(..., max_length=255)
    description: Optional[str] = None
    severity: Severity
    started_at: datetime = Field(..., description="Mốc T0: Thời điểm sự cố bắt đầu phát sinh")


class IncidentCreate(IncidentBase):
    environment_id: UUID
    assignee_id: Optional[UUID] = None
    alerts: list[IncidentAlertCreate] = Field(default_factory=list, description="Danh sách alert gắn kèm khi tạo")


IncidentUpdate = IncidentUpdateRequest


class IncidentResponse(IncidentBase):
    id: UUID
    code: str
    environment_id: UUID
    status: IncidentStatus
    assignee_id: Optional[UUID] = None
    created_by: Optional[UUID] = None
    resolution_note: Optional[str] = None
    created_at: datetime
    acknowledged_at: Optional[datetime] = None
    impact_stopped_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    updated_at: datetime
    linked_alerts: list[IncidentAlertResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
