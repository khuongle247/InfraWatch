from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import get_current_user, get_node_service, get_prometheus_client
from app.api.responses import single_response
from app.core.exceptions import AppValidationError
from app.integrations.prometheus.client import PrometheusClient
from app.schemas.common import ErrorResponse, SingleResponse
from app.schemas.metrics import (
    InstantMetricsQuery, InstantMetricsResponse, RangeMetricsQuery, RangeMetricsResponse,
)
from app.services.node_metrics import instant_metrics, range_metrics
from app.services.node_service import NodeService


def reject_repeated_params(request: Request) -> None:
    seen = set()
    for key, _ in request.query_params.multi_items():
        if key in seen:
            raise AppValidationError(details=[{"field": key, "issue": "Tham số bị lặp."}])
        seen.add(key)


router = APIRouter(
    prefix="/monitoring/nodes",
    tags=["Monitoring - Nodes"],
    dependencies=[Depends(get_current_user), Depends(reject_repeated_params)],
    responses={code: {"model": ErrorResponse} for code in (404, 422, 503, 504)},
)
Inventory = Annotated[NodeService, Depends(get_node_service)]
Prometheus = Annotated[PrometheusClient, Depends(get_prometheus_client)]


@router.get(
    "/{id}",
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
    "/{id}/range",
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
