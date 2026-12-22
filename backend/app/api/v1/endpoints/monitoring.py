from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    get_container_service, get_current_user, get_db, get_node_service, get_prometheus_client, get_request_id,
)
from app.api.responses import single_response
from app.core.exceptions import AppValidationError
from app.integrations.prometheus.client import PrometheusClient
from app.schemas.common import ErrorResponse, ResponseMeta, SingleResponse
from app.schemas.metrics import (
    ContainerInstantMetricsQuery, ContainerRangeMetricsQuery, InstantMetricsQuery,
    InstantMetricsResponse, RangeMetricsQuery, RangeMetricsResponse,
)
from app.schemas.overview import MonitoringOverviewResponse, OverviewQuery
from app.services.container_service import ContainerService
from app.services.monitoring_overview import get_monitoring_overview
from app.services.node_metrics import instant_metrics, range_metrics
from app.services.node_service import NodeService


def reject_repeated_params(request: Request) -> None:
    seen = set()
    for key, _ in request.query_params.multi_items():
        if key in seen:
            raise AppValidationError(details=[{"field": key, "issue": "Tham số bị lặp."}])
        seen.add(key)


router = APIRouter(
    prefix="/monitoring",
    dependencies=[Depends(get_current_user), Depends(reject_repeated_params)],
    responses={422: {"model": ErrorResponse}},
)
METRIC_ERRORS = {code: {"model": ErrorResponse} for code in (404, 503, 504)}
Inventory = Annotated[NodeService, Depends(get_node_service)]
ContainerInventory = Annotated[ContainerService, Depends(get_container_service)]
Prometheus = Annotated[PrometheusClient, Depends(get_prometheus_client)]


@router.get(
    "/overview",
    tags=["Monitoring - Overview"],
    summary="API-017 · Tổng quan hệ thống",
    response_model=SingleResponse[MonitoringOverviewResponse],
)
async def monitoring_overview(
    request: Request, query: Annotated[OverviewQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)], client: Prometheus,
):
    """Bỏ qua environment_id để xem toàn hệ thống. Khi một nguồn lỗi, API vẫn trả 200.

    Kiểm tra data_sources và meta.warnings để nhận biết dữ liệu thiếu.
    """
    data, warnings = await get_monitoring_overview(db, client, query.environment_id)
    return SingleResponse(data=data, meta=ResponseMeta(request_id=get_request_id(request), warnings=warnings))


@router.get(
    "/nodes/{id}",
    responses=METRIC_ERRORS,
    tags=["Monitoring - Nodes"],
    summary="API-016 · Metrics tức thời của node",
    response_model=SingleResponse[InstantMetricsResponse],
    response_model_exclude_defaults=True,
)
async def get_node_metrics(
    request: Request, id: UUID, query: Annotated[InstantMetricsQuery, Query()],
    inventory: Inventory, client: Prometheus,
):
    """Lấy các metric phân cách bằng dấu phẩy. Bỏ qua metrics để lấy cả 8 chỉ số.

    Khi thiếu dữ liệu, metric giữ nguyên đơn vị và có value, timestamp bằng null.
    """
    node = await inventory.require_node(id)
    data = await instant_metrics(node, query, client)
    return single_response(request, (data, []))


@router.get(
    "/nodes/{id}/range",
    responses=METRIC_ERRORS,
    tags=["Monitoring - Nodes"],
    summary="API-018 · Chuỗi thời gian của node",
    response_model=SingleResponse[RangeMetricsResponse],
    response_model_exclude_defaults=True,
)
async def get_node_metrics_range(
    request: Request, id: UUID, query: Annotated[RangeMetricsQuery, Query()],
    inventory: Inventory, client: Prometheus,
):
    """Trả các chuỗi theo cùng mốc UTC, bao gồm from và loại trừ to.

    Nếu bỏ qua step, backend tự chọn bước tối thiểu 15 giây, hướng tới 300 điểm.
    Giới hạn 30 ngày và 1.440 điểm mỗi chuỗi. Điểm thiếu dữ liệu có value bằng null.
    """
    node = await inventory.require_node(id)
    data = await range_metrics(node, query, client)
    return single_response(request, (data, []))


@router.get(
    "/containers/{id}",
    responses=METRIC_ERRORS,
    tags=["Monitoring - Containers"],
    summary="API-019 · Metrics tức thời của container",
    response_model=SingleResponse[InstantMetricsResponse],
    response_model_exclude_defaults=True,
)
async def get_container_metrics(
    request: Request, id: UUID, query: Annotated[ContainerInstantMetricsQuery, Query()],
    inventory: ContainerInventory,
):
    """Bỏ qua metrics để lấy cả container_cpu_usage_percent và container_memory_usage_bytes.

    Khi thiếu dữ liệu, metric giữ nguyên đơn vị và có value, timestamp bằng null.
    """
    data = await inventory.instant_metrics(id, query)
    return single_response(request, (data, []))


@router.get(
    "/containers/{id}/range",
    responses=METRIC_ERRORS,
    tags=["Monitoring - Containers"],
    summary="API-020 · Chuỗi thời gian của container",
    response_model=SingleResponse[RangeMetricsResponse],
    response_model_exclude_defaults=True,
)
async def get_container_metrics_range(
    request: Request, id: UUID, query: Annotated[ContainerRangeMetricsQuery, Query()],
    inventory: ContainerInventory,
):
    """Chọn container_cpu_usage_percent, container_memory_usage_bytes hoặc cả hai.

    Dùng thời gian UTC có hậu tố Z, bao gồm from và loại trừ to. Khi thiếu step,
    backend chọn bước tối thiểu 15 giây, hướng tới 300 điểm. Giới hạn 30 ngày
    và 1.440 điểm mỗi chuỗi. Mẫu thiếu có giá trị null.
    """
    data = await inventory.range_metrics(id, query)
    return single_response(request, (data, []))
