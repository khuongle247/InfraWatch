import re
from datetime import datetime
from typing import Annotated, Any, ClassVar, Literal, Optional, get_args
from uuid import UUID

from pydantic import (
    AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field,
    NonNegativeInt, ValidationError, ValidationInfo, ValidatorFunctionWrapHandler, computed_field, field_validator,
)
from typing_extensions import TypedDict

from app.models.enums import SeverityEnum

from .common import PaginatedResponse, SingleResponse, UTCDateTime
from .enums import AlertState, Severity


FINGERPRINT_PATTERN = r"^[0-9A-Fa-f]{16}$"
Fingerprint = Annotated[str, Field(pattern=FINGERPRINT_PATTERN)]
ActiveAlertState = Literal[AlertState.FIRING, AlertState.INHIBITED, AlertState.SUPPRESSED]
HistoryStatus = Literal[AlertState.FIRING, AlertState.RESOLVED]
ALERT_LIST_SORT_FIELDS = {"severity", "starts_at", "alertname"}


class AlertItem(BaseModel):
    fingerprint: Fingerprint
    alertname: str = Field(min_length=1)
    severity: Severity | None
    state: ActiveAlertState
    inhibited_by: list[str] = Field(default_factory=list)
    environment_id: UUID | None = None
    node_id: UUID | None = None
    service_id: UUID | None = None
    instance: str
    summary: str
    description: str | None = None
    labels: dict[str, str]
    annotations: dict[str, str]
    starts_at: UTCDateTime | None
    ends_at: UTCDateTime | None = None
    updated_at: UTCDateTime
    incident_id: UUID | None = None


class _AlertQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sort_fields: ClassVar[set[str]] = ALERT_LIST_SORT_FIELDS
    environment_id: str | None = None
    severity: str | None = None

    @field_validator(
        "environment_id", "node_id", "service_id", "severity", "state", "status", "sort", check_fields=False,
    )
    @classmethod
    def validate_filter_or_sort(cls, value: str | None, info: ValidationInfo) -> str | None:
        # Import here because the common API exceptions also import schemas.
        from app.core.exceptions import AppValidationError
        from app.utils.query_parser import parse_enum_list, parse_str_list, parse_uuid_list, validate_sort_param

        if value is None:
            return None
        field = info.field_name
        try:
            if field == "sort":
                validate_sort_param(value, cls.sort_fields)
            elif field == "severity":
                parse_enum_list(value, Severity, field)
            elif field in ("state", "status"):
                allowed = get_args(ActiveAlertState if field == "state" else HistoryStatus)
                if any(state not in allowed for state in parse_str_list(value) or []):
                    raise ValueError(f"Giá trị cho phép: {', '.join(allowed)}.")
            else:
                parse_uuid_list(value, field)
        except AppValidationError as exc:
            raise ValueError(exc.details[0]["issue"] if exc.details else exc.message) from exc
        return value


class AlertGroupQuery(_AlertQuery):
    state: str | None = None


class AlertListQuery(AlertGroupQuery):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    node_id: str | None = None
    service_id: str | None = None
    alertname: str | None = None
    include_inhibited: bool = True
    q: str | None = None
    sort: str = "-severity,-starts_at"


class AlertGroupItem(BaseModel):
    labels: dict[str, str]
    receiver: str
    alerts: list[AlertItem]

    @computed_field
    @property
    def alert_count(self) -> int:
        return len(self.alerts)

    @computed_field
    @property
    def fingerprints(self) -> list[Fingerprint]:
        return [alert.fingerprint for alert in self.alerts]


class AlertSummaryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID | None = None
    include_inhibited: bool = False


class EnvironmentAlertCounts(BaseModel):
    environment_id: UUID | None
    total: NonNegativeInt
    by_severity: dict[Severity, NonNegativeInt]


class AlertSummaryResponse(BaseModel):
    total: NonNegativeInt
    by_severity: dict[Severity, NonNegativeInt]
    by_environment: list[EnvironmentAlertCounts]


class AlertDetail(AlertItem):
    silenced_by: list[str] = Field(default_factory=list)
    receivers: list[str] = Field(default_factory=list)
    generator_url: str | None = None


AlertListResponse = PaginatedResponse[AlertItem]
AlertGroupsResponse = SingleResponse[list[AlertGroupItem]]
AlertDetailResponse = SingleResponse[AlertDetail]


def _require_timestamp(value: object) -> str:
    # AwareDatetime alone also accepts Unix timestamps, including numeric strings.
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})",
        value,
    ):
        raise ValueError("Thời gian phải theo ISO 8601 có múi giờ, ví dụ 2026-12-23T08:00:00Z.")
    return value


def _require_text(value: str) -> str:
    if not value.strip():
        raise ValueError("Không được để trống hoặc chỉ chứa khoảng trắng.")
    return value


AlertTimestamp = Annotated[AwareDatetime, BeforeValidator(_require_timestamp)]
RequiredText = Annotated[str, AfterValidator(_require_text)]
WebhookStatus = Literal["firing", "resolved"]


class WebhookLabels(TypedDict, extra_items=str):
    alertname: Annotated[RequiredText, Field(max_length=150)]
    instance: Annotated[RequiredText, Field(max_length=255)]
    severity: Literal["critical", "warning", "info"]


class WebhookAnnotations(TypedDict, extra_items=str):
    summary: RequiredText


class AlertmanagerWebhookAlert(BaseModel):
    fingerprint: Fingerprint
    status: WebhookStatus
    labels: WebhookLabels
    annotations: WebhookAnnotations
    starts_at: AlertTimestamp = Field(alias="startsAt")
    ends_at: AlertTimestamp | None = Field(default=None, alias="endsAt", validate_default=True)
    generator_url: str | None = Field(default=None, alias="generatorURL")

    @field_validator("fingerprint", mode="wrap")
    @classmethod
    def validate_fingerprint(cls, value: object, handler: ValidatorFunctionWrapHandler) -> str:
        try:
            return handler(value)
        except ValidationError as exc:
            raise ValueError("Fingerprint phải gồm đúng 16 ký tự hex (0-9, a-f, A-F).") from exc

    @field_validator("ends_at")
    @classmethod
    def validate_resolution(cls, value: datetime | None, info: ValidationInfo) -> datetime | None:
        if info.data.get("status") == "resolved":
            start = info.data.get("starts_at")
            if value is None or (start is not None and value < start):
                raise ValueError("Cảnh báo resolved cần endsAt lớn hơn hoặc bằng startsAt.")
        return value

    @property
    def severity(self) -> SeverityEnum:
        return SeverityEnum(self.labels["severity"].upper())


class AlertmanagerWebhookPayload(BaseModel):
    alerts: list[AlertmanagerWebhookAlert] = Field(min_length=1)
    status: WebhookStatus | None = None
    receiver: str | None = None
    version: str | None = None
    group_key: str | None = Field(default=None, alias="groupKey")
    group_labels: dict[str, str] = Field(default_factory=dict, alias="groupLabels")
    common_labels: dict[str, str] = Field(default_factory=dict, alias="commonLabels")
    common_annotations: dict[str, str] = Field(default_factory=dict, alias="commonAnnotations")
    external_url: str | None = Field(default=None, alias="externalURL")
    truncated_alerts: NonNegativeInt = Field(default=0, alias="truncatedAlerts")


class WebhookResponse(BaseModel):
    status: Literal["accepted"] = "accepted"
    processed: NonNegativeInt


class AlertHistoryQuery(_AlertQuery):
    sort_fields = {"starts_at", "ends_at", "severity"}
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    status: str | None = None
    fingerprint: str | None = None
    node_id: str | None = None
    from_time: AlertTimestamp | None = Field(default=None, alias="from")
    to_time: AlertTimestamp | None = Field(default=None, alias="to")
    q: str | None = None
    sort: str = "-starts_at"

    @field_validator("fingerprint")
    @classmethod
    def validate_fingerprints(cls, value: str | None) -> str | None:
        if value is not None and any(not re.fullmatch(FINGERPRINT_PATTERN, fp.strip()) for fp in value.split(",")):
            raise ValueError("Mỗi fingerprint phải gồm đúng 16 ký tự hex.")
        return value

    @field_validator("to_time")
    @classmethod
    def validate_range(cls, value: datetime | None, info: ValidationInfo) -> datetime | None:
        start = info.data.get("from_time")
        if start is not None and value is not None and start >= value:
            raise ValueError("Thời điểm from phải trước to.")
        return value


class AlertHistoryBase(BaseModel):
    fingerprint: Fingerprint
    alertname: str = Field(..., max_length=150)
    severity: Severity
    status: HistoryStatus
    instance: str = Field(..., max_length=255)
    summary: str
    description: Optional[str] = None
    labels: dict[str, Any] = Field(default_factory=dict)
    annotations: dict[str, Any] = Field(default_factory=dict)
    starts_at: datetime
    ends_at: Optional[datetime] = None


class AlertHistoryCreate(AlertHistoryBase):
    environment_id: Optional[UUID] = None
    node_id: Optional[UUID] = None
    service_id: Optional[UUID] = None


class AlertHistoryUpdate(BaseModel):
    status: HistoryStatus | None = None
    ends_at: Optional[datetime] = None


class AlertHistoryResponse(AlertHistoryBase):
    id: UUID
    environment_id: Optional[UUID] = None
    node_id: Optional[UUID] = None
    service_id: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AlertHistoryItem(AlertHistoryResponse):
    starts_at: UTCDateTime
    ends_at: UTCDateTime | None = None
    created_at: UTCDateTime


AlertHistoryListResponse = PaginatedResponse[AlertHistoryItem]
