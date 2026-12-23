from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.integrations.prometheus.client import PrometheusClient, PrometheusTimeoutError, Sample
from app.models.incident import Incident
from app.models.infrastructure import Container, Environment, Node, Service

URL = f"{settings.API_V1_STR}/monitoring/overview"


@pytest.fixture
async def environments(db_session):
    local = Environment(id=uuid4(), name="Local Server", type="ON_PREM")
    cloud = Environment(id=uuid4(), name="AWS Cloud", type="CLOUD")
    db_session.add_all([local, cloud])
    await db_session.flush()
    now = datetime.now(UTC)
    nodes = [
        Node(node_id=key, hostname=key, ip_address=f"10.0.0.{i}", environment_id=env.id,
             deleted_at=now if key == "deleted" else None)
        for i, (key, env) in enumerate([
            ("local-a", local), ("local-b", local), ("cloud-a", cloud), ("deleted", cloud),
        ], 1)
    ]
    web = Container(node=nodes[0], name="web", runtime_id="shared")
    db_session.add_all([
        *nodes, web, Container(node=nodes[1], name="other", runtime_id="other"),
        Container(node=nodes[2], name="web", runtime_id="shared"),
        Container(node=nodes[3], name="deleted", runtime_id="deleted"),
        Service(name="Web", environment_id=local.id, protocol="HTTP", endpoint_url="http://shared",
                nodes=[nodes[0]], containers=[web]),
        Service(name="Web", environment_id=cloud.id, protocol="HTTP", endpoint_url="http://shared"),
        Service(name="Slow", environment_id=local.id, protocol="HTTP", endpoint_url="http://slow"),
        Service(name="Unknown", environment_id=cloud.id, protocol="HTTP"),
        Service(name="Deleted", environment_id=cloud.id, protocol="HTTP", deleted_at=now),
    ])
    for i, status in enumerate(["DETECTED", "ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "CLOSED"]):
        db_session.add(Incident(
            environment_id=cloud.id if status == "INVESTIGATING" else local.id,
            code=f"OVERVIEW-{i}", title="Overview", status=status, severity="WARNING",
            started_at=now, resolution_note="Fixed" if status == "RESOLVED" else None,
        ))
    await db_session.flush()
    db_session.expunge_all()
    return local.id, cloud.id


@pytest.fixture
def sources(monkeypatch, respx_mock, environments):
    local, cloud = environments
    monkeypatch.setattr(settings, "SERVICE_LATENCY_WARNING_MS", 2000)
    alerts = respx_mock.get(f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts")
    alerts.respond(200, json=[
        {"labels": {"environment": "local", "severity": "critical"}, "status": {"state": "active"}},
        {"labels": {"environment_id": str(local), "severity": "warning"}},
        {"labels": {"node_id": "cloud-a", "severity": "INFO"}},
        {"labels": {"environment_id": str(cloud), "severity": "critical"},
         "status": {"state": "suppressed", "inhibitedBy": ["parent"]}},
        {"labels": {"environment": "cloud", "severity": "warning"},
         "status": {"state": "suppressed", "silencedBy": ["silence"]}},
    ])

    def query(expression, at):
        def values(**items):
            return [Sample({"node_id": key.replace("_", "-")}, at, value) for key, value in items.items()]

        web = {"node_id": "local-a", "runtime_id": "shared"}
        if "node_cpu_seconds_total" in expression:
            return values(local_a=0, cloud_a=80, deleted=100)
        if "node_memory_MemAvailable_bytes" in expression:
            return values(local_a=20, cloud_a=100)
        if "node_filesystem_free_bytes" in expression:
            assert 'mountpoint="/"' in expression
            return values(local_a=42)
        if expression.startswith("container_last_seen"):
            return [Sample(web, at, at)]
        if expression.startswith("container_runtime_state"):
            return [Sample({**web, "state": "running"}, at, 1)]
        if expression.startswith('up{job="cadvisor"'):
            return values(local_a=1, cloud_a=1)
        if expression.startswith("up{"):
            return values(local_a=1, local_b=0, cloud_a=1, deleted=1)
        if expression.startswith("probe_success"):
            return [
                Sample({"instance": "http://shared", "environment": "local"}, at, 1),
                Sample({"instance": "http://shared", "environment": "cloud"}, at, 0),
                Sample({"instance": "http://slow", "environment": "local"}, at, 1),
            ]
        assert expression.startswith("probe_duration_seconds")
        return [Sample({"instance": "http://slow", "environment": "local"}, at, 3)]

    prom = AsyncMock(side_effect=query)
    monkeypatch.setattr(PrometheusClient, "query", prom)
    return prom, alerts


async def test_overview_all(client, sources):
    prom, alerts = sources
    response = await client.get(URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"] == {"request_id": response.headers["X-Request-ID"], "warnings": []}
    data = body["data"]
    assert data["nodes"] == dict(total=3, up=2, down=1, unknown=0)
    assert data["containers"] == dict(total=3, running=1, exited=1, unknown=1)
    assert data["services"] == dict(total=4, up=1, down=1, degraded=1, unknown=1)
    assert data["incidents"] == dict(open=3, detected=1, acknowledged=1, investigating=1)
    assert data["alerts"] == dict(firing=3, critical=1, warning=1, info=1, inhibited=1)
    assert data["avg_resource_usage"] == dict(cpu_usage_percent=40, memory_usage_percent=60, disk_usage_percent=42)
    assert set(data["data_sources"]) == {"postgresql", "prometheus", "alertmanager"}
    for source in data["data_sources"].values():
        assert source["status"] == "UP" and source["error"] is None and source["latency_ms"] >= 0
    assert alerts.call_count == 1
    assert len({call.args[0] for call in prom.await_args_list}) == prom.await_count == 9
    assert len({call.args[1] for call in prom.await_args_list}) == 1


async def test_overview_scopes_every_section(client, environments, sources):
    local, cloud = environments
    response = await client.get(URL, params={"environment_id": cloud})
    data = response.json()["data"]
    assert data["nodes"] == dict(total=1, up=1, down=0, unknown=0)
    assert data["containers"] == dict(total=1, running=0, exited=1, unknown=0)
    assert data["services"] == dict(total=2, up=0, down=1, degraded=0, unknown=1)
    assert data["alerts"] == dict(firing=1, critical=0, warning=0, info=1, inhibited=1)
    assert data["incidents"] == dict(open=1, detected=0, acknowledged=0, investigating=1)
    assert data["avg_resource_usage"] == dict(cpu_usage_percent=80, memory_usage_percent=100, disk_usage_percent=None)
    response = await client.get(URL, params={"environment_id": local})
    data = response.json()["data"]
    assert data["alerts"] == dict(firing=2, critical=1, warning=1, info=0, inhibited=0)
    assert data["services"] == dict(total=2, up=1, down=0, degraded=1, unknown=0)
    assert data["avg_resource_usage"]["cpu_usage_percent"] == 0


async def test_empty_environment(client, sources):
    data = (await client.get(URL, params={"environment_id": uuid4()})).json()["data"]
    for section in ("nodes", "containers", "services", "incidents", "alerts"):
        assert all(value == 0 for value in data[section].values())
    assert all(value is None for value in data["avg_resource_usage"].values())


async def test_overview_http_clients_keep_other_metrics_on_bad_disk_response(client, environments, respx_mock):
    def respond(request):
        params = request.url.params
        expression = params["query"]
        if "node_filesystem" in expression:
            return httpx.Response(502, text="internal upstream details")
        at = float(params["time"])
        result = []
        if "node_cpu_seconds_total" in expression:
            result = [{"metric": {"node_id": "local-a"}, "value": [at, "27.5"]}]
        if expression.startswith("up{job=~"):
            result = [
                {"metric": {"node_id": "local-a"}, "values": [[at - 5, "1"]]},
                {"metric": {"node_id": "local-b"}, "values": [[at - 121, "0"]]},
            ]
            return httpx.Response(200, json={"status": "success", "data": {"resultType": "matrix", "result": result}})
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": result}})

    respx_mock.get(f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/query").mock(side_effect=respond)
    respx_mock.get(f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts").respond(200, json=[])
    response = await client.get(URL, params={"environment_id": environments[0]})
    assert response.status_code == 200 and "internal upstream details" not in response.text
    data = response.json()["data"]
    assert data["nodes"] == dict(total=2, up=1, down=0, unknown=1)
    assert data["data_sources"]["prometheus"]["status"] == "DOWN"
    assert data["avg_resource_usage"] == dict(cpu_usage_percent=27.5, memory_usage_percent=None, disk_usage_percent=None)
    assert data["alerts"]["firing"] == 0


@pytest.mark.parametrize("failure", ["timeout", "connection", "http", "invalid"])
async def test_alertmanager_outage(client, sources, failure):
    _, alerts = sources
    if failure == "timeout":
        alerts.mock(side_effect=httpx.ReadTimeout("secret"))
    elif failure == "connection":
        alerts.mock(side_effect=httpx.ConnectError("secret"))
    elif failure == "http":
        alerts.respond(503)
    else:
        alerts.respond(200, json={"unexpected": "payload"})
    response = await client.get(URL)
    assert response.status_code == 200
    body = response.json()
    data = body["data"]
    assert data["alerts"] is None and data["nodes"]["up"] == 2 and data["services"]["up"] == 1
    assert data["incidents"]["open"] == 3 and data["avg_resource_usage"]["cpu_usage_percent"] == 40
    source = data["data_sources"]["alertmanager"]
    assert source["status"] == "DOWN" and source["error"].startswith("ALERTMANAGER_UNAVAILABLE")
    assert [w["code"] for w in body["meta"]["warnings"]] == ["ALERTMANAGER_UNAVAILABLE"]
    assert "secret" not in response.text


@pytest.mark.parametrize("partial", [False, True])
async def test_prometheus_outage(client, sources, partial):
    prom, _ = sources
    respond = prom.side_effect

    def query(expression, at):
        if not partial or "node_filesystem" in expression:
            raise PrometheusTimeoutError("secret")
        return respond(expression, at)

    prom.side_effect = query
    response = await client.get(URL)
    assert response.status_code == 200 and "secret" not in response.text
    body = response.json()
    data = body["data"]
    assert data["data_sources"]["prometheus"]["status"] == "DOWN"
    assert [w["code"] for w in body["meta"]["warnings"]] == ["PROMETHEUS_UNAVAILABLE"]
    assert data["incidents"]["open"] == data["alerts"]["firing"] == 3
    if partial:
        assert data["nodes"]["up"] == 2
        assert data["avg_resource_usage"] == dict(cpu_usage_percent=40, memory_usage_percent=60, disk_usage_percent=None)
    else:
        for key, total in [("nodes", 3), ("containers", 3), ("services", 4)]:
            assert data[key]["unknown"] == data[key]["total"] == total
        assert data["avg_resource_usage"] is None


@pytest.mark.parametrize("scenario", ["global", "filtered", "all_down"])
async def test_database_outage(client, sources, environments, db_session, monkeypatch, scenario):
    prom, alerts = sources
    for method in ("scalars", "scalar"):
        monkeypatch.setattr(db_session, method, AsyncMock(side_effect=OperationalError("secret", None, Exception())))
    if scenario == "all_down":
        prom.side_effect = PrometheusTimeoutError()
        alerts.respond(503)
    params = {"environment_id": environments[0]} if scenario == "filtered" else {}
    response = await client.get(URL, params=params)
    assert response.status_code == 200 and "secret" not in response.text
    body = response.json()
    data = body["data"]
    assert all(data[key] is None for key in ("nodes", "containers", "services", "incidents"))
    assert data["data_sources"]["postgresql"]["status"] == "DOWN"
    assert body["meta"]["warnings"][0]["code"] == "DATABASE_UNAVAILABLE"
    if scenario == "global":
        assert data["alerts"]["firing"] == 3 and data["avg_resource_usage"]["disk_usage_percent"] == 42
    else:
        assert data["alerts"] is None and data["avg_resource_usage"] is None
    if scenario == "all_down":
        assert len(body["meta"]["warnings"]) == 3
        assert all(s["status"] == "DOWN" for s in data["data_sources"].values())


@pytest.mark.parametrize("params", [
    {"environment_id": "bad"}, {"unexpected": "x"}, [("environment_id", str(uuid4()))] * 2,
])
async def test_overview_validation(client, sources, params):
    response = await client.get(URL, params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    sources[0].assert_not_awaited()
    assert not sources[1].called
