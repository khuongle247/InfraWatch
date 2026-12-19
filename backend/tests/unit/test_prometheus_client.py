from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest

from app.core.config import settings
from app.integrations.prometheus.client import (
    PrometheusClient, PrometheusError, PrometheusTimeoutError, Sample,
)
from app.services.node_telemetry import NodeTelemetry

BASE_URL = "http://metrics.test/prometheus"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "PROMETHEUS_URL", BASE_URL + "/")
    monkeypatch.setattr(settings, "PROMETHEUS_TIMEOUT_SECONDS", 2.5)
    return PrometheusClient()


def success(kind, result):
    return httpx.Response(200, json={
        "status": "success", "data": {"resultType": kind, "result": result},
    })


async def test_query_vector(client, respx_mock):
    expr = 'sum(up{job=~"node.*"}) + 1'
    route = respx_mock.get(f"{BASE_URL}/api/v1/query").mock(
        return_value=success("vector", [
            {"metric": {}, "value": [10.125, "2.5"]},
            *[{"metric": {}, "value": [10, value]} for value in ("NaN", "+Inf", "-Inf", "Inf")],
        ])
    )
    samples = await client.query(expr)
    request = route.calls.last.request
    assert dict(request.url.params) == {"query": expr}
    assert request.extensions["timeout"]["read"] == 2.5
    assert samples == [Sample({}, 10.125, 2.5)]
    assert isinstance(samples[0].value, float)
    assert samples[0].collected_at == datetime(1970, 1, 1, 0, 0, 10, 125000, tzinfo=UTC)
    assert samples[0].collected_at.tzinfo is UTC


async def test_instant_matrix_uses_latest_scrape_only(client, respx_mock):
    route = respx_mock.get(f"{BASE_URL}/api/v1/query").mock(
        return_value=success("matrix", [
            {"metric": {"job": "a"}, "values": [[1, "0"], [2, "1"]]},
            {"metric": {"job": "b"}, "values": [[1, "1"], [2, "NaN"]]},
            {"metric": {"job": "c"}, "values": []},
        ])
    )
    assert await client.query("up[5s]", at=0) == [Sample({"job": "a"}, 2, 1.0)]
    assert route.calls.last.request.url.params["time"] == "0"


async def test_query_range_preserves_series_and_finite_points(client, respx_mock):
    route = respx_mock.get(f"{BASE_URL}/api/v1/query_range").mock(
        return_value=success("matrix", [
            {"metric": {"job": "a"}, "values": [[0, "1"], [15, "NaN"], [30, "0"]]},
            {"metric": {"job": "b"}, "values": [[0, "+Inf"], [15, "1.25"], [30, "-Inf"]]},
            {"metric": {"job": "c"}, "values": []},
        ])
    )
    start = datetime(1970, 1, 1, 7, tzinfo=timezone(timedelta(hours=7)))
    series = await client.query_range("up", start, start + timedelta(seconds=30), "15s")
    assert dict(route.calls.last.request.url.params) == {
        "query": "up", "start": "0.0", "end": "30.0", "step": "15s",
    }
    assert [item.labels for item in series] == [{"job": "a"}, {"job": "b"}]
    assert [s.value for s in series[0].samples] == [1.0, 0.0]
    assert series[0].samples[1].collected_at == datetime.fromtimestamp(30, UTC)
    assert series[1].samples == [Sample({"job": "b"}, 15, 1.25)]


async def test_empty_results(client, respx_mock):
    respx_mock.get(f"{BASE_URL}/api/v1/query").mock(return_value=success("vector", []))
    respx_mock.get(f"{BASE_URL}/api/v1/query_range").mock(return_value=success("matrix", []))
    assert await client.query("up") == []
    assert await client.query_range("up", 0, 10, 5) == []


@pytest.mark.parametrize("start,end,step", [
    (2, 1, 1), (0, 1, 0), (0, 1, -1), (0, 1, ""), (datetime(2026, 1, 1), 1, 1),
])
async def test_invalid_range(client, start, end, step):
    with pytest.raises(ValueError):
        await client.query_range("up", start, end, step)


@pytest.mark.parametrize("response", [
    httpx.Response(503),
    httpx.Response(200, text="bad JSON"),
    httpx.Response(200, json={"status": "error", "error": "invalid query"}),
    success("scalar", [0, "1"]),
    success("vector", [{"metric": {}, "value": [0, "bad"]}]),
    success("vector", [{"metric": {}, "value": [1e30, "1"]}]),
])
async def test_prometheus_errors_are_distinct_from_empty_results(client, respx_mock, response):
    respx_mock.get(f"{BASE_URL}/api/v1/query").mock(return_value=response)
    with pytest.raises(PrometheusError):
        await client.query("up")


async def test_server_query_timeout(client, respx_mock):
    respx_mock.get(f"{BASE_URL}/api/v1/query").mock(return_value=httpx.Response(
        503, json={"status": "error", "errorType": "timeout", "error": "query timed out"},
    ))
    with pytest.raises(PrometheusTimeoutError, match="query timed out"):
        await client.query("up")


@pytest.mark.parametrize("error,expected", [
    (httpx.ReadTimeout, PrometheusTimeoutError),
    (httpx.ConnectError, PrometheusError),
])
async def test_network_error_and_inventory_fallback(client, respx_mock, error, expected):
    respx_mock.get(f"{BASE_URL}/api/v1/query_range").mock(side_effect=error)
    respx_mock.get(f"{BASE_URL}/api/v1/query").mock(side_effect=error)
    with pytest.raises(expected) as exc:
        await client.query_range("up", 0, 10, 5)
    assert isinstance(exc.value.__cause__, error)
    telemetry = NodeTelemetry(client)
    assert await telemetry.nodes() is None
    assert [warning.code for warning in telemetry.warnings] == ["PROMETHEUS_UNAVAILABLE"]
