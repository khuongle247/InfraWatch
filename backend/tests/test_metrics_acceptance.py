"""Monitoring acceptance scenarios, with real SQL and isolated HTTP stubs."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.core.config import settings
from app.models.infrastructure import Container, Environment, Node
from app.schemas.metrics import NODE_METRIC_UNITS

CPU = "cpu_usage_percent"
RAM = "memory_usage_percent"
PAIR = f"{CPU},{RAM}"
TEMP = "temperature_celsius"
START = datetime(2026, 12, 17, 6, tzinfo=UTC)
WINDOW = {
    "metrics": PAIR, "from": "2026-12-17T06:00:00Z",
    "to": "2026-12-17T07:00:00Z", "step": "1m",
}


@pytest.fixture
async def cloud_node(db_session):
    env = Environment(name="Metrics acceptance", type="CLOUD")
    db_session.add(env)
    await db_session.flush()
    node = Node(environment_id=env.id, node_id="cloud-instance-01", hostname="test", ip_address="192.0.2.1")
    db_session.add(node)
    await db_session.flush()
    return node


def prometheus_response(request: httpx.Request):
    params = request.url.params
    expression = params["query"]
    assert 'node_id="cloud-instance-01"' in expression
    value = "25.6" if "node_cpu_seconds_total" in expression else "64.2"
    if request.url.path.endswith("/query_range"):
        step = int(params["step"])
        start = int(float(params["start"]))
        end = int(float(params["end"]))
        assert start == START.timestamp() and end == start + 3600 - step
        values = [[t, value] for t in range(start, end + 1, step)]
        data = {"resultType": "matrix", "result": [{"metric": {}, "values": values}]}
    else:
        result = [] if "node_hwmon_temp_celsius" in expression else [
            {"metric": {}, "value": [float(params["time"]), value]}
        ]
        data = {"resultType": "vector", "result": result}
    return httpx.Response(200, json={"status": "success", "data": data})


@pytest.mark.parametrize("case,params,status,code", [
    ("TC01", {}, 200, None),
    ("TC02", {"metrics": PAIR}, 200, None),
    ("TC03", {}, 404, "NOT_FOUND"),
    ("TC04", {"metrics": "unknown"}, 422, "VALIDATION_ERROR"),
    ("TC05", {"metrics": TEMP}, 200, None),
    ("TC06", {"metrics": CPU}, 503, "PROMETHEUS_UNAVAILABLE"),
    ("TC07", {"metrics": CPU}, 504, "UPSTREAM_TIMEOUT"),
    ("TC08", WINDOW, 200, None),
    ("TC09", {k: v for k, v in WINDOW.items() if k != "step"}, 200, None),
    ("TC10", {**WINDOW, "from": "2026-12-17T08:00:00Z"}, 422, "VALIDATION_ERROR"),
    ("TC11", {**WINDOW, "from": "2026-11-16T06:00:00Z", "step": "1h"}, 422, "RANGE_TOO_LARGE"),
    ("TC12", {**WINDOW, "to": "2026-12-18T06:00:01Z"}, 422, "RANGE_TOO_LARGE"),
    ("TC13", {**WINDOW, "step": "14s"}, 422, "VALIDATION_ERROR"),
    ("TC14", {k: v for k, v in WINDOW.items() if k != "metrics"}, 422, "VALIDATION_ERROR"),
    ("TC15", WINDOW, 404, "NOT_FOUND"),
    ("TC16", {**WINDOW, "metrics": "container_cpu_usage_percent"}, 422, "VALIDATION_ERROR"),
    ("TC17", {**WINDOW, "metrics": CPU}, 503, "PROMETHEUS_UNAVAILABLE"),
    ("TC18", {**WINDOW, "metrics": CPU}, 504, "UPSTREAM_TIMEOUT"),
], ids=[f"TC{i:02d}" for i in range(1, 19)])
async def test_node_metrics_acceptance(
    case, params, status, code, client, cloud_node, respx_mock, record_property,
):
    is_range = int(case[2:]) >= 8
    endpoint = "query_range" if is_range else "query"
    effects = {503: httpx.ConnectError, 504: httpx.ReadTimeout}
    route = respx_mock.get(f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/{endpoint}").mock(
        side_effect=effects.get(status, prometheus_response)
    )
    node_id = uuid4() if status == 404 else cloud_node.id
    url = f"{settings.API_V1_STR}/monitoring/nodes/{node_id}" + ("/range" if is_range else "")
    response = await client.get(url, params=params)
    body = response.json()
    record_property("http_status", response.status_code)
    record_property("error_code", body.get("error", {}).get("code", ""))
    record_property("prometheus_calls", route.call_count)
    assert response.status_code == status, response.text
    assert (body["error"] if code else body["meta"])["request_id"] == response.headers["X-Request-ID"]
    if code:
        assert body["error"]["code"] == code
        assert route.call_count == (0 if status in (404, 422) else 1)
        return

    data = body["data"]
    assert data["target_id"] == str(node_id) and data["target_type"] == "node"
    if not is_range:
        metrics = data["metrics"]
        keys = params["metrics"].split(",") if params else list(NODE_METRIC_UNITS)
        assert list(metrics) == keys and route.call_count == len(keys)
        assert len({call.request.url.params["time"] for call in route.calls}) == 1
        record_property("metric_count", len(metrics))
        if TEMP in metrics:
            assert metrics[TEMP] == {"unit": "celsius", "timestamp": None, "value": None}
        if CPU in metrics:
            assert metrics[CPU]["value"] == 25.6 and metrics[RAM]["value"] == 64.2
        return

    assert route.call_count == 2 and [s["metric"] for s in data["series"]] == [CPU, RAM]
    step = data["step_seconds"]
    assert step == (60 if case == "TC08" else 15)
    record_property("step_seconds", step)
    record_property("points_per_series", len(data["series"][0]["points"]))
    for series, expected in zip(data["series"], (25.6, 64.2), strict=True):
        assert series["unit"] == "percent"
        assert len(series["points"]) == 3600 // step
        for i, point in enumerate(series["points"]):
            assert point["value"] == expected
            assert datetime.fromisoformat(point["timestamp"]) == START + timedelta(seconds=i * step)


CONTAINER_CPU = "container_cpu_usage_percent"
CONTAINER_RAM = "container_memory_usage_bytes"
RUNTIME = "ab" * 32


@pytest.fixture
async def container(db_session, cloud_node):
    row = Container(node_id=cloud_node.id, runtime_id=RUNTIME, name="api")
    db_session.add(row)
    await db_session.flush()
    return row


@pytest.fixture
def instant_query(respx_mock):
    return respx_mock.get(f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/query")


@pytest.mark.parametrize("selection,keys", [
    (None, [CONTAINER_CPU, CONTAINER_RAM]),
    (CONTAINER_CPU, [CONTAINER_CPU]),
    (CONTAINER_RAM, [CONTAINER_RAM]),
    (f"{CONTAINER_RAM}, {CONTAINER_CPU},{CONTAINER_RAM}", [CONTAINER_RAM, CONTAINER_CPU]),
])
async def test_container_instant(client, container, instant_query, selection, keys):
    def respond(request):
        expression = request.url.params["query"]
        assert 'job="cadvisor",node_id="cloud-instance-01"' in expression
        assert f'runtime_id="{RUNTIME}"' in expression and f'container_id="{RUNTIME}"' in expression
        assert 'id=~' in expression and "timestamp(" in expression
        if "container_cpu_usage_seconds_total" in expression:
            assert CONTAINER_CPU in keys and "100 * sum" in expression and "[5m]" in expression
            labels, value = {"id": f"/system.slice/docker-{RUNTIME}.scope"}, "142.5"
        else:
            assert CONTAINER_RAM in keys and "container_memory_working_set_bytes" in expression
            labels, value = {"container_id": RUNTIME}, "0"
        result = [
            {"metric": {"node_id": "other", "runtime_id": RUNTIME}, "value": [101, "999"]},
            {"metric": {"node_id": "cloud-instance-01", "runtime_id": "other"}, "value": [101, "999"]},
            {"metric": {"node_id": "cloud-instance-01", **labels}, "value": [100, value]},
        ]
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": result}})

    instant_query.mock(side_effect=respond)
    params = {} if selection is None else {"metrics": selection}
    response = await client.get(f"{settings.API_V1_STR}/monitoring/containers/{container.id}", params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    data = body["data"]
    assert data["target_id"] == str(container.id) and data["target_type"] == "container"
    assert list(data["metrics"]) == keys and instant_query.call_count == len(keys)
    assert len({call.request.url.params["time"] for call in instant_query.calls}) == 1
    for key in keys:
        assert data["metrics"][key] == {
            "unit": "percent" if key == CONTAINER_CPU else "bytes",
            "timestamp": "1970-01-01T00:01:40Z",
            "value": 142.5 if key == CONTAINER_CPU else 0,
        }


async def test_container_missing_samples(client, container, instant_query):
    instant_query.respond(200, json={"status": "success", "data": {"resultType": "vector", "result": []}})
    response = await client.get(f"{settings.API_V1_STR}/monitoring/containers/{container.id}")
    assert response.status_code == 200
    assert response.json()["data"]["metrics"] == {
        CONTAINER_CPU: {"unit": "percent", "value": None, "timestamp": None},
        CONTAINER_RAM: {"unit": "bytes", "value": None, "timestamp": None},
    }


async def test_container_on_deleted_node(client, db_session, cloud_node, container, instant_query):
    cloud_node.deleted_at = datetime.now(UTC)
    await db_session.flush()
    response = await client.get(f"{settings.API_V1_STR}/monitoring/containers/{container.id}")
    assert response.status_code == 404
    assert not instant_query.called


@pytest.mark.parametrize("params,status,code", [
    ({}, 404, "NOT_FOUND"),
    ({"metrics": CPU}, 422, "VALIDATION_ERROR"),
    ({"metrics": f"{CONTAINER_CPU},unknown"}, 422, "VALIDATION_ERROR"),
    ({"metrics": ""}, 422, "VALIDATION_ERROR"),
    ({"step": "15s"}, 422, "VALIDATION_ERROR"),
    ([("metrics", CONTAINER_CPU), ("metrics", CONTAINER_RAM)], 422, "VALIDATION_ERROR"),
    ({"metrics": CONTAINER_CPU}, 503, "PROMETHEUS_UNAVAILABLE"),
    ({"metrics": CONTAINER_RAM}, 504, "UPSTREAM_TIMEOUT"),
])
async def test_container_instant_errors(client, container, instant_query, params, status, code):
    instant_query.mock(side_effect=httpx.ReadTimeout if status == 504 else httpx.ConnectError)
    target = uuid4() if status == 404 else container.id
    response = await client.get(f"{settings.API_V1_STR}/monitoring/containers/{target}", params=params)
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert instant_query.call_count == (1 if status in (503, 504) else 0)


CONTAINER_WINDOW = {
    "metrics": f"{CONTAINER_CPU},{CONTAINER_RAM}",
    "from": "2026-12-19T02:00:00Z",
    "to": "2026-12-19T03:00:00Z",
    "step": "60",
}


@pytest.fixture
def range_query(respx_mock):
    return respx_mock.get(f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/query_range")


async def test_container_range_one_hour(client, container, range_query):
    start = datetime.fromisoformat(CONTAINER_WINDOW["from"])
    ts = int(start.timestamp())

    def respond(request):
        params = request.url.params
        expression = params["query"]
        assert float(params["start"]) == ts and float(params["end"]) == ts + 59 * 60
        assert params["step"] == "60"
        assert 'job="cadvisor",node_id="cloud-instance-01"' in expression
        assert f'runtime_id="{RUNTIME}"' in expression
        if "container_cpu_usage_seconds_total" in expression:
            assert "rate(" in expression and "[5m]" in expression
            value = "123.5"
        else:
            assert "container_memory_working_set_bytes" in expression
            value = "1048576"
        result = [{
            "metric": {"node_id": "cloud-instance-01", "id": f"/docker/{RUNTIME}"},
            "values": [[ts + 60 * i, value] for i in range(61)],
        }]
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "matrix", "result": result}})

    range_query.mock(side_effect=respond)
    url = f"{settings.API_V1_STR}/monitoring/containers/{container.id}/range"
    response = await client.get(url, params=CONTAINER_WINDOW)
    assert response.status_code == 200, response.text
    assert range_query.call_count == 2
    assert response.json()["meta"]["request_id"] == response.headers["X-Request-ID"]
    data = response.json()["data"]
    assert data["target_type"] == "container" and data["target_id"] == str(container.id)
    assert data["from"] == CONTAINER_WINDOW["from"] and data["to"] == CONTAINER_WINDOW["to"]
    assert data["step_seconds"] == 60
    expected = [(CONTAINER_CPU, "percent", 123.5), (CONTAINER_RAM, "bytes", 1048576)]
    for series, (metric, unit, value) in zip(data["series"], expected, strict=True):
        assert series["metric"] == metric and series["unit"] == unit
        assert series["points"] == [
            {"timestamp": f"2026-12-19T02:{minute:02d}:00Z", "value": value} for minute in range(60)
        ]


@pytest.mark.parametrize("end,step,seconds,count", [
    ("2026-12-19T03:00:00Z", None, 15, 240),
    ("2026-12-20T02:00:00Z", None, 288, 300),
    ("2027-01-18T02:00:00Z", "30m", 1800, 1440),
    ("2026-12-19T02:00:01Z", "15s", 15, 1),
])
async def test_container_range_grid(client, container, range_query, end, step, seconds, count):
    params = {**CONTAINER_WINDOW, "to": end}
    if step is None:
        params.pop("step")
    else:
        params["step"] = step
    range_query.respond(200, json={"status": "success", "data": {"resultType": "matrix", "result": []}})
    url = f"{settings.API_V1_STR}/monitoring/containers/{container.id}/range"
    response = await client.get(url, params=params)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["step_seconds"] == seconds and len(data["series"]) == 2
    for series in data["series"]:
        assert len(series["points"]) == count
        assert all(point["value"] is None for point in series["points"])
        assert datetime.fromisoformat(series["points"][-1]["timestamp"]) < datetime.fromisoformat(end)


async def test_container_range_invalid_uuid(client, range_query):
    url = f"{settings.API_V1_STR}/monitoring/containers/bad-id/range"
    response = await client.get(url, params=CONTAINER_WINDOW)
    assert response.status_code == 422 and response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert not range_query.called


@pytest.mark.parametrize("changes,status,code", [
    ({"metrics": None}, 422, "VALIDATION_ERROR"),
    ({"from": None}, 422, "VALIDATION_ERROR"),
    ({"to": None}, 422, "VALIDATION_ERROR"),
    ({"metrics": CPU}, 422, "VALIDATION_ERROR"),
    ({"metrics": ""}, 422, "VALIDATION_ERROR"),
    ({"from": "2026-12-19T02:00:00"}, 422, "VALIDATION_ERROR"),
    ({"to": CONTAINER_WINDOW["from"]}, 422, "VALIDATION_ERROR"),
    ({"from": "2026-12-19T04:00:00Z"}, 422, "VALIDATION_ERROR"),
    ({"step": "14s"}, 422, "VALIDATION_ERROR"),
    ({"to": "2027-01-18T02:00:01Z", "step": "1h"}, 422, "RANGE_TOO_LARGE"),
    ({"to": "2026-12-20T02:00:01Z"}, 422, "RANGE_TOO_LARGE"),
    ({}, 404, "NOT_FOUND"),
    ({"metrics": CONTAINER_CPU}, 503, "PROMETHEUS_UNAVAILABLE"),
    ({"metrics": CONTAINER_RAM}, 504, "UPSTREAM_TIMEOUT"),
])
async def test_container_range_errors(client, container, range_query, changes, status, code):
    params = {k: v for k, v in (CONTAINER_WINDOW | changes).items() if v is not None}
    range_query.mock(side_effect=httpx.ReadTimeout if status == 504 else httpx.ConnectError)
    target = uuid4() if status == 404 else container.id
    response = await client.get(f"{settings.API_V1_STR}/monitoring/containers/{target}/range", params=params)
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert range_query.call_count == (1 if status in (503, 504) else 0)
