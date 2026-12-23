from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.api.responses import paginated_response, single_response
from app.core.exceptions import ResourceNotFoundError
from app.integrations.alertmanager.client import AlertmanagerClient
from app.schemas.alert import (
    AlertDetailResponse, AlertGroupQuery, AlertGroupsResponse, AlertListQuery, AlertListResponse,
    AlertSummaryQuery, AlertSummaryResponse, Fingerprint,
)
from app.schemas.common import ErrorResponse, SingleResponse
from app.services import alert_service

router = APIRouter(
    prefix="/alerts",
    tags=["Alerts"],
    dependencies=[Depends(get_current_user)],
    responses={code: {"model": ErrorResponse} for code in (401, 422, 502, 503, 504)},
)


@router.get("", response_model=AlertListResponse, summary="API-021 · Danh sách cảnh báo hiện hành")
async def list_alerts(
    request: Request,
    query: Annotated[AlertListQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    client: Annotated[AlertmanagerClient, Depends()],
):
    """Các giá trị trong một bộ lọc cách nhau bằng dấu phẩy.

    Tìm kiếm theo tên cảnh báo, tóm tắt hoặc instance. Sắp xếp theo severity,
    starts_at hoặc alertname, thêm dấu trừ trước tên trường để giảm dần.
    """
    result = await alert_service.list_alerts(db, client, query)
    return paginated_response(request, result)


@router.get("/groups", response_model=AlertGroupsResponse, summary="API-022 · Nhóm cảnh báo hiện hành")
async def list_alert_groups(
    request: Request,
    query: Annotated[AlertGroupQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    client: Annotated[AlertmanagerClient, Depends()],
):
    """Giữ nguyên nhóm của Alertmanager và chỉ trả nhóm còn cảnh báo khớp bộ lọc.

    Các giá trị trong một bộ lọc cách nhau bằng dấu phẩy. Mặc định bao gồm cả cảnh báo bị ức chế.
    """
    groups = await alert_service.list_alert_groups(db, client, query)
    return single_response(request, (groups, []))


@router.get("/summary", response_model=SingleResponse[AlertSummaryResponse], summary="API-023 · Tổng hợp cảnh báo")
async def alert_summary(
    request: Request,
    query: Annotated[AlertSummaryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    client: Annotated[AlertmanagerClient, Depends()],
):
    """Đếm cảnh báo FIRING theo mức độ và môi trường trên toàn bộ danh sách.

    Bật include_inhibited để tính thêm INHIBITED. Không tính SUPPRESSED.
    Với mỗi fingerprint, chỉ tính bản ghi mới nhất trước khi lọc môi trường.
    """
    summary = await alert_service.get_alert_summary(db, client, query)
    return single_response(request, (summary, []))


# Reserve the static path until API-025 replaces this handler.
@router.get("/history", include_in_schema=False)
async def alert_history():
    raise ResourceNotFoundError("API lịch sử cảnh báo chưa được triển khai.")


@router.get(
    "/{fingerprint}",
    response_model=AlertDetailResponse,
    summary="API-024 · Chi tiết cảnh báo hiện hành",
    responses={404: {"model": ErrorResponse}},
)
async def alert_detail(
    request: Request,
    fingerprint: Annotated[Fingerprint, Path(min_length=16, max_length=16)],
    db: Annotated[AsyncSession, Depends(get_db)],
    client: Annotated[AlertmanagerClient, Depends()],
):
    """Tra cứu bằng 16 ký tự hex, không phân biệt hoa thường, kể cả cảnh báo bị ức chế."""
    detail = await alert_service.get_alert_detail(db, client, fingerprint)
    return single_response(request, (detail, []))
