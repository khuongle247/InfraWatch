"""API-016 and API-018 acceptance scenarios, with real SQL and isolated HTTP stubs."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.core.config import settings
from app.models.infrastructure import Environment, Node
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
