from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.api.responses import paginated_response, single_response
from app.core.exceptions import AppForbiddenError
from app.models.enums import UserRoleEnum
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.incident import IncidentCreateRequest, IncidentDetailResponse, IncidentListQuery, IncidentListResponse
from app.services import incident_service

router = APIRouter(
    prefix="/incidents",
    tags=["Incidents"],
    dependencies=[Depends(get_current_user)],
    responses={code: {"model": ErrorResponse} for code in (401, 422, 503)},
)

Database = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=IncidentListResponse, summary="API-027 · Danh sách sự cố")
async def list_incidents(request: Request, query: Annotated[IncidentListQuery, Query()], db: Database):
    """Lọc theo thời điểm tạo trong khoảng [from, to). Tách nhiều giá trị trong cùng bộ lọc bằng dấu phẩy."""
    return paginated_response(request, await incident_service.list_incidents(db, query))


@router.post(
    "", status_code=status.HTTP_201_CREATED, response_model=IncidentDetailResponse,
    summary="API-028 · Tạo sự cố",
    responses={403: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def create_incident(
    request: Request, response: Response, payload: IncidentCreateRequest, db: Database,
    user: Annotated[User | None, Depends(get_current_user)],
):
    """Tạo thủ công hoặc liên kết các fingerprint từ lịch sử cảnh báo trong cùng môi trường."""
    if user is not None and user.role == UserRoleEnum.VIEWER:
        raise AppForbiddenError()
    detail = await incident_service.create_incident(db, payload, user.id if user else None)
    response.headers["Location"] = f"{request.url.path}/{detail.id}"
    return single_response(request, (detail, []))


@router.get(
    "/{id}", response_model=IncidentDetailResponse, summary="API-030 · Chi tiết sự cố",
    responses={404: {"model": ErrorResponse}},
)
async def get_incident_detail(request: Request, id: UUID, db: Database):
    """Trả về cảnh báo liên kết và MTTA, MTTR theo giây khi có đủ mốc thời gian."""
    return single_response(request, (await incident_service.get_incident_detail(db, id), []))
