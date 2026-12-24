from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.integrations.alertmanager.client import AlertmanagerClient, OpenAlert
from app.models.alert import AlertHistory
from app.models.incident import Incident, IncidentAlert
from app.models.infrastructure import Environment, Node, Service
from app.schemas.alert import AlertDetailResponse, AlertGroupsResponse, AlertmanagerWebhookAlert
from app.services.alert_history_service import record_alerts
from app.services.alert_mapping import map_alert_detail, map_alert_groups, map_alerts

NOW = datetime(2026, 12, 15, 1, tzinfo=UTC)
FP = "0123456789abcdef"
LABELS = {
    "alertname": "CloudSimulationServiceDown", "severity": "critical", "environment": "cloud",
    "node_id": "cloud-instance-01", "service_name": "cloud-demo-api", "instance": "http://cloud-instance-01:8001",
}
ALERT = {
    "fingerprint": FP, "labels": LABELS, "annotations": {"summary": "Probe failed", "description": "HTTP 503"},
    "status": {"state": "suppressed", "inhibitedBy": ["aaaabbbbccccdddd"], "silencedBy": ["mute"]},
    "startsAt": NOW.isoformat(), "updatedAt": (NOW + timedelta(minutes=1)).isoformat(),
    "receivers": [{"name": "ops"}], "generatorURL": "http://prometheus/graph",
}


@pytest.fixture
async def inventory(db_session):
    cloud = Environment(id=uuid4(), name="AWS Cloud", type="CLOUD")
    dc = Environment(id=uuid4(), name="HCM Core DC", type="ON_PREM")
    node = Node(node_id="cloud-instance-01", hostname="host", ip_address="10.0.0.1", environment=cloud)
    service = Service(name="cloud-demo-api", environment=cloud, nodes=[node])
    other = Service(name="cloud-demo-api", environment=dc)
    db_session.add_all([cloud, dc, node, service, other])
    await db_session.flush()
    return node, service, other


async def test_client_to_detail_and_group(client, db_session, inventory, respx_mock):
    node, service, other = inventory
    for index, env_id in enumerate([service.environment_id, other.environment_id]):
        db_session.add(AlertHistory(
            environment_id=env_id, fingerprint=FP, alertname=LABELS["alertname"],
            severity="CRITICAL", status="FIRING", instance=LABELS["instance"],
            summary="Probe failed", starts_at=NOW - timedelta(days=index),
        ))
    await db_session.flush()
    for index, (env_id, status) in enumerate([
        (service.environment_id, "DETECTED"), (service.environment_id, "INVESTIGATING"),
        (service.environment_id, "CLOSED"), (other.environment_id, "DETECTED"),
    ]):
        incident = Incident(
            id=uuid4(), code=f"INC-{index}", environment_id=env_id, status=status,
            title="Outage", severity="CRITICAL", started_at=NOW,
            linked_alerts=[IncidentAlert(
                alert_fingerprint=FP, alert_name=LABELS["alertname"], linked_at=NOW + timedelta(minutes=index),
            )],
        )
        if status == "INVESTIGATING":
            expected_id = incident.id
        db_session.add(incident)
    await db_session.flush()
    url = f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts"
    respx_mock.get(url).respond(200, json=[ALERT])
    group_labels = {"environment": "cloud", "node_id": node.node_id}
    respx_mock.get(f"{url}/groups").respond(200, json=[{
        "labels": group_labels, "receiver": {"name": "ops"}, "alerts": [ALERT],
    }])
    upstream = AlertmanagerClient()
    alert, = await upstream.get_alerts()
    detail = await map_alert_detail(db_session, alert)
    data = AlertDetailResponse(data=detail, meta={"request_id": "test"}).model_dump(mode="json")["data"]
    assert (data["node_id"], data["environment_id"]) == (str(node.id), str(node.environment_id))
    assert (data["service_id"], data["incident_id"]) == (str(service.id), str(expected_id))
    assert data["labels"] == LABELS and data["annotations"] == ALERT["annotations"]
    assert (data["severity"], data["state"]) == ("CRITICAL", "INHIBITED")
    assert data["inhibited_by"] == ["aaaabbbbccccdddd"] and data["silenced_by"] == ["mute"]
    assert data["receivers"] == ["ops"] and data["generator_url"] == ALERT["generatorURL"]
    response = await client.get(f"{settings.API_V1_STR}/alerts/{FP.upper()}")
    assert response.status_code == 200
    assert response.json()["data"] == data
    groups = await map_alert_groups(db_session, await upstream.get_alert_groups())
    group = AlertGroupsResponse(data=groups, meta={"request_id": "test"}).data[0]
    assert group.labels == group_labels and group.receiver == "ops"
    assert group.alerts[0].incident_id == expected_id


async def test_inventory_links_and_conflicts(db_session, inventory):
    node, service, other = inventory

    def alert(**labels):
        return OpenAlert.model_validate({
            **ALERT, "labels": {"alertname": "NodeDown", **labels}, "annotations": {}, "status": {"state": "active"},
        })

    linked, explicit, named, unknown, conflict, invalid = await map_alerts(db_session, [
        alert(node_id=node.node_id, environment="cloud"),
        alert(service_id=str(service.id)), alert(environment="dc", service_name=other.name),
        alert(node_id="missing", environment="missing", service_name=service.name),
        alert(node_id=node.node_id, service_id=str(other.id)), alert(service_id="bad", environment="cloud"),
    ])
    assert (linked.node_id, linked.environment_id, linked.service_id) == (node.id, node.environment_id, service.id)
    assert linked.instance == node.node_id and linked.summary == "NodeDown"
    assert explicit.service_id == service.id and explicit.node_id is None
    assert named.service_id == other.id and named.environment_id == other.environment_id
    for item in (unknown, conflict):
        assert item.environment_id is item.node_id is item.service_id is item.incident_id is None
    assert invalid.environment_id == service.environment_id and invalid.service_id is None

    second = Service(name="second", environment_id=node.environment_id, nodes=[node])
    db_session.add(second)
    await db_session.flush()
    ambiguous, = await map_alerts(db_session, [alert(node_id=node.node_id)])
    assert ambiguous.service_id is None and ambiguous.node_id == node.id
    node.deleted_at = service.deleted_at = NOW
    await db_session.flush()
    deleted, = await map_alerts(db_session, [alert(**LABELS)])
    assert deleted.node_id is deleted.service_id is None
    assert deleted.environment_id == node.environment_id


async def test_explicit_environment_must_agree_with_node(db_session, inventory):
    node, service, other = inventory
    alerts = [
        OpenAlert.model_validate({**ALERT, "labels": {**LABELS, "environment_id": str(env_id)}})
        for env_id in (service.environment_id, other.environment_id, uuid4())
    ]
    matched, conflict, unknown = await map_alerts(db_session, alerts)
    assert matched.node_id == node.id
    for item in (conflict, unknown):
        assert item.environment_id is item.node_id is item.service_id is None


async def test_webhook_resolves_the_same_service_by_name(db_session, inventory):
    node, service, _ = inventory
    alert = AlertmanagerWebhookAlert.model_validate({**ALERT, "status": "firing"})
    await record_alerts(db_session, [alert])
    row = await db_session.scalar(select(AlertHistory).where(AlertHistory.fingerprint == FP))
    assert row.environment_id == node.environment_id
    assert row.node_id == node.id and row.service_id == service.id
    assert row.severity.value == "CRITICAL" and row.summary == "Probe failed"
    assert row.labels == LABELS and row.annotations == ALERT["annotations"]


async def test_list_filters_mapped_uuids(client, inventory, respx_mock):
    node, service, other = inventory
    url = f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts"
    route = respx_mock.get(url).respond(200, json=[
        ALERT,
        {**ALERT, "fingerprint": "1111222233334444", "labels": {
            "alertname": LABELS["alertname"], "environment": "dc", "service_name": other.name,
            "severity": "critical", "instance": "dc-node-01",
        }},
    ])
    response = await client.get(f"{settings.API_V1_STR}/alerts", params={
        "environment_id": str(node.environment_id), "node_id": str(node.id), "service_id": str(service.id),
    })
    assert response.status_code == 200 and route.call_count == 1
    body = response.json()
    assert body["meta"]["pagination"]["total_items"] == 1
    item, = body["data"]
    assert item["fingerprint"] == FP and item["state"] == "INHIBITED"
    assert item["labels"]["node_id"] == node.node_id and item["node_id"] == str(node.id)
    assert item["service_id"] == str(service.id)


async def test_groups_filter_members_by_database_environment(client, inventory, respx_mock):
    node, service, other = inventory
    labels = {"alertname": LABELS["alertname"]}
    route = respx_mock.get(f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts/groups").respond(200, json=[{
        "labels": labels, "receiver": {"name": "ops"},
        "alerts": [
            {**ALERT, "fingerprint": "1111222233334444", "labels": {
                **labels, "environment": "dc", "service_name": other.name, "instance": "dc-node-01",
                "severity": "critical",
            }},
            ALERT,
        ],
    }])
    response = await client.get(f"{settings.API_V1_STR}/alerts/groups", params={
        "environment_id": str(node.environment_id), "severity": "CRITICAL", "state": "INHIBITED",
    })
    assert response.status_code == 200 and route.call_count == 1
    group, = response.json()["data"]
    assert group["labels"] == labels and group["receiver"] == "ops"
    assert group["alert_count"] == 1 and group["fingerprints"] == [FP]
    item, = group["alerts"]
    assert item["node_id"] == str(node.id) and item["service_id"] == str(service.id)
    assert item["environment_id"] == str(node.environment_id)


async def test_summary_uses_same_inventory_as_list(client, inventory, respx_mock):
    node, service, other = inventory
    upstream = f"{settings.ALERTMANAGER_URL.rstrip('/')}/api/v2/alerts"
    respx_mock.get(upstream).respond(200, json=[
        ALERT,
        {**ALERT, "fingerprint": "1111222233334444", "status": {"state": "active"},
         "labels": {"alertname": "NodeDown", "severity": "warning", "node_id": node.node_id}},
        {**ALERT, "fingerprint": "1111222233335555", "status": {"state": "active"},
         "labels": {"alertname": "ServiceDown", "severity": "critical", "service_id": str(other.id)}},
        {**ALERT, "fingerprint": "1111222233336666", "status": {"state": "active"},
         "labels": {"alertname": "UnknownHost", "severity": "info", "node_id": "missing"}},
    ])
    url = f"{settings.API_V1_STR}/alerts"
    response = await client.get(f"{url}/summary")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] == 3
    assert {row["environment_id"]: row["total"] for row in data["by_environment"]} == {
        str(service.environment_id): 1, str(other.environment_id): 1, None: 1,
    }
    params = {"environment_id": str(node.environment_id), "include_inhibited": True}
    listing = await client.get(url, params=params)
    scoped = await client.get(f"{url}/summary", params=params)
    assert listing.status_code == scoped.status_code == 200
    counts = scoped.json()["data"]
    assert counts["total"] == listing.json()["meta"]["pagination"]["total_items"] == 2
    assert counts["by_severity"] == {"CRITICAL": 1, "WARNING": 1, "INFO": 0}
