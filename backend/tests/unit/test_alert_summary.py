from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.api.dependencies import get_db
from app.core.config import settings
from app.core.exceptions import ServiceUnavailableError, UpstreamError, UpstreamTimeoutError
from app.integrations.alertmanager.client import AlertmanagerClient, OpenAlert
from app.main import app
from app.services import alert_mapping
from app.services.alert_inventory import AlertInventory
from app.services.monitoring_overview import get_alert_summary

ALERTS = f"{settings.API_V1_STR}/alerts"
SUMMARY = f"{ALERTS}/summary"
ENVS = {name: uuid4() for name in ("cloud", "dc", "local")}
NOW = datetime(2026, 12, 15, 3, tzinfo=UTC)
ZERO = {"CRITICAL": 0, "WARNING": 0, "INFO": 0}


def alert(number, env="cloud", severity="critical", *, age=10, updated=0, **status):
    return OpenAlert.model_validate({
        "labels": {"alertname": "NodeDown", "environment": env, "severity": severity, "instance": "host"},
        "fingerprint": f"{number:016x}", "status": status or {"state": "active"},
        "startsAt": NOW - timedelta(minutes=age), "updatedAt": NOW - timedelta(minutes=updated),
    })


@pytest.fixture
def source(monkeypatch):
    alerts = []
    for env, counts in [("cloud", (2, 3, 1)), ("dc", (1, 2, 1))]:
        for severity, count in zip(("critical", "warning", "info"), counts, strict=True):
            for _ in range(count):
                alerts.append(alert(len(alerts), env, severity))
    alerts.append(alert(10, "dc", "warning", state="suppressed", inhibitedBy=["0000000000000001"]))
    fetch = AsyncMock(return_value=alerts)
    monkeypatch.setattr(AlertmanagerClient, "get_alerts", fetch)
    return fetch


@pytest.fixture
def inventory(monkeypatch):
    resolve = AsyncMock(side_effect=lambda db, labels: [
        AlertInventory(ENVS.get(row.get("environment"))) for row in labels
    ])
    monkeypatch.setattr(alert_mapping, "resolve_inventories", resolve)
    return resolve


@pytest.fixture
async def client(monkeypatch, db, source, inventory):
    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    db.execute.return_value = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as session:
        yield session


async def summary(client, **params):
    response = await client.get(SUMMARY, params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    assert "pagination" not in body["meta"]
    data = body["data"]
    rows = data["by_environment"]
    assert sum(row["total"] for row in rows) == data["total"] == sum(data["by_severity"].values())
    assert all(row["total"] == sum(row["by_severity"].values()) for row in rows)
    for severity in ZERO:
        assert sum(row["by_severity"][severity] for row in rows) == data["by_severity"][severity]
    return data


async def test_default_matrix(client, source, inventory, db):
    data = await summary(client)
    source.assert_awaited_once_with()
    inventory.assert_awaited_once_with(db, [item.labels for item in source.return_value])
    assert data["total"] == 10
    assert data["by_severity"] == {"CRITICAL": 3, "WARNING": 5, "INFO": 2}
    assert {row["environment_id"]: (row["total"], row["by_severity"]) for row in data["by_environment"]} == {
        str(ENVS["cloud"]): (6, {"CRITICAL": 2, "WARNING": 3, "INFO": 1}),
        str(ENVS["dc"]): (4, {"CRITICAL": 1, "WARNING": 2, "INFO": 1}),
    }


@pytest.mark.parametrize("env,include,expected", [
    (None, False, 10), (None, True, 11), ("dc", False, 4), ("dc", True, 5), ("cloud", True, 6),
])
async def test_matches_unpaginated_list_total(client, env, include, expected):
    scope = {"environment_id": ENVS[env]} if env else {}
    data = await summary(client, **scope, **({"include_inhibited": True} if include else {}))
    response = await client.get(ALERTS, params={**scope, **({} if include else {"include_inhibited": False})})
    assert response.status_code == 200
    assert data["total"] == response.json()["meta"]["pagination"]["total_items"] == expected
    if env:
        row, = data["by_environment"]
        assert row["environment_id"] == str(ENVS[env]) and row["by_severity"] == data["by_severity"]


async def test_matches_dashboard_firing_and_inhibited(client, source):
    source.return_value.append(alert(11, state="suppressed", silencedBy=["mute"]))
    overview = get_alert_summary(source.return_value, None)
    data = await summary(client)
    assert data["total"] == overview.firing
    assert data["by_severity"] == {
        "CRITICAL": overview.critical, "WARNING": overview.warning, "INFO": overview.info,
    }
    included = await summary(client, include_inhibited=True)
    assert included["total"] == overview.firing + overview.inhibited
    assert included["by_severity"]["WARNING"] == overview.warning + 1


@pytest.mark.parametrize("reverse", [False, True])
async def test_deduplicate_before_environment_and_inhibition_filters(client, source, reverse):
    duplicates = [
        alert(15, "cloud", "critical", age=50),
        alert(15, "local", "critical", age=30),
        alert(15, "dc", "warning", age=5, state="suppressed", inhibitedBy=["parent"]),
    ]
    source.return_value = duplicates[::-1] if reverse else duplicates
    assert (await summary(client))["total"] == 0
    assert (await summary(client, environment_id=ENVS["cloud"], include_inhibited=True))["total"] == 0
    data = await summary(client, include_inhibited=True)
    assert data["total"] == 1 and data["by_severity"] == {**ZERO, "WARNING": 1}
    assert data["by_environment"] == [{
        "environment_id": str(ENVS["dc"]), "total": 1, "by_severity": data["by_severity"],
    }]


async def test_duplicate_ties_and_empty_fingerprints(client, source):
    source.return_value = [
        alert(1, severity="critical", updated=5), alert(1, severity="warning"),
        alert(2, severity="info"), alert(2, severity="critical"),
        *[OpenAlert(labels={"severity": "info"}, fingerprint=fp) for fp in (None, None, "", "")],
    ]
    data = await summary(client)
    assert data["total"] == 6
    assert data["by_severity"] == {"CRITICAL": 1, "WARNING": 1, "INFO": 4}


async def test_same_time_and_severity_prefer_inhibition_regardless_of_order(client, source):
    source.return_value = [alert(15), alert(15, state="suppressed", inhibitedBy=["parent"])]
    source.return_value[0].fingerprint = "000000000000000F"
    for _ in range(2):
        assert (await summary(client))["total"] == 0
        assert (await summary(client, include_inhibited=True))["total"] == 1
        source.return_value.reverse()


async def test_all_pages_dynamic_environments_and_unmapped(client, source, inventory):
    source.return_value = [alert(i, ("local", "cloud", "dc", "unknown")[i % 4]) for i in range(120)]
    data = await summary(client)
    inventory.assert_awaited_once()
    assert data["total"] == 120
    assert {row["environment_id"]: row["total"] for row in data["by_environment"]} == {
        str(ENVS["local"]): 30, str(ENVS["cloud"]): 30, str(ENVS["dc"]): 30, None: 30,
    }


async def test_missing_or_custom_severity_keeps_totals_additive(client, source):
    source.return_value = [OpenAlert(labels={}), OpenAlert(labels={"severity": "custom"})]
    assert (await summary(client))["by_severity"] == {**ZERO, "INFO": 2}


async def test_empty_or_unmatched_summary(client, source):
    empty = {"total": 0, "by_severity": ZERO, "by_environment": []}
    assert await summary(client, environment_id=uuid4()) == empty
    source.return_value = []
    assert await summary(client) == empty


@pytest.mark.parametrize("params", [
    {"environment_id": "cloud"}, {"include_inhibited": "invalid"}, {"page": 1}, {"severity": "CRITICAL"},
])
async def test_validation_before_fetch(client, source, params):
    response = await client.get(SUMMARY, params=params)
    assert response.status_code == 422 and response.json()["error"]["code"] == "VALIDATION_ERROR"
    source.assert_not_awaited()


@pytest.mark.parametrize("exc,status,code", [
    (UpstreamError(), 502, "UPSTREAM_ERROR"),
    (ServiceUnavailableError(code="ALERTMANAGER_UNAVAILABLE"), 503, "ALERTMANAGER_UNAVAILABLE"),
    (UpstreamTimeoutError(), 504, "UPSTREAM_TIMEOUT"),
])
async def test_upstream_errors(client, source, inventory, exc, status, code):
    source.side_effect = exc
    response = await client.get(SUMMARY)
    assert response.status_code == status and response.json()["error"]["code"] == code
    inventory.assert_not_awaited()


async def test_database_outage(client, inventory):
    inventory.side_effect = ConnectionRefusedError("private details")
    response = await client.get(SUMMARY)
    assert response.status_code == 503 and response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "private details" not in response.text


async def test_auth_when_enabled(client, monkeypatch, source):
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    assert (await client.get(SUMMARY)).status_code == 401
    source.assert_not_awaited()


async def test_summary_in_swagger(client):
    docs = await client.get("/docs")
    assert docs.status_code == 200 and app.openapi_url in docs.text
    schema = (await client.get(app.openapi_url)).json()
    operation = schema["paths"][SUMMARY]["get"]
    assert "API-023" in operation["summary"]
    params = {param["name"]: param["schema"] for param in operation["parameters"]}
    assert set(params) == {"environment_id", "include_inhibited"}
    assert params["include_inhibited"]["default"] is False
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert response["$ref"].endswith("/SingleResponse_AlertSummaryResponse_")
