import asyncio
from collections.abc import Awaitable
from datetime import UTC, datetime
from time import monotonic, perf_counter

import httpx
from sqlalchemy import text

from app.core.config import settings
from app.db.session import async_engine
from app.schemas.health import DependencyHealth, HealthCheckResponse, HealthStatus


# The v1 router imports this module during backend initialization.
_STARTED_AT = monotonic()


async def _measure(probe: Awaitable[str | None], timeout_seconds: float) -> DependencyHealth:
    """Run one probe with its own deadline. Only public error messages may be returned."""
    start = perf_counter()
    try:
        async with asyncio.timeout(timeout_seconds):
            error = await probe
    except (TimeoutError, httpx.TimeoutException):
        error = "Hết thời gian chờ phản hồi."
    except Exception:
        # Driver and transport exceptions may include credentials or internal URLs.
        error = "Không thể kiểm tra kết nối."

    return DependencyHealth(
        status="UP" if error is None else "DOWN",
        latency_ms=round((perf_counter() - start) * 1000),
        error=error,
    )


async def _ping_database() -> None:
    async with async_engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _get_readiness(base_url: str, timeout_seconds: float) -> str | None:
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        response = await client.get(f"{base_url.rstrip('/')}/-/ready")
    if response.status_code != 200:
        return f"Dịch vụ chưa sẵn sàng (HTTP {response.status_code})."
    return None


async def check_postgresql(*, timeout_seconds: float = 3.0) -> DependencyHealth:
    return await _measure(_ping_database(), timeout_seconds)


async def check_prometheus(*, timeout_seconds: float = 3.0) -> DependencyHealth:
    return await _measure(_get_readiness(settings.PROMETHEUS_URL, timeout_seconds), timeout_seconds)


async def check_alertmanager(*, timeout_seconds: float = 3.0) -> DependencyHealth:
    return await _measure(_get_readiness(settings.ALERTMANAGER_URL, timeout_seconds), timeout_seconds)


async def get_health_status() -> HealthCheckResponse:
    postgresql, prometheus, alertmanager = await asyncio.gather(
        check_postgresql(), check_prometheus(), check_alertmanager(),
    )

    if postgresql.status == "DOWN":
        status = HealthStatus.UNHEALTHY
    elif prometheus.status == "UP" and alertmanager.status == "UP":
        status = HealthStatus.HEALTHY
    else:
        status = HealthStatus.DEGRADED

    return HealthCheckResponse(
        status=status,
        version=settings.VERSION,
        uptime_seconds=int(monotonic() - _STARTED_AT),
        timestamp=datetime.now(UTC),
        dependencies={
            "postgresql": postgresql,
            "prometheus": prometheus,
            "alertmanager": alertmanager,
        },
    )
