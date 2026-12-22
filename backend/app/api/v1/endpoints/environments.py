import math
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.core.exceptions import AppForbiddenError
from app.models.enums import UserRoleEnum
from app.models.user import User
from app.schemas.environment import (
    EnvironmentDetail,
    EnvironmentSummary,
    EnvironmentType,
    EnvironmentUpdateRequest,
    MetaData,
    MetaPagination,
    PaginatedResponse,
    SingleResponse,
)
from app.schemas.enums import EnvironmentType
from app.services import environment_service;

router = APIRouter();

ALLOWED_SORT_FIELDS = {"name", "-name", "created_at", "-created_at"}

@router.get("",
            response_model=PaginatedResponse[EnvironmentSummary],
            summary="API-001: Environment List")
async def list_environments(
    request: Request,
    page: int = Query(1, ge=1, description="Số trang (>= 1)"),
    page_size: int = Query(20, ge=1, le=100, description="Số phần tử mỗi trang (1..100)"),
    type: EnvironmentType | None = Query(None, description="Lọc theo loại môi trường: CLOUD | ON_PREM"),
    q: str | None = Query(None, description="Tìm kiếm không phân biệt hoa thường trên name, description"),
    sort: str = Query("name", description="Sắp xếp theo: name, created_at (thêm '-' để giảm dần)"),
    db: AsyncSession = Depends(get_db),
    #current_user=Depends(get_current_user)
):
    # 1. Kiểm tra whitelist tham số sort (Mục 2.4 & 3.1) -> Vi phạm trả 422 VALIDATION_ERROR
    sort_fields = [s.strip() for s in sort.split(",") if s.strip()]
    for field in sort_fields:
        if field not in ALLOWED_SORT_FIELDS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "VALIDATION_ERROR",
                    "message": "Tham số đầu vào không hợp lệ.",
                    "details": [
                        {
                            "field": "sort",
                            "issue": f"Trường '{field}' không nằm trong danh sách cho phép (name, created_at).",
                        }
                    ],
                },
            )

    # 2. Gọi tầng Service truy vấn PostgreSQL + tổng hợp node_counts từ Prometheus
    items, total_items, warnings = await environment_service.get_environments(
        db=db,
        page=page,
        page_size=page_size,
        env_type=type,
        search_query=q,
        sort_fields=sort_fields,
    )

    # 3. Tính tổng số trang 
    total_pages = math.ceil(total_items / page_size) if total_items > 0 else 0

    return PaginatedResponse(
        data=items,
        meta=MetaData(
            request_id=request.state.request_id,
            pagination=MetaPagination(
                page=page,
                page_size=page_size,
                total_items=total_items,
                total_pages=total_pages,
            ),
            warnings=warnings if warnings else None,
        ),
    )

@router.get(
    "/{id}",
    response_model=SingleResponse[EnvironmentDetail],
    summary="API-002: Chi tiết môi trường",
)
async def get_environment_detail(
    id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    #current_user=Depends(get_current_user),
):
    env_detail, warnings = await environment_service.get_environment_by_id(db=db, env_id=id)

    if not env_detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "NOT_FOUND",
                "message": f"Không tìm thấy môi trường với id '{id}'.",
            },
        )

    return SingleResponse(
        data=env_detail,
        meta=MetaData(
            request_id=request.state.request_id,
            warnings=warnings if warnings else None,
        ),
    )


@router.patch(
    "/{id}",
    response_model=SingleResponse[EnvironmentDetail],
    summary="API-003: Cập nhật thông tin & metadata môi trường",
)
async def update_environment(
    id: UUID,
    payload: EnvironmentUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
):
    if current_user and current_user.role not in {
        UserRoleEnum.ADMIN, UserRoleEnum.CLOUD_OPERATOR, UserRoleEnum.ONPREM_OPERATOR,
    }:
        raise AppForbiddenError()

    # Loại bỏ các trường không được gửi lên (None) để thực hiện Partial Update
    update_data = payload.model_dump(exclude_unset=True)

    updated_env, warnings = await environment_service.update_environment(
        db=db,
        env_id=id,
        update_data=update_data,
        request_id=UUID(request.state.request_id),
        actor_id=current_user.id if current_user else None,
    )

    return SingleResponse(
        data=updated_env,
        meta=MetaData(
            request_id=request.state.request_id,
            warnings=warnings if warnings else None,
        ),
    )
