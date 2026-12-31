"""Compare API-032 pages with the PostgreSQL timeline on the private test cluster."""
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.models.incident import Incident, IncidentEvent

BASE = f"{settings.API_V1_STR}/incidents"


async def create_incident(client, inventory):
    response = await client.post(BASE, json={
        "title": "API-032 service down", "environment_id": str(inventory.a.id), "severity": "CRITICAL",
    })
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


async def sql_timeline(connection, key):
    rows = await connection.execute(text("""
        SELECT id, incident_id::text, event_type, from_status, to_status, note, actor_id::text, created_at
        FROM incident_events WHERE incident_id = :key ORDER BY created_at ASC, id ASC
    """), {"key": UUID(key)})
    return [
        {**row, "created_at": row["created_at"].astimezone(UTC).isoformat().replace("+00:00", "Z")}
        for row in rows.mappings()
    ]


async def check_pages(client, connection, key, record_property):
    expected = await sql_timeline(connection, key)
    url = f"{BASE}/{key}/timeline"
    total_pages = (len(expected) + 1) // 2
    pages = []
    for page in range(1, total_pages + 2):
        response = await client.get(url, params={"page": page, "page_size": 2})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
        assert body["meta"]["pagination"] == {
            "page": page, "page_size": 2, "total_items": len(expected), "total_pages": total_pages,
        }
        assert body["data"] == expected[2 * (page - 1):2 * page]
        pages.append(body)

    events = [event for body in pages for event in body["data"]]
    assert len({event["id"] for event in events}) == len(expected)
    assert all(event["incident_id"] == key for event in events)
    assert events == expected == await sql_timeline(connection, key)
    record_property("api032", json.dumps({"path": url, "sql": expected, "pages": pages}, ensure_ascii=False))
    return events


@pytest.mark.parametrize("targets", [
    pytest.param(["ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "CLOSED"], id="full"),
    pytest.param(["RESOLVED", "CLOSED"], id="shortcut"),
    pytest.param(["RESOLVED", "INVESTIGATING", "RESOLVED", "CLOSED"], id="reopen"),
])
async def test_timeline_lifecycle(client, connection, inventory, targets, record_property):
    key = await create_incident(client, inventory)
    other = await create_incident(client, inventory)
    assert (await client.patch(f"{BASE}/{other}", json={"comment": "Other incident"})).status_code == 200
    url = f"{BASE}/{key}"
    previous = "DETECTED"
    expected = [("CREATED", None, previous, None)]
    before_reopen = None
    for index, target in enumerate(targets):
        payload = {"status": target}
        if target == "RESOLVED":
            payload["resolution_note"] = f"Recovery at step {index + 1}"
        reopening = previous == "RESOLVED" and target == "INVESTIGATING"
        if reopening:
            before_reopen = (await client.get(f"{url}/timeline")).json()["data"]
            assert before_reopen == await sql_timeline(connection, key)
        response = await client.patch(url, json=payload)
        assert response.status_code == 200, response.text
        event_type = "REOPENED" if reopening else "STATUS_CHANGED"
        expected.append((event_type, previous, target, payload.get("resolution_note")))
        previous = target

    events = await check_pages(client, connection, key, record_property)
    assert [(e["event_type"], e["from_status"], e["to_status"], e["note"]) for e in events] == expected
    assert all(e["actor_id"] == str(inventory.owner.id) for e in events)
    if before_reopen is not None:
        assert events[:len(before_reopen)] == before_reopen


async def test_timeline_combined_patch(client, connection, inventory, record_property):
    key = await create_incident(client, inventory)
    response = await client.patch(f"{BASE}/{key}", json={
        "status": "ACKNOWLEDGED", "assignee_id": str(inventory.viewer.id), "comment": "Đã tiếp nhận.",
    })
    assert response.status_code == 200, response.text
    events = await check_pages(client, connection, key, record_property)
    assert [e["event_type"] for e in events] == ["CREATED", "STATUS_CHANGED", "UPDATED", "NOTE_ADDED"]
    assert all(e["actor_id"] == str(inventory.owner.id) for e in events)
    assert events[-1]["note"] == "Đã tiếp nhận."


async def test_tied_timestamps(client, connection, inventory, record_property):
    key = await create_incident(client, inventory)
    stamp = datetime.now(UTC) + timedelta(seconds=1)
    # Physical insertion order differs from both id order and chronological order.
    await connection.execute(IncidentEvent.__table__.insert(), [
        {"id": 100000 + i, "incident_id": UUID(key), "event_type": "NOTE_ADDED", "note": f"Note {i}",
         "created_at": stamp + timedelta(seconds=1) if i == 1 else stamp}
        for i in (4, 1, 5, 2, 3)
    ])
    events = await check_pages(client, connection, key, record_property)
    assert [e["id"] for e in events[1:]] == [100002, 100003, 100004, 100005, 100001]
    assert len({e["created_at"] for e in events[1:5]}) == 1
    url = f"{BASE}/{key}/timeline"
    assert (await client.get(url)).json()["data"] == events
    assert (await client.get(url, params={"sort": "-created_at"})).json()["data"] == events[::-1]


async def test_empty_timeline_and_access(client, connection, inventory, authorization):
    key = uuid4()
    await connection.execute(Incident.__table__.insert().values(
        id=key, code="INC-EMPTY", environment_id=inventory.a.id, title="Imported incident",
        severity="WARNING", started_at=datetime.now(UTC),
    ))
    url = f"{BASE}/{key}/timeline"
    response = await client.get(url, headers=authorization(inventory.viewer))
    assert response.status_code == 200 and response.json()["data"] == []
    assert response.json()["meta"]["pagination"] == {
        "page": 1, "page_size": 20, "total_items": 0, "total_pages": 0,
    }
    assert (await client.get(url, headers={"Authorization": ""})).status_code == 401
    missing = await client.get(f"{BASE}/{uuid4()}/timeline")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"
    assert (await client.get(f"{BASE}/not-a-uuid/timeline")).status_code == 422
    for params in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"sort": "id"}, {"extra": "x"}):
        invalid = await client.get(url, params=params)
        assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "VALIDATION_ERROR"
