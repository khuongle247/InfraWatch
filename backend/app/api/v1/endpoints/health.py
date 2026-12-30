from fastapi import APIRouter, Request, Response, status

from app.api.responses import single_response
from app.schemas.common import SingleResponse
from app.schemas.health import HealthCheckResponse, HealthStatus
from app.services.health_service import get_health_status


router = APIRouter(tags=["Health"])


def _example(status: HealthStatus, down: str | None = None) -> dict:
    up = {"status": "UP", "latency_ms": 5}
    timeout = {"status": "DOWN", "latency_ms": 3000, "error": "Hết thời gian chờ phản hồi."}
    return {
        "value": {
            "data": {
                "status": status.value,
                "version": "0.1.0",
                "uptime_seconds": 3600,
                "timestamp": "2026-12-28T05:00:00Z",
                "dependencies": {
                    name: timeout if name == down else up
                    for name in ("postgresql", "prometheus", "alertmanager")
                },
            },
            "meta": {"request_id": "071e564e-263c-408a-abeb-518fb28860cf"},
        }
    }


@router.get(
    "/health",
    summary="API-042 · Kiểm tra Backend và các dịch vụ phụ thuộc",
    response_model=SingleResponse[HealthCheckResponse],
    response_description=(
        "Khi PostgreSQL UP, trạng thái là HEALTHY nếu cả ba dịch vụ đều UP, "
        "hoặc DEGRADED nếu Prometheus hay Alertmanager DOWN."
    ),
    responses={
        200: {
            "content": {"application/json": {"examples": {
                "HEALTHY": _example(HealthStatus.HEALTHY),
                "DEGRADED": _example(HealthStatus.DEGRADED, down="prometheus"),
            }}},
        },
        503: {
            "model": SingleResponse[HealthCheckResponse],
            "description": "UNHEALTHY khi PostgreSQL DOWN. Phản hồi vẫn gồm kết quả của cả ba dịch vụ.",
            "content": {"application/json": {"examples": {
                "UNHEALTHY": _example(HealthStatus.UNHEALTHY, down="postgresql"),
            }}},
        },
    },
)
async def health_check(request: Request, response: Response):
    """Endpoint công khai. Xem `data.dependencies` để biết trạng thái và độ trễ của từng dịch vụ."""
    data = await get_health_status()
    if data.status == HealthStatus.UNHEALTHY:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return single_response(request, (data, []))
