"""API-029 compared with independent PostgreSQL counts, API-027 and API-017."""
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text, update

from app.core.config import settings
from app.integrations.alertmanager.client import AlertmanagerClient
from app.models.incident import Incident
from app.models.infrastructure import Environment

BASE = f"{settings.API_V1_STR}/incidents"
SUMMARY = f"{BASE}/summary"
OVERVIEW = f"{settings.API_V1_STR}/monitoring/overview"
START = datetime(2026, 12, 1, tzinfo=UTC)
OPEN = ("DETECTED", "ACKNOWLEDGED", "INVESTIGATING")
STATUSES = (*OPEN, "RESOLVED", "CLOSED")
SEVERITIES = ("CRITICAL", "WARNING", "INFO")


@pytest.fixture
async def scopes(connection, inventory):
    ids = {"local": inventory.a.id, "cloud": inventory.b.id, "dc": uuid4()}
    for kind, name in (("local", "Local Server"), ("cloud", "Cloud Simulation")):
        await connection.execute(update(Environment).where(Environment.id == ids[kind]).values(name=name))
    await connection.execute(Environment.__table__.insert().values(
        id=ids["dc"], name="Data Center", type="ON_PREM", metadata={"dc": "DC-01"},
    ))
    rows = [
        ("local", "DETECTED", "CRITICAL"), ("local", "ACKNOWLEDGED", "WARNING"),
        ("local", "RESOLVED", "CRITICAL"), ("cloud", "INVESTIGATING", "INFO"),
        ("cloud", "RESOLVED", "WARNING"), ("cloud", "CLOSED", "INFO"),
        ("dc", "DETECTED", "CRITICAL"), ("dc", "INVESTIGATING", "WARNING"),
        ("dc", "INVESTIGATING", "CRITICAL"), ("dc", "CLOSED", "CRITICAL"),
    ]
    await connection.execute(Incident.__table__.insert(), [
        dict(code=f"INC-029-{i}", title=f"Incident {i}", status=status, severity=severity,
             environment_id=ids[scope], started_at=START - timedelta(days=1),
             created_at=START + timedelta(hours=i),
             resolution_note="Fixed" if status in ("RESOLVED", "CLOSED") else None)
        for i, (scope, status, severity) in enumerate(rows)
    ])
    return {scope: str(key) for scope, key in ids.items()}


async def sql_counts(connection, params):
    args = {
        "ids": [UUID(key) for key in params["environment_id"].split(",")] if "environment_id" in params else None,
        "start": datetime.fromisoformat(params["from"]) if "from" in params else None,
        "end": datetime.fromisoformat(params["to"]) if "to" in params else None,
    }
    groups = {}
    for field in ("status", "severity", "environment_id"):
        result = await connection.execute(text(f"""
            SELECT {field}, count(*) FROM incidents
            WHERE (CAST(:ids AS uuid[]) IS NULL OR environment_id = ANY(CAST(:ids AS uuid[])))
              AND (CAST(:start AS timestamptz) IS NULL OR created_at >= :start)
              AND (CAST(:end AS timestamptz) IS NULL OR created_at < :end)
            GROUP BY {field}
        """), args)
        groups[field] = {str(key): count for key, count in result}
    return groups


async def compare_summary(client, connection, params):
    response = await client.get(SUMMARY, params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    groups = await sql_counts(connection, params)
    total = sum(groups["environment_id"].values())
    assert body["data"] == {
        "total": total, "open": sum(groups["status"].get(s, 0) for s in OPEN),
        "by_status": {s: groups["status"].get(s, 0) for s in STATUSES},
        "by_severity": {s: groups["severity"].get(s, 0) for s in SEVERITIES},
    }
    listing = await client.get(BASE, params={**params, "page_size": 1})
    assert listing.status_code == 200, listing.text
    pagination = listing.json()["meta"]["pagination"]
    assert pagination["total_items"] == total
    return {"params": params, "sql": groups, "api029": body, "api027": pagination}


async def test_dashboard_scopes(client, connection, scopes, monkeypatch, record_property):
    monkeypatch.setattr(AlertmanagerClient, "get_alerts", AsyncMock(return_value=[]))
    evidence = {}
    for kind, total, opened in (("all", 10, 6), ("local", 3, 2), ("cloud", 3, 1), ("dc", 4, 3)):
        params = {} if kind == "all" else {"environment_id": scopes[kind]}
        result = await compare_summary(client, connection, params)
        summary = result["api029"]["data"]
        assert (summary["total"], summary["open"]) == (total, opened)
        overview = await client.get(OVERVIEW, params=params)
        assert overview.status_code == 200, overview.text
        assert overview.json()["data"]["incidents"] == {
            "open": opened, **{s.lower(): summary["by_status"][s] for s in OPEN},
        }
        evidence[kind] = {**result, "api017": overview.json()}
    record_property("api029", json.dumps(evidence, ensure_ascii=False))


@pytest.mark.parametrize("scope,start,end,total", [
    (None, "2026-12-01T08:00:00+07:00", "2026-12-01T04:00:00Z", 3),
    ("local", "2026-12-01T01:00:00Z", "2026-12-01T02:00:00Z", 1),
    ("cloud", "2026-12-01T06:00:00Z", None, 0),
    ("dc", "2026-12-01T08:00:00Z", None, 2),
    (None, None, "2026-12-01T01:00:00Z", 1),
    ("local,dc", None, None, 7),
])
async def test_filters(client, connection, scopes, scope, start, end, total, record_property):
    params = {}
    if scope:
        params["environment_id"] = ",".join(scopes[key] for key in scope.split(","))
    if start:
        params["from"] = start
    if end:
        params["to"] = end
    result = await compare_summary(client, connection, params)
    assert result["api029"]["data"]["total"] == total
    if scope == "local":
        # 01:00 ACKNOWLEDGED is included, 02:00 RESOLVED is excluded.
        assert result["sql"]["status"] == {"ACKNOWLEDGED": 1}
    record_property("api029", json.dumps(result, ensure_ascii=False))


async def test_empty_summary_and_permissions(client, connection, inventory, authorization, record_property):
    result = await compare_summary(client, connection, {})
    assert result["api029"]["data"]["total"] == 0
    record_property("api029", json.dumps(result, ensure_ascii=False))
    assert (await client.get(SUMMARY, headers=authorization(inventory.viewer))).status_code == 200
    assert (await client.get(SUMMARY, headers={"Authorization": ""})).status_code == 401


@pytest.mark.parametrize("params", [
    {"from": "2026-12-01T00:00:00Z", "to": "2026-12-01T07:00:00+07:00"},
    {"from": "2026-12-02T00:00:00Z", "to": "2026-12-01T00:00:00Z"},
    {"from": "2026-12-01T00:00:00"}, {"to": "invalid"}, {"environment_id": "bad-id"},
    {"page": 1}, {"status": "DETECTED"},
])
async def test_invalid_summary_query(client, params):
    response = await client.get(SUMMARY, params=params)
    assert response.status_code == 422 and response.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_summary_after_reopen(client, connection, inventory):
    created = await client.post(BASE, json={
        "environment_id": str(inventory.a.id), "title": "Service down", "severity": "CRITICAL",
    })
    url = f"{BASE}/{created.json()['data']['id']}"
    for payload, opened in [
        ({"status": "RESOLVED", "resolution_note": "Fixed service"}, 0),
        ({"status": "INVESTIGATING", "severity": "INFO", "comment": "Check again"}, 1),
    ]:
        assert (await client.patch(url, json=payload)).status_code == 200
        result = await compare_summary(client, connection, {})
        data = result["api029"]["data"]
        assert data["total"] == 1 and data["open"] == opened
        assert data["by_status"][payload["status"]] == 1
        assert data["by_severity"][payload.get("severity", "CRITICAL")] == 1
