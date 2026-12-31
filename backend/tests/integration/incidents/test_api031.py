"""API-031 acceptance cases against FastAPI and the private PostgreSQL cluster."""
import asyncio
import json
from datetime import datetime
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import settings
from app.main import app
from app.models.incident import Incident, IncidentEvent
from app.models.infrastructure import Environment
from app.models.user import User

BASE = f"{settings.API_V1_STR}/incidents"
RESOLVE = {"status": "RESOLVED", "resolution_note": "Đã khôi phục dịch vụ."}
REOPEN = {"status": "INVESTIGATING"}
CLOSE = {"status": "CLOSED"}


async def create_incident(client, environment_id):
    response = await client.post(BASE, json={
        "title": "API-031 service down", "environment_id": str(environment_id), "severity": "WARNING",
    })
    assert response.status_code == 201, response.text
    return UUID(response.json()["data"]["id"])


async def snapshot(conn, key):
    # Read every column, including updated_at which is absent from IncidentDetail.
    row = (await conn.execute(select(Incident.__table__).where(Incident.id == key))).mappings().one_or_none()
    events = (await conn.execute(
        select(IncidentEvent.__table__).where(IncidentEvent.incident_id == key)
        .order_by(IncidentEvent.created_at, IncidentEvent.id)
    )).mappings()
    return {"incident": dict(row) if row else None, "events": [dict(event) for event in events]}


def check_detail(data, row):
    assert UUID(data["id"]) == row["id"]
    assert (UUID(data["assignee"]["id"]) if data["assignee"] else None) == row["assignee_id"]
    for field in ("status", "title", "severity", "description", "resolution_note"):
        assert data[field] == row[field]
    for field in ("started_at", "created_at", "acknowledged_at", "impact_stopped_at", "resolved_at", "closed_at"):
        assert (datetime.fromisoformat(data[field]) if data[field] else None) == row[field]
    for kpi, start, end in (("mtta_seconds", "created_at", "acknowledged_at"),
                            ("mttr_seconds", "started_at", "resolved_at")):
        assert data[kpi] == (int((row[end] - row[start]).total_seconds()) if row[end] else None)


def check_change(before, after, body, event_type, actor_id):
    old, new = before["incident"], after["incident"]
    assert after["events"][:-1] == before["events"]
    event = after["events"][-1]
    assert event["event_type"] == event_type and event["actor_id"] == actor_id
    assert new["updated_at"] >= old["updated_at"]
    expected = {**old, "updated_at": new["updated_at"]}
    if "status" in body:
        assert (event["from_status"], event["to_status"]) == (old["status"], body["status"])
        assert event["note"] == body.get("resolution_note")
        expected["status"] = body["status"]
        if old["status"] == "DETECTED":
            assert new["acknowledged_at"] is not None
            expected["acknowledged_at"] = new["acknowledged_at"]
        if body["status"] == "RESOLVED":
            assert new["resolved_at"] == new["acknowledged_at"]
            expected.update(resolved_at=new["resolved_at"], resolution_note=body["resolution_note"])
        elif body["status"] == "CLOSED":
            assert new["closed_at"] >= old["resolved_at"]
            expected["closed_at"] = new["closed_at"]
        elif event_type == "REOPENED":
            expected["resolved_at"] = None
    else:
        assert event["from_status"] is event["to_status"] is None
        if "assignee_id" in body:
            expected["assignee_id"] = UUID(body["assignee_id"])
            assert "assignee_id" in event["note"]
        else:
            assert event["note"] == body["comment"]
    assert new == expected


def record_evidence(record_property, before, after, responses):
    evidence = {
        "requests": [{"path": r.request.url.path, "body": json.loads(r.request.content),
                      "http": r.status_code, "response": r.json()} for r in responses],
        "before": before, "after": after,
    }
    record_property("api031", json.dumps(evidence, default=str, ensure_ascii=False))


@pytest.mark.parametrize("initial,body,http,expected", [
    pytest.param("DETECTED", {"assignee_id": None}, 200, "UPDATED", id="01-assign"),
    pytest.param("DETECTED", {"comment": "Đang kiểm tra."}, 200, "NOTE_ADDED", id="02-comment"),
    pytest.param("DETECTED", {"status": "ACKNOWLEDGED"}, 200, "STATUS_CHANGED", id="03-acknowledge"),
    pytest.param("DETECTED", RESOLVE, 200, "STATUS_CHANGED", id="04-direct-resolve"),
    pytest.param("RESOLVED", REOPEN, 200, "REOPENED", id="05-reopen"),
    pytest.param(None, REOPEN, 404, "NOT_FOUND", id="06-missing"),
    pytest.param("DETECTED", CLOSE, 409, "INVALID_STATE_TRANSITION", id="07-close-detected"),
    pytest.param("CLOSED", REOPEN, 409, "INVALID_STATE_TRANSITION", id="08-reopen-closed"),
    pytest.param("DETECTED", {"status": "RESOLVED"}, 422, "VALIDATION_ERROR", id="09-missing-note"),
    pytest.param("DETECTED", {"status": "UNKNOWN"}, 422, "VALIDATION_ERROR", id="10-invalid-enum"),
])
async def test_patch(client, connection, inventory, record_property, initial, body, http, expected):
    key = await create_incident(client, inventory.a.id) if initial else uuid4()
    url = f"{BASE}/{key}"
    if initial in ("RESOLVED", "CLOSED"):
        assert (await client.patch(url, json=RESOLVE)).status_code == 200
    if initial == "CLOSED":
        assert (await client.patch(url, json=CLOSE)).status_code == 200
    if "assignee_id" in body:
        body = {"assignee_id": str(inventory.owner.id)}

    before = await snapshot(connection, key)
    assert (before["incident"] or {}).get("status") == initial
    response = await client.patch(url, json=body)
    after = await snapshot(connection, key)
    record_evidence(record_property, before, after, [response])
    assert response.status_code == http, response.text
    if http == 200:
        data = response.json()["data"]
        assert data == (await client.get(url)).json()["data"]
        check_detail(data, after["incident"])
        check_change(before, after, body, expected, inventory.owner.id)
    else:
        assert response.json()["error"]["code"] == expected
        assert after == before


async def test_rollback_transition_event(client, connection, inventory, record_property):
    key = await create_incident(client, inventory.a.id)
    before = await snapshot(connection, key)
    # The test transaction owns this index. CREATED already occupies the key,
    # so the AFTER UPDATE trigger cannot insert STATUS_CHANGED for this incident.
    await connection.exec_driver_sql("""
        CREATE UNIQUE INDEX test_fail_transition ON incident_events (incident_id)
        WHERE event_type IN ('CREATED', 'STATUS_CHANGED')
    """)
    response = await client.patch(f"{BASE}/{key}", json={
        **RESOLVE, "title": "Changed title", "assignee_id": str(inventory.owner.id), "comment": "Rollback",
    })
    after = await snapshot(connection, key)
    record_evidence(record_property, before, after, [response])
    assert response.status_code == 409 and response.json()["error"]["code"] == "CONFLICT"
    assert after == before
    check_detail((await client.get(f"{BASE}/{key}")).json()["data"], before["incident"])


async def test_concurrent_close_reopen(setup_database, authorization, monkeypatch, record_property):
    engine = setup_database
    env = Environment(id=uuid4(), name="Race test", type="CLOUD")
    actor = User(id=uuid4(), username="operator", full_name="Operator", role="SERVICE_OWNER",
                 email="operator@example.test", password_hash="!")
    async with AsyncSession(engine, expire_on_commit=False) as db:
        db.add_all([env, actor])
        await db.commit()

    async def independent_session():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, independent_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                               headers=authorization(actor)) as client:
            key = await create_incident(client, env.id)
            url = f"{BASE}/{key}"
            assert (await client.patch(url, json=RESOLVE)).status_code == 200
            # Hold the row until both HTTP requests are blocked on PostgreSQL locks.
            async with asyncio.TaskGroup() as group:
                async with engine.begin() as gate:
                    await gate.execute(select(Incident.id).where(Incident.id == key).with_for_update())
                    before = await snapshot(gate, key)
                    assert before["incident"]["status"] == "RESOLVED"
                    tasks = [group.create_task(client.patch(url, json=body)) for body in (CLOSE, REOPEN)]
                    async with asyncio.timeout(10):
                        while await gate.scalar(text("""
                            SELECT count(DISTINCT pid) FROM pg_locks
                            WHERE NOT granted AND pid <> pg_backend_pid()
                              AND locktype IN ('transactionid', 'tuple')
                        """)) < 2:
                            await asyncio.sleep(0.01)
            responses = [task.result() for task in tasks]
            async with engine.connect() as conn:
                after = await snapshot(conn, key)
            record_evidence(record_property, before, after, responses)
            winner, loser = sorted(responses, key=lambda r: r.status_code)
            assert (winner.status_code, loser.status_code) == (200, 409)
            assert loser.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
            body = json.loads(winner.request.content)
            check_change(before, after, body, "REOPENED" if body == REOPEN else "STATUS_CHANGED", actor.id)
            check_detail(winner.json()["data"], after["incident"])
            assert (await client.get(url)).json()["data"] == winner.json()["data"]
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Incident).where(Incident.environment_id == env.id))
            await conn.execute(delete(Environment).where(Environment.id == env.id))
            await conn.execute(delete(User).where(User.id == actor.id))
