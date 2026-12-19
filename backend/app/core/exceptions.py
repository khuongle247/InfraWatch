from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas.common import ErrorBody, ErrorDetail, ErrorResponse


# ==============================================================================
# Base & Domain Exceptions (Mục 2.3)
# ==============================================================================
class AppException(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        super().__init__(message)


class AppBadRequestError(AppException):
    def __init__(
        self,
        message: str = "Yêu cầu không hợp lệ.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BAD_REQUEST",
            message=message,
            details=details,
        )


class AppUnauthorizedError(AppException):
    def __init__(
        self,
        message: str = "Thiếu token xác thực hoặc token không hợp lệ / đã hết hạn.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
            message=message,
        )


class AppForbiddenError(AppException):
    def __init__(
        self,
        message: str = "Tài khoản không có quyền thực hiện thao tác này.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
            message=message,
        )


class ResourceNotFoundError(AppException):
    def __init__(
        self,
        message: str = "Không tìm thấy tài nguyên yêu cầu.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
            message=message,
            details=details,
        )


class ResourceConflictError(AppException):
    def __init__(
        self,
        message: str = "Xung đột dữ liệu duy nhất.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="CONFLICT",
            message=message,
            details=details,
        )


class InvalidStateTransitionError(AppException):
    def __init__(
        self,
        message: str = "Chuyển trạng thái không hợp lệ.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="INVALID_STATE_TRANSITION",
            message=message,
            details=details,
        )


class AppValidationError(AppException):
    def __init__(
        self,
        message: str = "Tham số đầu vào không hợp lệ.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message=message,
            details=details,
        )


class RangeTooLargeError(AppException):
    def __init__(
        self,
        message: str = "Khoảng thời gian hoặc số điểm dữ liệu vượt quá giới hạn cho phép.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="RANGE_TOO_LARGE",
            message=message,
            details=details,
        )


class UpstreamError(AppException):
    def __init__(
        self,
        message: str = "Hệ thống giám sát nguồn phản hồi lỗi bất thường.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="UPSTREAM_ERROR",
            message=message,
            details=details,
        )


class ServiceUnavailableError(AppException):
    def __init__(
        self,
        code: str = "PROMETHEUS_UNAVAILABLE",  # Hoặc ALERTMANAGER_UNAVAILABLE / DATABASE_UNAVAILABLE
        message: str = "Không thể thiết lập kết nối tới nguồn dữ liệu.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code,
            message=message,
        )


class UpstreamTimeoutError(AppException):
    def __init__(
        self,
        message: str = "Truy vấn tới nguồn dữ liệu vượt quá thời gian chờ.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code="UPSTREAM_TIMEOUT",
            message=message,
        )


# ==============================================================================
# Global Exception Handlers cho FastAPI (Mục 2.1 & 2.2)
# ==============================================================================
def _extract_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request.headers.get("X-Request-ID") or str(uuid4())


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
        request_id = _extract_request_id(request)
        parsed_details = [ErrorDetail(**d) for d in exc.details] if exc.details else None
        payload = ErrorResponse(
            error=ErrorBody(
                code=exc.code,
                message=exc.message,
                details=parsed_details,
                request_id=request_id,
            )
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=payload.model_dump(exclude_none=True),
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Chuẩn hóa lỗi validation tự động của FastAPI (vd: page_size=500, sai UUID) về chuẩn contract."""
        request_id = _extract_request_id(request)
        details: list[ErrorDetail] = []
        for err in exc.errors():
            if err["type"] == "range_too_large":
                return await app_exception_handler(request, RangeTooLargeError(message=err["msg"]))
            loc = [str(part) for part in err.get("loc", []) if part not in ("query", "body", "path")]
            field_name = ".".join(loc) if loc else None
            details.append(ErrorDetail(field=field_name, issue=err.get("msg", "Giá trị không hợp lệ.")))

        payload = ErrorResponse(
            error=ErrorBody(
                code="VALIDATION_ERROR",
                message="Tham số đầu vào không hợp lệ.",
                details=details,
                request_id=request_id,
            )
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=payload.model_dump(exclude_none=True),
            headers={"X-Request-ID": request_id},
        )
