from datetime import UTC, datetime

import httpx
import pytest

from app.core.config import settings
from app.core.exceptions import AppException, UpstreamError
from app.integrations.alertmanager.client import AlertmanagerClient

BASE_URL = "http://monitoring.test/alertmanager"
ALERT = {
    "labels": {"alertname": "NodeDown", "severity": "critical"},
    "annotations": {"summary": "Node unreachable"},
    "fingerprint": "0123456789abcdef",
    "startsAt": "2026-12-15T01:00:00Z",
    "receivers": [{"name": "ops"}],
    "status": {"state": "suppressed", "inhibitedBy": ["parent"], "silencedBy": []},
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "ALERTMANAGER_URL", BASE_URL + "/")
    monkeypatch.setattr(settings, "ALERTMANAGER_TIMEOUT", 2.5)
    return AlertmanagerClient()


async def test_get_alerts(client, respx_mock):
    route = respx_mock.get(f"{BASE_URL}/api/v2/alerts").respond(200, json=[ALERT])
    alert, = await client.get_alerts()
    assert route.calls.last.request.extensions["timeout"]["read"] == 2.5
    assert alert.labels == ALERT["labels"]
    assert alert.annotations == ALERT["annotations"]
    assert alert.fingerprint == ALERT["fingerprint"]
    assert alert.starts_at == datetime(2026, 12, 15, 1, tzinfo=UTC)
    assert alert.receivers[0].name == "ops"
    assert alert.status.inhibited_by == ["parent"]


async def test_get_alert_groups(client, respx_mock):
    route = respx_mock.get(f"{BASE_URL}/api/v2/alerts/groups").respond(200, json=[{
        "labels": {"alertname": "NodeDown"}, "receiver": {"name": "ops"}, "alerts": [ALERT],
    }])
    group, = await client.get_alert_groups()
    assert route.calls.last.request.extensions["timeout"]["connect"] == 2.5
    assert group.labels == {"alertname": "NodeDown"}
    assert group.receiver.name == "ops"
    assert group.alerts[0].status.state == "suppressed"


@pytest.fixture(params=[("alerts", "get_alerts"), ("alerts/groups", "get_alert_groups")])
def query(request, client, respx_mock):
    path, method = request.param
    return respx_mock.get(f"{BASE_URL}/api/v2/{path}"), getattr(client, method)


async def test_empty_list(query):
    route, fetch = query
    route.respond(200, json=[])
    assert await fetch() == []


@pytest.mark.parametrize("failure, status, code", [
    (400, 502, "UPSTREAM_ERROR"),
    (503, 502, "UPSTREAM_ERROR"),
    (httpx.ConnectError, 503, "ALERTMANAGER_UNAVAILABLE"),
    (httpx.ConnectTimeout, 504, "UPSTREAM_TIMEOUT"),
    (httpx.ReadTimeout, 504, "UPSTREAM_TIMEOUT"),
])
async def test_upstream_errors(query, failure, status, code):
    route, fetch = query
    if isinstance(failure, int):
        route.respond(failure, text="private details")
    else:
        route.mock(side_effect=failure("private details"))
    with pytest.raises(AppException) as error:
        await fetch()
    assert (error.value.status_code, error.value.code) == (status, code)
    assert "private details" not in error.value.message


@pytest.mark.parametrize("body", ["not JSON", "{}", "[{}]"])
async def test_invalid_response(query, body):
    route, fetch = query
    route.respond(200, text=body)
    with pytest.raises(UpstreamError) as error:
        await fetch()
    assert (error.value.status_code, error.value.code) == (502, "UPSTREAM_ERROR")
