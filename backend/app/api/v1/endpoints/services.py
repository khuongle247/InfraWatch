from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.api.responses import single_response
from app.core.exceptions import AppForbiddenError
from app.models.enums import UserRoleEnum
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.service import ServiceCreateRequest, ServiceDetailResponse, ServiceUpdateRequest
from app.services import service_service

router = APIRouter(prefix="/services", tags=["Services"])

_WRITE_ERRORS = {
    401: {"model": ErrorResponse, "description": "Thiếu hoặc sai thông tin xác thực."},
    409: {"model": ErrorResponse, "description": "Tên dịch vụ đã tồn tại trong môi trường."},
    422: {"model": ErrorResponse, "description": "Dữ liệu hoặc tham chiếu không hợp lệ."},
    503: {"model": ErrorResponse, "description": "Không thể kết nối cơ sở dữ liệu."},
}


async def _require_service_writer(user: Annotated[User | None, Depends(get_current_user)]) -> None:
    if user is not None and user.role not in {
        UserRoleEnum.ADMIN,
        UserRoleEnum.CLOUD_OPERATOR,
        UserRoleEnum.ONPREM_OPERATOR,
        UserRoleEnum.SERVICE_OWNER,
    }:
        raise AppForbiddenError()


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ServiceDetailResponse,
    dependencies=[Depends(_require_service_writer)],
    summary="API-014: Khai báo dịch vụ giám sát",
    description=(
        "Tạo dịch vụ trong một môi trường và liên kết với các node, container hiện có. "
        "Dùng UUID khóa chính trong node_ids và container_ids. Có thể bỏ qua cả hai danh sách."
    ),
    responses={
        201: {
            "description": "Đã tạo dịch vụ.",
            "headers": {"Location": {"description": "Đường dẫn tới dịch vụ mới.", "schema": {"type": "string"}}},
        },
        **_WRITE_ERRORS,
        403: {"model": ErrorResponse, "description": "Không có quyền tạo dịch vụ."},
    },
)
async def create_service(
    request: Request,
    response: Response,
    payload: ServiceCreateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    detail = await service_service.create_service(db, payload)
    response.headers["Location"] = f"{request.url.path}/{detail.id}"
    return single_response(request, (detail, []))


@router.patch(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=ServiceDetailResponse,
    dependencies=[Depends(_require_service_writer)],
    summary="API-015: Cập nhật dịch vụ và liên kết tài nguyên",
    description=(
        "Chỉ cập nhật các trường được gửi. Gửi null để xóa description hoặc endpoint_url. "
        "Với node_ids và container_ids, bỏ qua hoặc gửi null để giữ nguyên liên kết, "
        "gửi [] để gỡ tất cả hoặc gửi danh sách UUID để thay thế riêng nhóm liên kết đó."
    ),
    responses={
        **_WRITE_ERRORS,
        403: {"model": ErrorResponse, "description": "Không có quyền cập nhật dịch vụ."},
        404: {"model": ErrorResponse, "description": "Không tìm thấy dịch vụ hoặc dịch vụ đã bị xóa."},
    },
)
async def update_service(
    request: Request,
    id: UUID,
    payload: ServiceUpdateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    detail = await service_service.update_service(db, id, payload)
    return single_response(request, (detail, []))
