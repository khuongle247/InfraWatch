from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db, get_service_inventory
from app.api.responses import paginated_response, single_response
from app.core.exceptions import AppForbiddenError
from app.models.enums import UserRoleEnum
from app.models.user import User
from app.schemas.common import ErrorResponse, PaginatedResponse, SingleResponse
from app.schemas.enums import ServiceProtocol, ServiceStatus
from app.schemas.service import (
    SERVICE_LIST_SORT_FIELDS,
    ServiceCreateRequest,
    ServiceDetail,
    ServiceDetailResponse,
    ServiceItem,
    ServiceListQuery,
    ServiceUpdateRequest,
)
from app.services import service_service
from app.services.service_service import ServiceInventory
from app.utils.query_parser import (
    parse_enum_list,
    parse_uuid_list,
    validate_sort_param,
)


router = APIRouter(
    prefix="/services",
    tags=["Service - Services"],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)

Inventory = Annotated[ServiceInventory, Depends(get_service_inventory)]


_WRITE_ERRORS = {
    401: {
        "model": ErrorResponse,
        "description": "Thiếu hoặc sai thông tin xác thực.",
    },
    409: {
        "model": ErrorResponse,
        "description": "Tên dịch vụ đã tồn tại trong môi trường.",
    },
    422: {
        "model": ErrorResponse,
        "description": "Dữ liệu hoặc tham chiếu không hợp lệ.",
    },
    503: {
        "model": ErrorResponse,
        "description": "Không thể kết nối cơ sở dữ liệu.",
    },
}


async def _require_service_writer(
    user: Annotated[User | None, Depends(get_current_user)],
) -> None:
    if user is not None and user.role not in {
        UserRoleEnum.ADMIN,
        UserRoleEnum.CLOUD_OPERATOR,
        UserRoleEnum.ONPREM_OPERATOR,
        UserRoleEnum.SERVICE_OWNER,
    }:
        raise AppForbiddenError()


# API-012
@router.get(
    "",
    response_model=PaginatedResponse[ServiceItem],
    summary="API-012 - List services",
)
async def list_services(
    request: Request,
    inventory: Inventory,
    query: Annotated[ServiceListQuery, Query()],
):
    result = await inventory.list_services(
        page=query.page,
        page_size=query.page_size,
        environment_ids=parse_uuid_list(query.environment_id),
        statuses=parse_enum_list(
            query.status, ServiceStatus, "status"
        ),
        protocols=parse_enum_list(
            query.protocol, ServiceProtocol, "protocol"
        ),
        search_query=query.q,
        sort_specs=validate_sort_param(
            query.sort, SERVICE_LIST_SORT_FIELDS
        ),
    )
    return paginated_response(request, result)


# API-013
@router.get(
    "/{id}",
    response_model=SingleResponse[ServiceDetail],
    summary="API-013 - Service details",
    responses={
        404: {"model": ErrorResponse},
    },
)
async def get_service_detail(
    request: Request,
    id: UUID,
    inventory: Inventory,
):
    return single_response(
        request,
        await inventory.get_service_by_id(service_id=id),
    )


# API-014
@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ServiceDetailResponse,
    dependencies=[Depends(_require_service_writer)],
    summary="API-014: Khai báo dịch vụ giám sát",
    description=(
        "Tạo dịch vụ trong một môi trường và liên kết với các node, "
        "container hiện có. Dùng UUID khóa chính trong node_ids và "
        "container_ids. Có thể bỏ qua cả hai danh sách."
    ),
    responses={
        201: {
            "description": "Đã tạo dịch vụ.",
            "headers": {
                "Location": {
                    "description": "Đường dẫn tới dịch vụ mới.",
                    "schema": {"type": "string"},
                }
            },
        },
        **_WRITE_ERRORS,
        403: {
            "model": ErrorResponse,
            "description": "Không có quyền tạo dịch vụ.",
        },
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


# API-015
@router.patch(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=ServiceDetailResponse,
    dependencies=[Depends(_require_service_writer)],
    summary="API-015: Cập nhật dịch vụ và liên kết tài nguyên",
    description=(
        "Chỉ cập nhật các trường được gửi. "
        "Gửi null để xóa description hoặc endpoint_url. "
        "Với node_ids và container_ids, bỏ qua hoặc gửi null "
        "để giữ nguyên liên kết, gửi [] để gỡ tất cả hoặc "
        "gửi danh sách UUID để thay thế riêng nhóm liên kết đó."
    ),
    responses={
        **_WRITE_ERRORS,
        403: {
            "model": ErrorResponse,
            "description": "Không có quyền cập nhật dịch vụ.",
        },
        404: {
            "model": ErrorResponse,
            "description": "Không tìm thấy dịch vụ hoặc dịch vụ đã bị xóa.",
        },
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