import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, Mock

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.main import app
from app.schemas.common import SingleResponse
from app.schemas.health import DependencyHealth, HealthCheckResponse, HealthStatus
from app.services import health_service as health


PRIVATE_DETAIL = "postgresql://user:private-password@internal-db/infra"


@pytest.fixture
def pool(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(health, "async_engine", engine)
    return engine.connect.return_value


@pytest.fixture(autouse=True)
def monitoring_urls(monkeypatch):
    monkeypatch.setattr(settings, "PROMETHEUS_URL", "http://monitoring.test/prometheus/")
    monkeypatch.setattr(settings, "ALERTMANAGER_URL", "http://monitoring.test/alertmanager")


@pytest.fixture(params=["prometheus", "alertmanager"])
def http_probe(request, respx_mock):
    check = health.check_prometheus if request.param == "prometheus" else health.check_alertmanager
    return check, respx_mock.get(f"http://monitoring.test/{request.param}/-/ready")


def assert_down(result):
    assert isinstance(result, DependencyHealth)
    assert result.status == "DOWN"
    assert result.latency_ms >= 0
    assert result.error
    assert "private-password" not in result.model_dump_json()
    assert "Traceback" not in result.model_dump_json()


@pytest.mark.parametrize("latency_ms", [0, 12, 1250], ids=lambda ms: f"UT-08-{ms}ms")
async def test_postgresql_executes_select_and_measures_latency(pool, monkeypatch, latency_ms):
    monkeypatch.setattr(health, "perf_counter", Mock(side_effect=[10.0, 10.0 + latency_ms / 1000]))
    result = await health.check_postgresql()
    execute = pool.__aenter__.return_value.execute
    execute.assert_awaited_once()
    assert str(execute.await_args.args[0]) == "SELECT 1"
    pool.__aexit__.assert_awaited_once()
    assert result == DependencyHealth(status="UP", latency_ms=latency_ms)


@pytest.mark.parametrize("failure", [
    OperationalError("SELECT 1", None, OSError(PRIVATE_DETAIL)),
    ConnectionRefusedError(PRIVATE_DETAIL),
    TimeoutError(PRIVATE_DETAIL),
])
async def test_postgresql_unavailable(pool, failure):
    pool.__aenter__.side_effect = failure
    assert_down(await health.check_postgresql())


async def test_http_ready(http_probe):
    check, route = http_probe
    route.respond(200, text="ready")
    result = await check()
    assert route.call_count == 1
    assert route.calls.last.request.extensions["timeout"]["read"] == 3.0
    assert isinstance(result, DependencyHealth)
    assert result.status == "UP"
    assert result.latency_ms >= 0
    assert result.error is None


@pytest.mark.parametrize("status", [302, 401, 503])
async def test_http_not_ready(http_probe, status):
    check, route = http_probe
    route.respond(status, text=PRIVATE_DETAIL)
    result = await check()
    assert_down(result)
    assert str(status) in result.error


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadTimeout])
async def test_http_unavailable(http_probe, failure):
    check, route = http_probe
    route.mock(side_effect=failure(PRIVATE_DETAIL))
    assert_down(await check())


async def test_http_deadline_covers_entire_request(http_probe):
    check, route = http_probe

    async def stalled_response(request):
        await asyncio.Event().wait()

    route.mock(side_effect=stalled_response)
    result = await asyncio.wait_for(check(timeout_seconds=0.05), timeout=2)
    assert_down(result)
    assert "thời gian chờ" in result.error


async def test_slow_sql_and_failed_http_do_not_interrupt_other_checks(pool, respx_mock):
    async def slow_query(statement):
        await asyncio.Event().wait()

    pool.__aenter__.return_value.execute = AsyncMock(side_effect=slow_query)
    prometheus = respx_mock.get("http://monitoring.test/prometheus/-/ready").respond(503)
    alertmanager = respx_mock.get("http://monitoring.test/alertmanager/-/ready").respond(200)

    pg, prom, am = await asyncio.wait_for(asyncio.gather(
        health.check_postgresql(timeout_seconds=0.01),
        health.check_prometheus(timeout_seconds=1.5),
        health.check_alertmanager(),
    ), timeout=5)

    assert_down(pg)
    assert "thời gian chờ" in pg.error
    pool.__aexit__.assert_awaited_once()
    assert_down(prom)
    assert am.status == "UP"
    assert prometheus.calls.last.request.extensions["timeout"]["connect"] == 1.5
    assert alertmanager.calls.last.request.extensions["timeout"]["connect"] == 3.0


@pytest.mark.parametrize("sql_error, prom_code, am_code, expected", [
    pytest.param(None, 200, 200, HealthStatus.HEALTHY, id="UT-01-all-up"),
    pytest.param(ConnectionRefusedError, 200, 200, HealthStatus.UNHEALTHY, id="UT-02-postgresql-down"),
    pytest.param(None, 503, 200, HealthStatus.DEGRADED, id="UT-03-prometheus-down"),
    pytest.param(None, 200, 503, HealthStatus.DEGRADED, id="UT-04-alertmanager-down"),
    pytest.param(None, 503, 503, HealthStatus.DEGRADED, id="UT-05-both-monitoring-services-down"),
    pytest.param(ConnectionRefusedError, 503, 503, HealthStatus.UNHEALTHY, id="UT-06-all-down"),
    pytest.param(TimeoutError, 200, 200, HealthStatus.UNHEALTHY, id="UT-07-postgresql-timeout"),
    pytest.param(RuntimeError, 200, 200, HealthStatus.UNHEALTHY, id="UT-09-unexpected-sql-exception"),
])
async def test_get_health_status(pool, respx_mock, sql_error, prom_code, am_code, expected):
    execute = pool.__aenter__.return_value.execute
    if sql_error is not None:
        execute.side_effect = sql_error(PRIVATE_DETAIL)
    prom = respx_mock.get("http://monitoring.test/prometheus/-/ready").respond(prom_code)
    am = respx_mock.get("http://monitoring.test/alertmanager/-/ready").respond(am_code)

    result = await health.get_health_status()

    execute.assert_awaited_once()
    assert prom.call_count == am.call_count == 1
    assert result.status is expected
    for name, failed in (
        ("postgresql", sql_error is not None),
        ("prometheus", prom_code == 503),
        ("alertmanager", am_code == 503),
    ):
        dependency = result.dependencies[name]
        if failed:
            assert_down(dependency)
        else:
            assert dependency.status == "UP"
            assert dependency.error is None
    if sql_error is TimeoutError:
        assert "thời gian chờ" in result.dependencies["postgresql"].error


async def test_health_checks_run_concurrently_and_report_backend_metadata(monkeypatch):
    barrier = asyncio.Barrier(3)

    async def probe():
        await barrier.wait()
        return DependencyHealth(status="UP", latency_ms=1)

    for name in ("check_postgresql", "check_prometheus", "check_alertmanager"):
        monkeypatch.setattr(health, name, probe)
    monkeypatch.setattr(settings, "VERSION", "1.2.3")
    monkeypatch.setattr(health, "_STARTED_AT", 100.0)
    monkeypatch.setattr(health, "monotonic", lambda: 142.9)

    before = datetime.now(UTC)
    result = await asyncio.wait_for(health.get_health_status(), timeout=2)
    assert isinstance(result, HealthCheckResponse)
    assert result.status is HealthStatus.HEALTHY
    assert result.version == "1.2.3"
    assert result.uptime_seconds == 42
    assert result.timestamp.tzinfo is UTC
    assert before <= result.timestamp <= datetime.now(UTC)


async def test_swagger_documents_public_health_endpoint():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        docs = await client.get("/docs")
        schema = await client.get(app.openapi_url)
        for asset in ("swagger-ui-bundle.js", "swagger-ui.css"):
            url = f"/docs/assets/{asset}"
            assert url in docs.text
            assert (await client.head(url)).status_code == 200

    assert docs.status_code == 200
    assert app.openapi_url in docs.text
    operation = schema.json()["paths"][f"{settings.API_V1_STR}/health"]["get"]
    assert "Health" in operation["tags"]
    assert not operation.get("security")
    assert not operation.get("parameters")
    assert "requestBody" not in operation
    responses = operation["responses"]
    success = responses["200"]["content"]["application/json"]["schema"]
    assert responses["503"]["content"]["application/json"]["schema"] == success
    assert "HealthCheckResponse" in success["$ref"]
    for code, statuses in (("200", {"HEALTHY", "DEGRADED"}), ("503", {"UNHEALTHY"})):
        examples = responses[code]["content"]["application/json"]["examples"]
        assert examples.keys() == statuses
        for name, example in examples.items():
            parsed = SingleResponse[HealthCheckResponse].model_validate(example["value"])
            assert parsed.data.status.value == name


@pytest.mark.parametrize("pg, prom, am, expected, http_status", [
    ("UP", "UP", "UP", "HEALTHY", 200),
    ("UP", "DOWN", "UP", "DEGRADED", 200),
    ("UP", "UP", "DOWN", "DEGRADED", 200),
    ("UP", "DOWN", "DOWN", "DEGRADED", 200),
    ("DOWN", "UP", "UP", "UNHEALTHY", 503),
    ("DOWN", "DOWN", "UP", "UNHEALTHY", 503),
    ("DOWN", "UP", "DOWN", "UNHEALTHY", 503),
    ("DOWN", "DOWN", "DOWN", "UNHEALTHY", 503),
])
async def test_health_endpoint_all_combinations(monkeypatch, pg, prom, am, expected, http_status):
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    dependencies = {
        "postgresql": DependencyHealth(status=pg, latency_ms=1, error="timeout" if pg == "DOWN" else None),
        "prometheus": DependencyHealth(status=prom, latency_ms=2, version="3.0"),
        "alertmanager": DependencyHealth(status=am, latency_ms=3),
    }
    for name, result in dependencies.items():
        monkeypatch.setattr(health, f"check_{name}", AsyncMock(return_value=result))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(f"{settings.API_V1_STR}/health")

    assert response.status_code == http_status
    body = response.json()
    parsed = SingleResponse[HealthCheckResponse].model_validate(body)
    assert parsed.data.version == settings.VERSION
    assert parsed.data.uptime_seconds >= 0
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    assert body["data"]["status"] == expected
    assert body["data"]["timestamp"].endswith("Z")
    assert body["data"]["dependencies"] == {name: dep.model_dump() for name, dep in dependencies.items()}
