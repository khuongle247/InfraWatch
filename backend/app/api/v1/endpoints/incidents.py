from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.api.responses import paginated_response, single_response
from app.core.exceptions import AppForbiddenError
from app.models.enums import UserRoleEnum
from app.models.user import User
from app.schemas.common import ErrorResponse, SingleResponse
from app.schemas.incident import (
    IncidentCreateRequest, IncidentDetailResponse, IncidentLinkAlertsRequest, IncidentListQuery, IncidentListResponse,
    IncidentSummaryQuery, IncidentSummaryResponse, IncidentTimelineQuery, IncidentTimelineResponse, IncidentUpdateRequest,
)
from app.services import incident_service

router = APIRouter(
    prefix="/incidents",
    tags=["Incidents"],
    dependencies=[Depends(get_current_user)],
    responses={code: {"model": ErrorResponse} for code in (401, 422, 503)},
)

Database = Annotated[AsyncSession, Depends(get_db)]


def _write_actor_id(user: User | None) -> UUID | None:
    if user is not None and user.role == UserRoleEnum.VIEWER:
        raise AppForbiddenError()
    return user.id if user else None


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
    detail = await incident_service.create_incident(db, payload, _write_actor_id(user))
    response.headers["Location"] = f"{request.url.path}/{detail.id}"
    return single_response(request, (detail, []))


@router.get(
    "/summary", response_model=SingleResponse[IncidentSummaryResponse], summary="API-029 · Tổng hợp sự cố",
)
async def get_incident_summary(request: Request, query: Annotated[IncidentSummaryQuery, Query()], db: Database):
    """Đếm theo trạng thái và mức độ hiện tại. Lọc created_at trong khoảng UTC [from, to)."""
    return single_response(request, (await incident_service.get_incident_summary(db, query), []))


@router.get(
    "/{id}", response_model=IncidentDetailResponse, summary="API-030 · Chi tiết sự cố",
    responses={404: {"model": ErrorResponse}},
)
async def get_incident_detail(request: Request, id: UUID, db: Database):
    """Trả về cảnh báo liên kết và MTTA, MTTR theo giây khi có đủ mốc thời gian."""
    return single_response(request, (await incident_service.get_incident_detail(db, id), []))


@router.get(
    "/{id}/timeline", response_model=IncidentTimelineResponse, summary="API-032 · Lịch sử xử lý sự cố",
    responses={404: {"model": ErrorResponse}},
)
async def get_incident_timeline(
    request: Request, id: UUID, query: Annotated[IncidentTimelineQuery, Query()], db: Database,
):
    """Mặc định sắp xếp tăng dần theo created_at rồi id. Dùng -created_at để đảo thứ tự."""
    return paginated_response(request, await incident_service.get_incident_timeline(db, id, query))


@router.patch(
    "/{id}", response_model=IncidentDetailResponse, summary="API-031 · Cập nhật sự cố",
    responses={code: {"model": ErrorResponse} for code in (403, 404, 409)},
)
async def update_incident(
    request: Request, id: UUID, payload: IncidentUpdateRequest, db: Database,
    user: Annotated[User | None, Depends(get_current_user)],
):
    """Cập nhật thông tin, phân công, chuyển trạng thái và ghi chú trong cùng giao dịch."""
    detail = await incident_service.update_incident(db, id, payload, _write_actor_id(user))
    return single_response(request, (detail, []))


@router.post(
    "/{id}/alerts", response_model=IncidentDetailResponse, status_code=status.HTTP_200_OK,
    summary="API-033 · Liên kết thêm Alert vào Incident",
    responses={code: {"model": ErrorResponse} for code in (403, 404, 409)},
)
async def link_alerts_to_incident(
    request: Request, id: UUID, payload: IncidentLinkAlertsRequest, db: Database,
    user: Annotated[User | None, Depends(get_current_user)],
):
    """Liên kết các cảnh báo cùng môi trường với sự cố chưa đóng và trả về toàn bộ cảnh báo đã liên kết."""
    detail = await incident_service.link_alerts_to_incident(db, id, payload, _write_actor_id(user))
    return single_response(request, (detail, []))
