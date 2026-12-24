from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.api.dependencies import get_db
from app.api.v1.endpoints.alerts import router
from app.core.config import settings
from app.core.exceptions import ServiceUnavailableError, UpstreamError, UpstreamTimeoutError
from app.integrations.alertmanager.client import AlertGroup, AlertmanagerClient, OpenAlert
from app.main import app
from app.services import alert_mapping
from app.services.alert_inventory import AlertInventory

URL = f"{settings.API_V1_STR}/alerts"
GROUPS_URL = f"{URL}/groups"
HISTORY_URL = f"{URL}/history"
FINGERPRINT = "a1b2c3d4e5f67890"
DETAIL_URL = f"{URL}/{FINGERPRINT}"
NOW = datetime(2026, 12, 15, 3, tzinfo=UTC)
CLOUD, DC, NODE, SERVICE = (uuid4() for _ in range(4))


def alert(number, name, severity, minutes, node, summary, **status):
    return OpenAlert.model_validate({
        "fingerprint": f"{number:016x}",
        "labels": {"alertname": name, "severity": severity, "instance": f"{node}:9100", "node_id": node},
        "annotations": {"summary": summary},
        "status": status or {"state": "active"},
        "startsAt": NOW - timedelta(minutes=minutes) if minutes is not None else None,
        "updatedAt": NOW, "endsAt": NOW + timedelta(minutes=5),
    })


@pytest.fixture
def source(monkeypatch):
    get_alerts = AsyncMock(return_value=[
        alert(1, "DiskFull", "info", 1, "unknown", "Disk space low"),
        alert(2, "NodeDown", "critical", 40, "web-a", "Host offline"),
        alert(3, "HighCPU", "warning", 2, "web-a", "CPU spike", state="suppressed",
              inhibitedBy=["0000000000000002"]),
        alert(4, "NodeDown", "critical", 10, "db-b", "Database offline"),
        alert(5, "SlowAPI", "warning", 5, "web-c", "Probe slow", state="suppressed", silencedBy=["mute"]),
    ])
    monkeypatch.setattr(AlertmanagerClient, "get_alerts", get_alerts)
    return get_alerts


@pytest.fixture
def inventory(monkeypatch):
    links = {
        "web-a": AlertInventory(CLOUD, NODE, SERVICE),
        "web-c": AlertInventory(CLOUD, uuid4(), SERVICE),
        "db-b": AlertInventory(DC, uuid4(), None),
    }
    resolve = AsyncMock(side_effect=lambda db, labels: [
        links.get(row["node_id"], AlertInventory()) for row in labels
    ])
    monkeypatch.setattr(alert_mapping, "resolve_inventories", resolve)
    return resolve


@pytest.fixture
async def client(monkeypatch, db, source, inventory):
    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    db.execute.return_value = []
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as session:
        yield session


def numbers(response):
    assert response.status_code == 200, response.text
    return [int(item["fingerprint"], 16) for item in response.json()["data"]]


async def test_default_order_mapping_and_pagination(client, source, inventory, db):
    response = await client.get(URL)
    assert numbers(response) == [4, 2, 3, 5, 1]
    data, meta = response.json()["data"], response.json()["meta"]
    assert [row["severity"] for row in data] == ["CRITICAL", "CRITICAL", "WARNING", "WARNING", "INFO"]
    assert data[0]["starts_at"] > data[1]["starts_at"]
    assert data[1]["ends_at"] == "2026-12-15T03:05:00Z"
    assert data[1]["labels"]["node_id"] == "web-a" and data[1]["node_id"] == str(NODE)
    assert data[2]["inhibited_by"] == [data[1]["fingerprint"]]
    assert data[3]["state"] == "SUPPRESSED"
    assert all(data[4][key] is None for key in ("environment_id", "node_id", "service_id", "incident_id"))
    assert meta["request_id"] == response.headers["X-Request-ID"]
    assert meta["pagination"] == {"page": 1, "page_size": 20, "total_items": 5, "total_pages": 1}
    source.assert_awaited_once_with()
    inventory.assert_awaited_once_with(db, [item.labels for item in source.return_value])
    db.execute.assert_awaited_once()


@pytest.mark.parametrize("params,expected", [
    ({"severity": "CRITICAL"}, [4, 2]),
    ({"state": "FIRING"}, [4, 2, 1]),
    ({"include_inhibited": "false"}, [4, 2, 5, 1]),
    ({"state": "INHIBITED", "include_inhibited": "false"}, []),
    ({"environment_id": CLOUD}, [2, 3, 5]),
    ({"node_id": NODE}, [2, 3]),
    ({"service_id": SERVICE}, [2, 3, 5]),
    ({"alertname": "NodeDown"}, [4, 2]),
    ({"alertname": "Node"}, []),
    ({"environment_id": CLOUD, "severity": "CRITICAL,WARNING", "state": "FIRING,INHIBITED",
      "node_id": NODE, "service_id": SERVICE, "alertname": "HighCPU"}, [3]),
    ({"environment_id": DC, "service_id": SERVICE}, []),
    ({"q": "NodeDown"}, [4, 2]),
    ({"q": "  dEDowN  "}, [4, 2]),
    ({"q": "  HOST OFF  "}, [2]),
    ({"q": "Db-B:91"}, [4]),
    ({"q": "   "}, [4, 2, 3, 5, 1]),
    ({"sort": "severity,starts_at"}, [1, 5, 3, 2, 4]),
    ({"sort": "-alertname,starts_at"}, [5, 2, 4, 3, 1]),
])
async def test_filters_search_and_sort(client, params, expected):
    assert numbers(await client.get(URL, params=params)) == expected


@pytest.mark.parametrize("sort,expected", [
    ("starts_at", [2, 4, 5, 3, 1, 6]),
    ("-starts_at", [1, 3, 5, 4, 2, 6]),
    ("-severity,-starts_at", [4, 2, 3, 5, 1, 6]),
    ("severity,starts_at", [6, 1, 5, 3, 2, 4]),
])
async def test_missing_time_and_unknown_severity(client, source, sort, expected):
    source.return_value.insert(0, alert(6, "Custom", "custom", None, "unknown", "No time"))
    response = await client.get(URL, params={"sort": sort})
    assert numbers(response) == expected
    custom = response.json()["data"][expected.index(6)]
    assert custom["severity"] is None and custom["starts_at"] is None
    assert custom["labels"]["severity"] == "custom"


async def test_equal_keys_have_stable_pages(client, source):
    source.return_value.append(alert(6, "NodeDown", "critical", 10, "db-b", "Database offline"))
    params = {"page_size": 1}
    assert numbers(await client.get(URL, params=params)) == [4]
    source.return_value.reverse()
    assert numbers(await client.get(URL, params={**params, "page": 2})) == [6]


@pytest.mark.parametrize("page,expected", [(1, [4]), (2, [2]), (3, [])])
async def test_page_after_filter_and_search(client, source, page, expected):
    source.return_value.append(alert(6, "ProbeDown", "critical", 1, "web-c", "Probe offline",
                                     state="suppressed", silencedBy=["mute"]))
    response = await client.get(URL, params={"state": "FIRING", "q": "offline", "page_size": 1, "page": page})
    assert numbers(response) == expected
    assert response.json()["meta"]["pagination"] == {
        "page": page, "page_size": 1, "total_items": 2, "total_pages": 2,
    }


async def test_empty_alertmanager(client, source, db):
    source.return_value = []
    response = await client.get(URL)
    assert numbers(response) == []
    pagination = response.json()["meta"]["pagination"]
    assert pagination["total_items"] == pagination["total_pages"] == 0
    db.execute.assert_not_awaited()


@pytest.mark.parametrize("field,value", [
    ("sort", "-severity,instance"), ("state", "RESOLVED"), ("severity", "unknown"),
    ("node_id", "web-a"), ("page", "0"), ("page_size", "101"), ("include_inhibited", "maybe"),
])
async def test_invalid_query_never_calls_upstream(client, source, field, value):
    response = await client.get(URL, params={field: value})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and error["details"][0]["field"] == field
    source.assert_not_awaited()


@pytest.mark.parametrize("url", [URL, GROUPS_URL, DETAIL_URL])
@pytest.mark.parametrize("exception,status,code", [
    (UpstreamError(), 502, "UPSTREAM_ERROR"),
    (ServiceUnavailableError(code="ALERTMANAGER_UNAVAILABLE"), 503, "ALERTMANAGER_UNAVAILABLE"),
    (UpstreamTimeoutError(), 504, "UPSTREAM_TIMEOUT"),
])
async def test_upstream_errors(client, source, group_source, inventory, url, exception, status, code):
    fetch = group_source if url == GROUPS_URL else source
    fetch.side_effect = exception
    response = await client.get(url)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    inventory.assert_not_awaited()


@pytest.mark.parametrize("url", [URL, GROUPS_URL, f"{URL}/0000000000000002"])
async def test_database_outage_is_distinct_from_unmapped_alerts(client, group_source, inventory, url):
    inventory.side_effect = ConnectionRefusedError("private database details")
    response = await client.get(url)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "private database details" not in response.text


@pytest.mark.parametrize("url", [URL, GROUPS_URL, HISTORY_URL, DETAIL_URL])
async def test_auth_when_enabled(client, source, group_source, monkeypatch, url):
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    assert (await client.get(url)).status_code == 401
    source.assert_not_awaited()
    group_source.assert_not_awaited()


async def test_openapi_and_swagger(client):
    docs = await client.get("/docs")
    assert docs.status_code == 200 and app.openapi_url in docs.text
    schema = (await client.get(app.openapi_url)).json()
    operation = schema["paths"][URL]["get"]
    assert "API-021" in operation["summary"]
    assert {param["name"] for param in operation["parameters"]} == {
        "environment_id", "severity", "state", "node_id", "service_id", "alertname",
        "include_inhibited", "q", "sort", "page", "page_size",
    }
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert response["$ref"].endswith("/PaginatedResponse_AlertItem_")

    groups = schema["paths"][GROUPS_URL]["get"]
    assert "API-022" in groups["summary"]
    assert {param["name"] for param in groups["parameters"]} == {"environment_id", "severity", "state"}
    model = groups["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
    data = schema["components"]["schemas"][model]["properties"]["data"]
    assert data["type"] == "array" and data["items"]["$ref"].endswith("/AlertGroupItem")


@pytest.fixture
def group_source(monkeypatch):
    def group(name, environment, members):
        labels = {"alertname": name, "environment": environment}
        for item in members:
            item.labels["environment"] = environment
        return AlertGroup(labels=labels, receiver={"name": "ops"}, alerts=members)

    fetch = AsyncMock(return_value=[
        group("NodeDown", "cloud", [
            alert(1, "NodeDown", "critical", 10, "web-a", "Offline"),
            alert(2, "NodeDown", "warning", 5, "web-c", "Offline", state="suppressed",
                  inhibitedBy=["0000000000000001"]),
        ]),
        group("HighCPUUsage", "cloud", [
            alert(3, "HighCPUUsage", "critical", 2, "web-a", "CPU spike"),
            alert(4, "HighCPUUsage", "warning", 3, "web-c", "CPU high", state="suppressed", silencedBy=["mute"]),
            alert(5, "HighCPUUsage", "info", 1, "unknown", "No inventory"),
        ]),
        group("HighMemoryUsage", "dc", [alert(6, "HighMemoryUsage", "critical", 6, "db-b", "Memory high")]),
    ])
    monkeypatch.setattr(AlertmanagerClient, "get_alert_groups", fetch)
    return fetch


def assert_groups(response, expected):
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    assert "pagination" not in body["meta"]
    for group, ids in zip(body["data"], expected, strict=True):
        assert group["alert_count"] == len(group["alerts"]) == len(ids) > 0
        assert group["fingerprints"] == [f"{number:016x}" for number in ids]
        assert group["fingerprints"] == [item["fingerprint"] for item in group["alerts"]]
    return body["data"]


async def test_groups_preserve_members_and_batch_mapping(client, source, group_source, inventory, db):
    groups = assert_groups(await client.get(GROUPS_URL), [[1, 2], [3, 4, 5], [6]])
    group_source.assert_awaited_once_with()
    source.assert_not_awaited()
    members = [item for group in group_source.return_value for item in group.alerts]
    inventory.assert_awaited_once_with(db, [item.labels for item in members])
    db.execute.assert_awaited_once()
    assert [(g["labels"]["alertname"], g["labels"]["environment"], g["alert_count"]) for g in groups] == [
        ("NodeDown", "cloud", 2), ("HighCPUUsage", "cloud", 3), ("HighMemoryUsage", "dc", 1),
    ]
    inhibited = groups[0]["alerts"][1]
    assert inhibited["state"] == "INHIBITED" and inhibited["inhibited_by"] == ["0000000000000001"]
    unmapped = groups[1]["alerts"][2]
    assert all(unmapped[key] is None for key in ("environment_id", "node_id", "service_id", "incident_id"))
    # Compare every serialized field with API-021, including dates, annotations and inventory UUIDs.
    source.return_value = members
    flat = (await client.get(URL)).json()["data"]
    assert {item["fingerprint"]: item for g in groups for item in g["alerts"]} == {
        item["fingerprint"]: item for item in flat
    }


@pytest.mark.parametrize("params,expected", [
    ({"severity": "CRITICAL"}, [[1], [3], [6]]),
    ({"state": "FIRING"}, [[1], [3, 5], [6]]),
    ({"state": "INHIBITED"}, [[2]]),
    ({"environment_id": CLOUD}, [[1, 2], [3, 4]]),
    ({"environment_id": DC}, [[6]]),
    ({"environment_id": CLOUD, "severity": "WARNING", "state": "SUPPRESSED"}, [[4]]),
    ({"severity": "INFO,WARNING", "state": "FIRING,INHIBITED"}, [[2], [5]]),
    ({"environment_id": DC, "severity": "WARNING"}, []),
])
async def test_group_filters(client, group_source, params, expected):
    assert_groups(await client.get(GROUPS_URL, params=params), expected)


async def test_group_boundaries_and_receiver_are_preserved(client, group_source):
    labels = {"site": "lab", "cluster": "west"}
    a, b = group_source.return_value[0].alerts
    group_source.return_value = [
        AlertGroup(labels=labels, receiver={"name": receiver}, alerts=members)
        for receiver, members in [("ops", [a, b]), ("empty", []), ("backup", [a])]
    ]
    groups = assert_groups(await client.get(GROUPS_URL, params={"severity": "CRITICAL"}), [[1], [1]])
    assert [group["receiver"] for group in groups] == ["ops", "backup"]
    assert all(group["labels"] == labels for group in groups)


async def test_empty_groups(client, group_source, inventory):
    group_source.return_value = []
    assert_groups(await client.get(GROUPS_URL), [])
    inventory.assert_not_awaited()


@pytest.mark.parametrize("field,value", [
    ("severity", "HIGH"), ("state", "RESOLVED"), ("state", "UNKNOWN"), ("environment_id", "cloud"),
    ("include_inhibited", "false"), ("page", 1), ("node_id", NODE), ("sort", "severity"),
])
async def test_groups_reject_invalid_or_extra_params(client, group_source, field, value):
    response = await client.get(GROUPS_URL, params={field: value})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and error["details"][0]["field"] == field
    group_source.assert_not_awaited()


@pytest.mark.parametrize("fingerprint", [FINGERPRINT, FINGERPRINT.upper()])
async def test_detail_inhibited_with_all_links(client, source, inventory, db, fingerprint):
    item = OpenAlert.model_validate({
        "fingerprint": FINGERPRINT,
        "labels": {"alertname": "HighCPU", "node_id": "web-a", "instance": "web-a:9100", "severity": "warning"},
        "annotations": {"summary": "CPU spike", "description": "Above threshold", "runbook": "cpu"},
        "status": {"state": "suppressed", "inhibitedBy": ["0000000000000002"], "silencedBy": ["mute"]},
        "receivers": [{"name": "ops"}, {"name": "backup"}],
        "generatorURL": "http://prometheus/graph",
        "startsAt": "2026-12-15T09:57:00+07:00", "updatedAt": NOW, "endsAt": NOW + timedelta(minutes=5),
    })
    source.return_value = [OpenAlert(labels={}) for _ in range(25)] + [item]
    incident = uuid4()
    db.execute.return_value = [(CLOUD, FINGERPRINT, incident)]
    response = await client.get(f"{URL}/{fingerprint}")
    assert response.status_code == 200
    assert response.json()["meta"]["request_id"] == response.headers["X-Request-ID"]
    assert response.json()["data"] == {
        "fingerprint": FINGERPRINT, "alertname": "HighCPU", "severity": "WARNING", "state": "INHIBITED",
        "inhibited_by": ["0000000000000002"], "silenced_by": ["mute"], "receivers": ["ops", "backup"],
        "generator_url": "http://prometheus/graph", "labels": item.labels, "annotations": item.annotations,
        "instance": "web-a:9100", "summary": "CPU spike", "description": "Above threshold",
        "starts_at": "2026-12-15T02:57:00Z", "updated_at": "2026-12-15T03:00:00Z",
        "ends_at": "2026-12-15T03:05:00Z", "node_id": str(NODE), "service_id": str(SERVICE),
        "environment_id": str(CLOUD), "incident_id": str(incident),
    }
    source.assert_awaited_once_with()
    inventory.assert_awaited_once_with(db, [item.labels])
    db.execute.assert_awaited_once()


async def test_detail_from_list_preserves_fields_and_null_links(client):
    listing = await client.get(URL)
    assert listing.status_code == 200
    items = listing.json()["data"]
    assert len(items) == 5
    for item in items:
        response = await client.get(f"{URL}/{item['fingerprint']}")
        assert response.status_code == 200
        detail = response.json()["data"]
        assert {key: detail[key] for key in item} == item
        assert detail["incident_id"] is None
        if item["labels"]["node_id"] == "unknown":
            assert detail["environment_id"] is detail["node_id"] is detail["service_id"] is None


async def test_detail_selects_latest_match_case_insensitively(client, source):
    number = int(FINGERPRINT, 16)
    newer = alert(number, "NodeDown", "critical", 1, "web-a", "New")
    older = alert(number, "NodeDown", "critical", 5, "web-a", "Old")
    newer.fingerprint = FINGERPRINT.upper()
    source.return_value = [older, newer]
    response = await client.get(DETAIL_URL)
    assert response.status_code == 200 and response.json()["data"]["summary"] == "New"


async def test_detail_not_found(client, source, inventory):
    response = await client.get(f"{URL}/0000000000000000")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND" and "0000000000000000" in error["message"]
    assert error["request_id"] == response.headers["X-Request-ID"]
    source.assert_awaited_once_with()
    inventory.assert_not_awaited()


@pytest.mark.parametrize("invalid", [
    "abc123", FINGERPRINT + "1", "g1b2c3d4e5f67890", "!1b2c3d4e5f67890",
    "a1b2c3d4%20e5f6789", FINGERPRINT + "%0A",
])
async def test_invalid_fingerprint_rejected_before_fetch(client, source, inventory, invalid):
    response = await client.get(f"{URL}/{invalid}")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and error["details"][0]["field"] == "fingerprint"
    source.assert_not_awaited()
    inventory.assert_not_awaited()


@pytest.mark.parametrize("params", [
    {"environment_id": "local"}, {"node_id": "host"}, {"severity": "high"}, {"status": "INHIBITED"},
    {"fingerprint": "abc"}, {"from": "bad"}, {"from": "2026-12-23T02:00:00Z", "to": "2026-12-23T01:00:00Z"},
    {"sort": "-severity,alertname"}, {"page": 0}, {"page_size": 101}, {"state": "FIRING"},
])
async def test_invalid_history_filter_rejected_before_query(client, db, source, params):
    response = await client.get(HISTORY_URL, params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    db.scalar.assert_not_awaited()
    db.scalars.assert_not_awaited()
    source.assert_not_awaited()


async def test_history_database_failure(client, db, source):
    db.scalar.side_effect = OSError("private database details")
    response = await client.get(HISTORY_URL)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "private database details" not in response.text
    source.assert_not_awaited()


async def test_detail_route_after_static_paths_and_in_swagger(client, source, group_source, db):
    paths = [route.path for route in router.routes]
    for name in ("groups", "summary", "history"):
        assert paths.index(f"/alerts/{name}") < paths.index("/alerts/{fingerprint}")
    assert (await client.get(GROUPS_URL)).status_code == 200
    assert (await client.get(f"{URL}/summary")).status_code == 200
    db.scalar.return_value = 0
    history = await client.get(HISTORY_URL)
    assert history.status_code == 200
    assert history.json()["data"] == []
    assert history.json()["meta"]["pagination"]["total_pages"] == 0
    source.assert_awaited_once_with()
    group_source.assert_awaited_once_with()

    docs = await client.get("/docs")
    assert docs.status_code == 200 and app.openapi_url in docs.text
    schema = (await client.get(app.openapi_url)).json()
    history_operation = schema["paths"][HISTORY_URL]["get"]
    assert "API-025" in history_operation["summary"]
    assert {param["name"] for param in history_operation["parameters"]} == {
        "environment_id", "node_id", "severity", "status", "fingerprint", "from", "to",
        "q", "sort", "page", "page_size",
    }
    history_model = history_operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert history_model["$ref"].endswith("/PaginatedResponse_AlertHistoryItem_")
    operation = schema["paths"][URL + "/{fingerprint}"]["get"]
    assert "API-024" in operation["summary"]
    param, = operation["parameters"]
    assert param["in"] == "path" and param["required"] and param["name"] == "fingerprint"
    assert param["schema"]["minLength"] == param["schema"]["maxLength"] == 16
    assert "pattern" in param["schema"]
    assert {"200", "404", "422", "503", "504"} <= operation["responses"].keys()
    model = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert model["$ref"].endswith("/SingleResponse_AlertDetail_")
