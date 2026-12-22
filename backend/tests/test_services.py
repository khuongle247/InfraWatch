from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest

from app.core.config import settings
from app.integrations.alertmanager import client as alertmanager_client
from app.models.alert import AlertHistory
from app.models.infrastructure import Container, Environment, Node, Service
from app.services.node_telemetry import PrometheusClient, Sample, node_job_matcher

ROOT = f"{settings.API_V1_STR}/services"


@pytest.fixture
async def inventory(db_session):
    local = Environment(id=uuid4(), name="Local Server", type="ON_PREM")
    cloud = Environment(id=uuid4(), name="AWS Cloud", type="CLOUD")
    db_session.add_all([local, cloud])
    await db_session.flush()
    running = Node(node_id="running", hostname="host-one", ip_address="10.0.0.1", environment_id=local.id)
    stopped = Node(node_id="stopped", hostname="host-two", ip_address="10.0.0.2", environment_id=local.id)
    container = Container(node=running, name="web", runtime_id="web")
    now = datetime.now(UTC)
    services = {
        "up": Service(name="Alpha", protocol="HTTP", environment_id=local.id,
                      endpoint_url="http://probe/Shared", nodes=[running], containers=[container]),
        "down": Service(name="Alpha", protocol="HTTPS", environment_id=cloud.id,
                        endpoint_url="http://probe/Shared"),
        "degraded": Service(name="Beta", protocol="HTTPS", environment_id=local.id,
                            endpoint_url="https://probe/beta", nodes=[running, stopped], created_at=now),
        "slow": Service(name="Slow", protocol="TCP", environment_id=local.id,
                        endpoint_url="probe:443", created_at=now - timedelta(minutes=1)),
        "empty": Service(name="Empty", protocol="HTTPS", environment_id=local.id),
        "deleted": Service(name="Deleted", protocol="HTTP", environment_id=local.id, deleted_at=now),
    }
    db_session.add_all(services.values())
    await db_session.flush()
    return services


@pytest.fixture
def monitoring(monkeypatch, inventory):
    monkeypatch.setattr(settings, "SERVICE_LATENCY_WARNING_MS", 2000)
    vectors = {
        f"up{{{node_job_matcher()}}}[121s]": [({"node_id": "running"}, 1), ({"node_id": "stopped"}, 0)],
        "probe_success[121s]": [
            ({"environment": "local", "instance": "http://probe/Shared"}, 1),
            ({"environment": "cloud", "instance": "http://probe/Shared"}, 0),
            ({"service_id": str(inventory["degraded"].id)}, 1),
            ({"service_id": str(inventory["slow"].id)}, 1),
        ],
        "probe_duration_seconds[121s]": [({"service_id": str(inventory["slow"].id)}, 2.1)],
        "container_last_seen[121s]": [({"node_id": "running", "runtime_id": "web"}, None)],
        "container_runtime_state[121s]": [({"node_id": "running", "runtime_id": "web", "state": "running"}, 1)],
    }

    async def query(expression, at):
        return [Sample(labels, at, at if value is None else value) for labels, value in vectors.get(expression, [])]

    prometheus = AsyncMock(side_effect=query)
    monkeypatch.setattr(PrometheusClient, "query", prometheus)
    alertmanager = Mock(return_value=httpx.Response(200, json=[
        {"labels": {"service_id": str(inventory["up"].id)}},
        {"labels": {"service_name": "Alpha", "environment": "local"}, "status": {"state": "suppressed"}},
        {"labels": {"service_name": "Alpha", "environment": "cloud"}},
        {"labels": {"service_name": "Alpha"}},
        {"labels": {"service_id": str(inventory["up"].id), "environment": "cloud"}},
    ]))
    transport = httpx.MockTransport(alertmanager)
    monkeypatch.setattr(alertmanager_client, "AsyncClient", partial(httpx.AsyncClient, transport=transport))
    return prometheus, alertmanager


async def test_list_status_and_alerts_are_scoped_and_batched(client, inventory, monitoring):
    prometheus, alertmanager = monitoring
    response = await client.get(ROOT)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [item["name"] for item in payload["data"]] == ["Alpha", "Alpha", "Beta", "Empty", "Slow"]
    statuses = {item["id"]: item["status"] for item in payload["data"]}
    expected = {"up": "UP", "down": "DOWN", "degraded": "DEGRADED", "empty": "UNKNOWN", "slow": "DEGRADED"}
    assert statuses == {str(inventory[key].id): status for key, status in expected.items()}
    counts = {item["id"]: item["open_alert_count"] for item in payload["data"]}
    assert counts == {str(service.id): {"up": 2, "down": 1}.get(key, 0)
                      for key, service in inventory.items() if key != "deleted"}
    assert all(item["created_at"].endswith("Z") for item in payload["data"])
    assert payload["meta"]["pagination"] == {"page": 1, "page_size": 20, "total_items": 5, "total_pages": 1}
    expressions = [call.args[0] for call in prometheus.await_args_list]
    assert len(expressions) == len(set(expressions)) == 6
    assert "probe_duration_seconds[121s]" in expressions
    alertmanager.assert_called_once()
    assert alertmanager.call_args.args[0].url.path == "/api/v2/alerts"


async def test_list_filters_and_sorts_before_pagination(client, inventory, monitoring):
    local = inventory["up"].environment_id
    cloud = inventory["down"].environment_id
    combined = await client.get(ROOT, params={
        "environment_id": f"{local},{cloud}", "protocol": "HTTP,HTTPS", "q": "sHArEd",
    })
    assert combined.status_code == 200, combined.text
    assert {item["id"] for item in combined.json()["data"]} == {str(inventory[key].id) for key in ("up", "down")}

    result = await client.get(ROOT, params={
        "environment_id": str(local), "status": "UP,DEGRADED", "sort": "-status,-created_at",
        "page_size": 1, "page": 2,
    })
    assert result.status_code == 200, result.text
    assert [item["name"] for item in result.json()["data"]] == ["Beta"]
    assert result.json()["meta"]["pagination"] == {"page": 2, "page_size": 1, "total_items": 3, "total_pages": 3}
    literal = await client.get(ROOT, params={"q": "%"})
    assert literal.status_code == 200 and literal.json()["data"] == []


async def test_list_keeps_inventory_when_monitoring_fails(client, monitoring):
    prometheus, alertmanager = monitoring
    prometheus.side_effect = TimeoutError()
    alertmanager.return_value = httpx.Response(503)
    response = await client.get(ROOT)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["data"]) == 5
    assert all(item["status"] == "UNKNOWN" and item["open_alert_count"] is None for item in payload["data"])
    assert {warning["code"] for warning in payload["meta"]["warnings"]} == {
        "PROMETHEUS_UNAVAILABLE", "ALERTMANAGER_UNAVAILABLE",
    }


async def test_list_is_registered_in_swagger_and_validates_query(client):
    assert (await client.get("/docs")).status_code == 200
    openapi = (await client.get(f"{settings.API_V1_STR}/openapi.json")).json()
    operation = openapi["paths"][ROOT]["get"]
    assert {parameter["name"] for parameter in operation["parameters"]} == {
        "page", "page_size", "environment_id", "status", "protocol", "q", "sort",
    }
    for field, invalid in {"page": "0", "page_size": "101", "environment_id": "bad", "status": "BAD",
                           "protocol": "HTTP,FTP", "sort": "open_alert_count", "extra": "yes"}.items():
        response = await client.get(ROOT, params={field: invalid})
        assert response.status_code == 422
        assert response.json()["error"]["details"][0]["field"] == field


async def test_detail_includes_mappings_and_related_alert_history(client, db_session, inventory, monitoring):
    service = inventory["up"]
    service.description = "Mapped test service"
    now = datetime.now(UTC)
    db_session.add_all([
        AlertHistory(
            fingerprint=f"{index:016x}", alertname=alertname, severity="WARNING", status=status,
            instance="host-one", summary=alertname, service_id=target.id, environment_id=target.environment_id,
            starts_at=now - timedelta(minutes=index), ends_at=now if status == "RESOLVED" else None,
        )
        for index, (target, alertname, status) in enumerate([
            (service, "Current", "FIRING"),
            (service, "Earlier", "RESOLVED"),
            (inventory["down"], "Unrelated", "FIRING"),
        ], start=1)
    ])
    await db_session.flush()

    request_id = str(uuid4())
    response = await client.get(f"{ROOT}/{service.id}", headers={"X-Request-ID": request_id})
    assert response.status_code == 200, response.text
    payload = response.json()
    data = payload["data"]
    assert payload["meta"]["request_id"] == response.headers["X-Request-ID"] == request_id
    assert (data["id"], data["description"], data["is_monitored"]) == (str(service.id), service.description, True)
    assert data["status"] == "UP" and data["open_alert_count"] == 2
    assert [(node["node_id"], node["status"]) for node in data["nodes"]] == [("running", "UP")]
    assert [(item["name"], item["status"]) for item in data["containers"]] == [("web", "RUNNING")]
    assert data["containers"][0]["node_id"] == data["nodes"][0]["id"]
    assert [(alert["alertname"], alert["status"]) for alert in data["alerts"]] == [
        ("Current", "FIRING"), ("Earlier", "RESOLVED"),
    ]


async def test_detail_keeps_mapped_container_from_deleted_host(client, db_session, inventory, monitoring):
    service = inventory["up"]
    retired = Node(
        node_id="retired", hostname="retired", ip_address="10.0.0.3",
        environment_id=service.environment_id, deleted_at=datetime.now(UTC),
    )
    service.nodes.append(retired)
    service.containers.append(Container(node=retired, name="retired-web", runtime_id="retired-web"))
    await db_session.flush()

    response = await client.get(f"{ROOT}/{service.id}")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "UP"
    assert [node["node_id"] for node in data["nodes"]] == ["running"]
    assert {item["name"]: item["status"] for item in data["containers"]} == {
        "web": "RUNNING", "retired-web": "UNKNOWN",
    }


async def test_detail_returns_empty_mapping_and_unknown_without_monitoring_data(client, inventory, monitoring):
    prometheus, alertmanager = monitoring
    alertmanager.return_value = httpx.Response(503)
    response = await client.get(f"{ROOT}/{inventory['empty'].id}")
    assert response.status_code == 200, response.text
    payload = response.json()
    data = payload["data"]
    assert data["status"] == "UNKNOWN" and data["open_alert_count"] is None
    assert data["nodes"] == data["containers"] == data["alerts"] == []
    assert [warning["code"] for warning in payload["meta"]["warnings"]] == ["ALERTMANAGER_UNAVAILABLE"]
    prometheus.assert_not_awaited()


async def test_detail_documents_and_validates_service_id(client, inventory, monitoring):
    openapi = (await client.get(f"{settings.API_V1_STR}/openapi.json")).json()
    operation = openapi["paths"][f"{ROOT}/{{id}}"]["get"]
    assert operation["parameters"][0]["schema"]["format"] == "uuid"
    assert "404" in operation["responses"]

    for service_id in (uuid4(), inventory["deleted"].id):
        response = await client.get(f"{ROOT}/{service_id}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"
    invalid = await client.get(f"{ROOT}/invalid")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["details"][0]["field"] == "id"
    monitoring[0].assert_not_awaited()
    monitoring[1].assert_not_called()
