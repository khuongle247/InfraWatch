from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.api.dependencies import get_node_service, get_prometheus_client
from app.core.config import settings
from app.core.exceptions import ResourceNotFoundError
from app.integrations.prometheus.client import (
    PrometheusClient, PrometheusError, PrometheusTimeoutError, Sample, TimeSeries,
)
from app.main import create_application
from app.models.infrastructure import Node
from app.schemas.metrics import (
    NODE_METRIC_UNITS, InstantMetricsQuery, InstantMetricValue, RangeMetricsQuery, TimeSeriesPoint,
)
from app.services.node_service import NodeService

ID = uuid4()
BASE = f"{settings.API_V1_STR}/monitoring/nodes"
INSTANT = f"{BASE}/{ID}"
RANGE = f"{INSTANT}/range"
START = datetime(2026, 1, 1, tzinfo=UTC)
PARAMS = {"metrics": "cpu_usage_percent", "from": "2026-01-01T00:00:00Z", "to": "2026-01-01T01:00:00Z"}


@pytest.fixture
def inventory():
    service = AsyncMock(spec=NodeService)
    service.require_node.return_value = Node(id=ID, node_id="node-a")
    return service


@pytest.fixture
def prom():
    client = AsyncMock(spec=PrometheusClient)
    client.query.return_value = []
    client.query_range.return_value = []
    return client


@pytest.fixture
async def api(inventory, prom, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    app = create_application()
    app.dependency_overrides[get_node_service] = lambda: inventory
    app.dependency_overrides[get_prometheus_client] = lambda: prom
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.parametrize("step,seconds", [
    (15, 15), ("60", 60), ("15s", 15), ("1m", 60), ("5m", 300), ("30m", 1800), ("1h", 3600),
])
def test_step_in_seconds(step, seconds):
    query = RangeMetricsQuery.model_validate({**PARAMS, "step": step})
    assert query.step_seconds == seconds


@pytest.mark.parametrize("seconds", [1, 3599, 3600, 5400, 21600, 86400, 2592000])
def test_automatic_step(seconds):
    end = (START + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = RangeMetricsQuery.model_validate({**PARAMS, "to": end})
    assert query.step_seconds >= 15
    if seconds >= 3600:
        assert 240 <= query.points <= 360
    else:
        assert query.step_seconds == 15
    assert (query.points - 1) * query.step_seconds < seconds <= query.points * query.step_seconds


def test_schema_validation():
    assert InstantMetricsQuery(metrics="temperature_celsius, temperature_celsius").metric_keys == [
        "temperature_celsius"
    ]
    with pytest.raises(ValidationError):
        InstantMetricValue(value=float("nan"), unit="percent", timestamp=START)
    with pytest.raises(ValidationError):
        TimeSeriesPoint(value=float("inf"), timestamp=START)


@pytest.mark.parametrize("url,params", [
    (f"{BASE}/bad-id", {}),
    (f"{BASE}/bad-id/range", PARAMS),
    (INSTANT, {"metrics": ""}),
    (INSTANT, {"metrics": "container_cpu_usage_percent"}),
    (INSTANT, {"metrics": "cpu_usage_percent,up"}),
    (INSTANT, {"metrics": "sum(up)"}),
    (INSTANT, {"metrics": "cpu_usage_percent,"}),
    (INSTANT, [("metrics", "up"), ("metrics", "cpu_usage_percent")]),
    (RANGE, {"from": PARAMS["from"], "to": PARAMS["to"]}),
    (RANGE, {"metrics": "cpu_usage_percent", "to": PARAMS["to"]}),
    (RANGE, {"metrics": "cpu_usage_percent", "from": PARAMS["from"]}),
    (RANGE, {**PARAMS, "metrics": "service_up"}),
    (RANGE, {**PARAMS, "from": "2026-01-01"}),
    (RANGE, {**PARAMS, "from": "2026-01-01T00:00:00"}),
    (RANGE, {**PARAMS, "from": "2026-01-01T00:00:00+07:00"}),
    (RANGE, {**PARAMS, "from": "1767225600"}),
    (RANGE, {**PARAMS, "to": "2026-02-30T10:00:00Z"}),
    (RANGE, {**PARAMS, "to": PARAMS["from"]}),
    (RANGE, {**PARAMS, "to": "2025-12-31T23:59:59Z"}),
    (RANGE, {**PARAMS, "query": "up"}),
    (RANGE, {**PARAMS, "step": "9" * 350}),
    *((RANGE, {**PARAMS, "step": step}) for step in ("", "0", "-1", "14", "14s", "1.5m", "1d", "15ms", "NaN")),
])
async def test_invalid_requests_never_query_prometheus(api, inventory, prom, url, params):
    response = await api.get(url, params=params)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["request_id"] == response.headers["X-Request-ID"]
    inventory.require_node.assert_not_awaited()
    prom.query.assert_not_awaited()
    prom.query_range.assert_not_awaited()


@pytest.mark.parametrize("end,step", [
    ("2026-01-31T00:00:00.000001Z", "1h"),
    ("2026-01-02T00:00:00.000001Z", "1m"),
    ("2026-01-01T06:00:01Z", "15s"),
])
async def test_range_too_large(api, prom, inventory, end, step):
    response = await api.get(RANGE, params={**PARAMS, "to": end, "step": step})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RANGE_TOO_LARGE"
    inventory.require_node.assert_not_awaited()
    prom.query.assert_not_awaited()
    prom.query_range.assert_not_awaited()


async def test_instant_defaults_to_all_node_metrics(api, prom, inventory):
    response = await api.get(INSTANT)
    assert response.status_code == 200
    data = response.json()["data"]
    inventory.require_node.assert_awaited_once_with(ID)
    assert data["target_id"] == str(ID) and data["target_type"] == "node"
    assert len(data["metrics"]) == prom.query.await_count == 8
    assert set(data["metrics"]) == set(NODE_METRIC_UNITS)
    assert data["metrics"]["temperature_celsius"] == {"unit": "celsius", "value": None, "timestamp": None}
    assert all('node_id="node-a"' in call.args[0] for call in prom.query.await_args_list)
    assert len({call.args[1] for call in prom.query.await_args_list}) == 1
    prom.query_range.assert_not_awaited()


async def test_instant_all_metric_values_and_units(api, prom):
    readings = {
        "node_cpu_seconds_total": ("cpu_usage_percent", 25.6, "percent"),
        "node_memory_MemAvailable_bytes": ("memory_usage_percent", 64.2, "percent"),
        "node_filesystem_free_bytes": ("disk_usage_percent", 80.0, "percent"),
        "node_network_receive_bytes_total": ("network_receive_bytes_per_sec", 125.0, "bytes_per_second"),
        "node_network_transmit_bytes_total": ("network_transmit_bytes_per_sec", 0.0, "bytes_per_second"),
        "node_disk_read_bytes_total": ("disk_read_bytes_per_sec", 256.0, "bytes_per_second"),
        "node_disk_written_bytes_total": ("disk_write_bytes_per_sec", 512.0, "bytes_per_second"),
        "node_hwmon_temp_celsius": ("temperature_celsius", 42.75, "celsius"),
    }

    async def instant(expression, at):
        assert at.tzinfo is UTC
        reading, = [entry for selector, entry in readings.items() if selector in expression]
        return [Sample({}, START.timestamp() + 0.125, reading[1])]

    prom.query.side_effect = instant
    response = await api.get(INSTANT)
    assert response.status_code == 200
    assert response.json()["data"]["metrics"] == {
        key: {"unit": unit, "value": value, "timestamp": "2026-01-01T00:00:00.125000Z"}
        for key, value, unit in readings.values()
    }


async def test_instant_missing_sensor_keeps_other_metrics(api, prom):
    prom.query.side_effect = [[Sample({}, START.timestamp(), 0.0)], []]
    response = await api.get(INSTANT, params={"metrics": "cpu_usage_percent,temperature_celsius"})
    assert response.status_code == 200
    assert response.json()["data"]["metrics"] == {
        "cpu_usage_percent": {"value": 0.0, "unit": "percent", "timestamp": PARAMS["from"]},
        "temperature_celsius": {"value": None, "unit": "celsius", "timestamp": None},
    }


async def test_instant_selected_metric_zero(api, prom):
    prom.query.return_value = [Sample({}, START.timestamp(), 0.0)]
    response = await api.get(INSTANT, params={"metrics": "cpu_usage_percent"})
    assert response.json()["data"]["metrics"] == {
        "cpu_usage_percent": {"unit": "percent", "timestamp": PARAMS["from"], "value": 0.0},
    }
    prom.query.assert_awaited_once()


async def test_exact_limits_apply_per_series(api, prom):
    params = {**PARAMS, "metrics": "cpu_usage_percent,memory_usage_percent",
              "to": "2026-01-31T00:00:00Z", "step": "30m"}
    response = await api.get(RANGE, params=params)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["from"] == params["from"] and data["to"] == params["to"]
    assert data["step_seconds"] == 1800
    assert len(data["series"]) == prom.query_range.await_count == 2
    for series in data["series"]:
        assert len(series["points"]) == 1440
        assert series["points"][-1] == {"timestamp": "2026-01-30T23:30:00Z", "value": None}
    for call in prom.query_range.await_args_list:
        assert call.args[1:] == (START, START + timedelta(days=30, minutes=-30), 1800)


async def test_range_partial_last_step_and_missing_sample(api, prom):
    prom.query_range.return_value = [TimeSeries({}, [
        Sample({}, START.timestamp(), 0.0), Sample({}, START.timestamp() + 30, 2.5),
    ])]
    response = await api.get(RANGE, params={**PARAMS, "to": "2026-01-01T00:00:31Z"})
    data = response.json()["data"]
    assert data["step_seconds"] == 15
    assert [point["value"] for point in data["series"][0]["points"]] == [0.0, None, 2.5]
    assert prom.query_range.await_args.args[1:] == (START, START + timedelta(seconds=30), 15)


async def test_range_filters_boundaries_before_matching_samples(api, prom):
    # Rounding a sample at 30.1s to whole seconds would overwrite the point at 30s.
    prom.query_range.return_value = [TimeSeries({}, [
        Sample({}, START.timestamp(), 0.0),
        Sample({}, START.timestamp() - 0.1, 101.0),
        Sample({}, START.timestamp() + 15.2, 102.0),
        Sample({}, START.timestamp() + 30, 2.5),
        Sample({}, START.timestamp() + 30.1, 103.0),
    ])]
    response = await api.get(RANGE, params={**PARAMS, "to": "2026-01-01T00:00:30.100Z", "step": "15s"})
    assert response.status_code == 200
    points = response.json()["data"]["series"][0]["points"]
    assert [p["value"] for p in points] == [0.0, None, 2.5]


async def test_range_shorter_than_step_returns_only_start(api, prom):
    response = await api.get(RANGE, params={**PARAMS, "to": "2026-01-01T00:00:05Z", "step": "1m"})
    assert response.status_code == 200
    assert response.json()["data"]["series"][0]["points"] == [{"timestamp": PARAMS["from"], "value": None}]
    assert prom.query_range.await_args.args[1:] == (START, START, 60)


async def test_unknown_node_does_not_query_prometheus(api, inventory, prom):
    inventory.require_node.side_effect = ResourceNotFoundError()
    assert (await api.get(INSTANT)).status_code == 404
    prom.query.assert_not_awaited()


@pytest.mark.parametrize("error,status,code", [
    (PrometheusTimeoutError(), 504, "UPSTREAM_TIMEOUT"),
    (PrometheusError(), 503, "PROMETHEUS_UNAVAILABLE"),
])
async def test_strict_monitoring_errors(api, prom, error, status, code):
    prom.query.side_effect = error
    instant = await api.get(INSTANT, params={"metrics": "cpu_usage_percent"})
    assert instant.status_code == status
    assert instant.json()["error"]["code"] == code
    prom.query_range.side_effect = error
    response = await api.get(RANGE, params=PARAMS)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
