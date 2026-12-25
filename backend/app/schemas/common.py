
import re
from datetime import UTC, datetime
from typing import Annotated, Generic, TypeVar

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator

T = TypeVar("T")


def normalize_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


UTCDateTime = Annotated[datetime, AfterValidator(normalize_utc)]


def _require_timestamp(value: object) -> str | datetime:
    if isinstance(value, datetime):
        return value
    # AwareDatetime alone also accepts Unix timestamps, including numeric strings.
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})",
        value,
    ):
        raise ValueError("Thời gian phải theo ISO 8601 có múi giờ, ví dụ 2026-12-23T08:00:00Z.")
    return value


ISODateTime = Annotated[AwareDatetime, BeforeValidator(_require_timestamp)]


class WarningItem(BaseModel):
    code: str
    message: str


class PaginationInfo(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class ResponseMeta(BaseModel):
    request_id: str
    warnings: list[WarningItem] | None = None


class PaginationMeta(ResponseMeta):
    pagination: PaginationInfo


class SingleResponse(BaseModel, Generic[T]):
    data: T
    meta: ResponseMeta


class PaginatedResponse(BaseModel, Generic[T]):
    data: list[T]
    meta: PaginationMeta


class ErrorDetail(BaseModel):
    field: str | None = None
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
