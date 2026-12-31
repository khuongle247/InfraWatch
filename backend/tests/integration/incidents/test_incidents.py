"""FastAPI, authentication, webhook, Alembic and PostgreSQL on the private test cluster."""
import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import InvalidStateTransitionError
from app.models.alert import AlertHistory
from app.models.incident import Incident, IncidentAlert, IncidentEvent
from app.models.infrastructure import Environment
from app.schemas.incident import IncidentUpdateRequest
from app.services.incident_service import update_incident

BASE = f"{settings.API_V1_STR}/incidents"
WEBHOOK = f"{settings.API_V1_STR}/webhooks/alertmanager"
START = datetime(2026, 1, 1, 8, tzinfo=UTC)
FP = "a123456789abcdef"
SECOND = "b123456789abcdef"


@pytest.fixture
def payload(inventory):
    return {"title": "Service down", "environment_id": str(inventory.a.id), "severity": "CRITICAL"}


def alert(fp=FP, *, node="a1", start=START, end=None):
    return {
        "fingerprint": fp, "status": "resolved" if end else "firing",
        "startsAt": start.isoformat(), "endsAt": end.isoformat() if end else None,
        "labels": {"node_id": node, "alertname": "HighCPU", "instance": node, "severity": "critical"},
        "annotations": {"summary": "CPU high", "description": "Load > 90%"},
    }


@pytest.fixture
def deliver(client, monkeypatch):
    token = uuid4().hex
    monkeypatch.setattr(settings, "ALERTMANAGER_WEBHOOK_TOKEN", SecretStr(token))

    async def send(*alerts):
        response = await client.post(WEBHOOK, headers={"X-Webhook-Token": token}, json={"alerts": alerts})
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "accepted", "processed": len(alerts)}
    return send


async def counts(conn):
    return [await conn.scalar(select(func.count()).select_from(model))
            for model in (Incident, IncidentAlert, IncidentEvent)]


def success(response, status=200):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    return body["data"]


def error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert body["code"] == code and body["request_id"] == response.headers["X-Request-ID"]
    return body


async def test_webhook_create_list_detail_resolve(client, connection, inventory, payload, deliver):
    earlier = START - timedelta(minutes=5)
    await deliver(alert(), alert(SECOND, start=earlier))
    history = (await connection.execute(select(AlertHistory.__table__).order_by(AlertHistory.fingerprint))).all()
    assert [(h.fingerprint, h.status, h.environment_id) for h in history] == [
        (fp, "FIRING", inventory.a.id) for fp in (FP, SECOND)
    ]
    assert await counts(connection) == [0, 0, 0]
    payload.update(assignee_id=str(inventory.viewer.id), alert_fingerprints=[SECOND, FP.upper()])
    response = await client.post(BASE, json=payload)
    created = success(response, 201)
    key = UUID(created["id"])
    assert response.headers["Location"] == f"{BASE}/{key}"
    assert created["status"] == "DETECTED" and created["environment_id"] == payload["environment_id"]
    assert created["assignee"] == {"id": payload["assignee_id"], "full_name": inventory.viewer.full_name}
    assert created["created_by"] == str(inventory.owner.id)
    assert created["mtta_seconds"] is created["mttr_seconds"] is created["impact_stopped_at"] is None
    assert await counts(connection) == [1, 2, 1]
    row = (await connection.execute(select(Incident.__table__))).one()
    assert row.id == key and row.status == "DETECTED" and row.created_by == inventory.owner.id
    assert row.started_at == earlier == datetime.fromisoformat(created["started_at"])
    assert row.created_at == datetime.fromisoformat(created["created_at"]) and created["created_at"].endswith("Z")
    links = (await connection.execute(select(IncidentAlert.__table__).order_by(IncidentAlert.alert_fingerprint))).all()
    for link, h in zip(links, history, strict=True):
        assert link.incident_id == key and link.linked_by == inventory.owner.id
        assert (link.alert_fingerprint, link.alert_name, link.labels_snapshot) == (h.fingerprint, h.alertname, h.labels)
    event = (await connection.execute(select(IncidentEvent.__table__))).one()
    assert event.incident_id == key and event.actor_id == inventory.owner.id
    assert (event.event_type, event.from_status, event.to_status) == ("CREATED", None, "DETECTED")

    listing = await client.get(BASE, params={"environment_id": payload["environment_id"], "q": "DOWN"})
    item, = success(listing)
    assert (item["id"], item["code"], item["assignee"]) == (str(row.id), row.code, created["assignee"])
    detail = success(await client.get(f"{BASE}/{key}"))
    assert detail == created
    assert [a["fingerprint"] for a in detail["linked_alerts"]] == [FP, SECOND]
    await deliver(alert(end=START + timedelta(minutes=3)))
    assert success(await client.get(f"{BASE}/{key}"))["impact_stopped_at"] is None
    end = START + timedelta(minutes=10)
    await deliver(alert(SECOND, start=earlier, end=end))
    detail = success(await client.get(f"{BASE}/{key}"))
    assert {a["state"] for a in detail["linked_alerts"]} == {"RESOLVED"}
    assert datetime.fromisoformat(detail["impact_stopped_at"]) == end
    assert detail["status"] == "DETECTED" and await counts(connection) == [1, 2, 1]


async def test_manual_and_kpis(client, connection, payload):
    created = success(await client.post(BASE, json=payload), 201)
    assert created["started_at"] == created["created_at"]
    assert created["assignee"] is None and created["linked_alerts"] == []
    assert success(await client.get(f"{BASE}/{created['id']}")) == created
    t1 = datetime.fromisoformat(created["created_at"])
    await connection.execute(update(Incident).where(Incident.id == UUID(created["id"])).values(
        started_at=t1 - timedelta(seconds=120), acknowledged_at=t1 + timedelta(seconds=25),
        resolved_at=t1 + timedelta(seconds=300), status="RESOLVED", resolution_note="Repaired",
    ))
    detail = success(await client.get(f"{BASE}/{created['id']}"))
    assert (detail["mtta_seconds"], detail["mttr_seconds"]) == (25, 420)


async def test_resolved_before_create_and_recurrence(client, connection, payload, deliver):
    end = START + timedelta(minutes=1)
    await deliver(alert(end=end))
    assert await counts(connection) == [0, 0, 0]
    manual_time = START - timedelta(seconds=90)
    created = success(await client.post(BASE, json={
        **payload, "started_at": manual_time.isoformat(), "alert_fingerprints": [FP],
    }), 201)
    assert datetime.fromisoformat(created["started_at"]) == manual_time
    assert datetime.fromisoformat(created["impact_stopped_at"]) == end
    # The outer test transaction freezes PostgreSQL now(). Give the later delivery its own arrival time.
    await deliver(alert(start=end + timedelta(hours=1)))
    await connection.execute(update(AlertHistory).where(AlertHistory.starts_at > end).values(
        created_at=datetime.fromisoformat(created["created_at"]) + timedelta(seconds=1),
    ))
    assert success(await client.get(f"{BASE}/{created['id']}")) == created


async def test_list_filters_order_and_pagination(client, connection, inventory, payload):
    assert success(await client.get(BASE)) == []
    user = str(inventory.owner.id)
    records = []
    for changes in [
        {"title": "High CPU 90%", "assignee_id": user},
        {"description": "high cpu 900", "severity": "WARNING", "assignee_id": user},
        {"title": "High CPU 90%", "environment_id": str(inventory.b.id)},
        {"title": "Other host", "severity": "INFO"},
    ]:
        records.append(success(await client.post(BASE, json={**payload, **changes}), 201))
    ids = [r["id"] for r in records]
    expected = await connection.execute(select(Incident.id).order_by(Incident.created_at.desc(), Incident.id))
    assert [r["id"] for r in success(await client.get(BASE))] == [str(row.id) for row in expected]
    filters = {"environment_id": payload["environment_id"], "status": "RESOLVED,DETECTED",
               "assignee_id": user, "severity": "WARNING,CRITICAL", "q": "hIgH CpU", "sort": "-severity,created_at",
               "from": records[0]["created_at"], "to": records[2]["created_at"], "page_size": 1}
    for page in (1, 2, 3):
        response = await client.get(BASE, params={**filters, "page": page})
        expected_page = ids[page - 1:page] if page < 3 else []
        assert [r["id"] for r in success(response)] == expected_page
        assert response.json()["meta"]["pagination"] == {
            "page": page, "page_size": 1, "total_items": 2, "total_pages": 2,
        }
    for params, expected_ids in [
        ({"q": "90%", "sort": "created_at"}, [ids[0], ids[2]]),
        ({"to": records[1]["created_at"]}, ids[:1]),
        ({"status": "CLOSED"}, []),
        ({"severity": "INFO,WARNING", "sort": "severity"}, [ids[3], ids[1]]),
        ({"environment_id": str(inventory.b.id)}, [ids[2]]),
    ]:
        assert [r["id"] for r in success(await client.get(BASE, params=params))] == expected_ids


@pytest.mark.parametrize("field", ["environment_id", "assignee_id", "alert_fingerprints", "title", "severity"])
async def test_bad_payload(client, connection, payload, field):
    if field in {"title", "severity"}:
        del payload[field]
    else:
        payload[field] = [FP] if field == "alert_fingerprints" else str(uuid4())
    body = error(await client.post(BASE, json=payload), 422, "VALIDATION_ERROR")
    assert body["details"][0]["field"] == field
    assert await counts(connection) == [0, 0, 0]


async def test_mixed_scopes_and_duplicate(client, connection, payload, deliver):
    await deliver(alert(), alert(SECOND, node="b1"))
    for fp, status, code in [(SECOND, 422, "VALIDATION_ERROR"), (FP.upper(), 409, "CONFLICT")]:
        response = await client.post(BASE, json={**payload, "alert_fingerprints": [FP, fp]})
        detail, = error(response, status, code)["details"]
        assert detail["field"] == "alert_fingerprints" and fp.lower() in detail["issue"]
        assert await counts(connection) == [0, 0, 0]


async def test_recurring_fingerprint_uses_requested_scope(client, payload, deliver):
    await deliver(alert(), alert(node="b1", start=START + timedelta(hours=1)))
    result = success(await client.post(BASE, json={**payload, "alert_fingerprints": [FP]}), 201)
    linked, = result["linked_alerts"]
    assert linked["environment_id"] == payload["environment_id"] and linked["instance"] == "a1"
    assert datetime.fromisoformat(result["started_at"]) == START
    assert success(await client.get(f"{BASE}/{result['id']}")) == result


async def test_manual_without_auth(client, connection, payload, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    result = success(await client.post(BASE, headers={"Authorization": ""}, json=payload), 201)
    assert result["created_by"] is None
    assert (await connection.execute(select(IncidentEvent.actor_id))).scalar_one() is None
    success(await client.patch(f"{BASE}/{result['id']}", json={"status": "INVESTIGATING"}))
    assert (await connection.execute(select(IncidentEvent.actor_id))).scalars().all() == [None, None]


async def timeline(connection):
    return (await connection.execute(
        select(IncidentEvent.__table__).order_by(IncidentEvent.created_at, IncidentEvent.id)
    )).all()


async def test_patch_lifecycle(client, connection, payload, inventory, deliver):
    await deliver(alert())
    created = success(await client.post(BASE, json={**payload, "alert_fingerprints": [FP]}), 201)
    url = f"{BASE}/{created['id']}"
    ack = success(await client.patch(url, json={
        "status": "ACKNOWLEDGED", "assignee_id": str(inventory.viewer.id), "comment": "Đã tiếp nhận sự cố.",
    }))
    assert ack["assignee"]["id"] == str(inventory.viewer.id)
    assert ack["acknowledged_at"] and ack["mtta_seconds"] >= 0
    assert ack["mttr_seconds"] is None
    investigation = success(await client.patch(url, json={"status": "INVESTIGATING"}))
    assert investigation["acknowledged_at"] == ack["acknowledged_at"]
    stop = START + timedelta(minutes=10)
    await deliver(alert(end=stop))
    resolved = success(await client.patch(url, json={"status": "RESOLVED", "resolution_note": "  Fixed CPU  "}))
    assert resolved["linked_alerts"][0]["state"] == "RESOLVED"
    assert datetime.fromisoformat(resolved["impact_stopped_at"]) == stop
    assert resolved["mttr_seconds"] == int((datetime.fromisoformat(resolved["resolved_at"]) - START).total_seconds())
    before = await timeline(connection)
    reopened = success(await client.patch(url, json={"status": "INVESTIGATING", "comment": "Tái diễn."}))
    assert reopened["resolved_at"] is reopened["mttr_seconds"] is None
    for field in ("started_at", "created_at", "acknowledged_at", "impact_stopped_at", "mtta_seconds"):
        assert reopened[field] == resolved[field]
    error(await client.patch(url, json={"status": "RESOLVED"}), 422, "VALIDATION_ERROR")
    again = success(await client.patch(url, json={"status": "RESOLVED", "resolution_note": "Fixed again"}))
    assert datetime.fromisoformat(again["resolved_at"]) > datetime.fromisoformat(resolved["resolved_at"])
    assert again["mttr_seconds"] >= resolved["mttr_seconds"]
    closed = success(await client.patch(url, json={"status": "CLOSED"}))
    assert closed["closed_at"] and closed["resolved_at"] == again["resolved_at"]
    assert closed == success(await client.get(url))
    events = await timeline(connection)
    assert events[:len(before)] == before
    assert all(e.actor_id == inventory.owner.id for e in events)
    assert [e.event_type for e in events] == [
        "CREATED", "STATUS_CHANGED", "UPDATED", "NOTE_ADDED", "STATUS_CHANGED", "STATUS_CHANGED",
        "REOPENED", "NOTE_ADDED", "STATUS_CHANGED", "STATUS_CHANGED",
    ]
    assert (events[6].from_status, events[6].to_status) == ("RESOLVED", "INVESTIGATING")
    assert [events[i].note for i in (3, 5, 7, 8)] == ["Đã tiếp nhận sự cố.", "Fixed CPU", "Tái diễn.", "Fixed again"]


@pytest.mark.parametrize("first", [None, "ACKNOWLEDGED", "INVESTIGATING"])
async def test_patch_shortcuts(client, payload, first):
    created = success(await client.post(BASE, json={**payload, "started_at": START.isoformat()}), 201)
    url = f"{BASE}/{created['id']}"
    if first:
        acknowledged = success(await client.patch(url, json={"status": first}))["acknowledged_at"]
    result = success(await client.patch(url, json={
        "status": "RESOLVED", "resolution_note": "Recovered", "impact_stopped_at": "2026-01-01T15:05:00+07:00",
    }))
    assert result["acknowledged_at"] == (acknowledged if first else result["resolved_at"])
    assert result["impact_stopped_at"] == "2026-01-01T08:05:00Z"
    assert result["mtta_seconds"] is not None and result["mttr_seconds"] is not None


async def test_partial_patch_and_unassign(client, connection, payload, inventory):
    created = success(await client.post(BASE, json={
        **payload, "description": "Original", "assignee_id": str(inventory.owner.id),
    }), 201)
    url = f"{BASE}/{created['id']}"
    changes = {"title": "New title", "severity": "INFO", "description": None, "assignee_id": None}
    result = success(await client.patch(url, json=changes))
    assert result == {**created, "title": "New title", "severity": "INFO", "description": None, "assignee": None}
    assert success(await client.patch(url, json={"comment": "  Đang kiểm tra  "})) == result
    assert success(await client.patch(url, json=changes)) == result
    events = await timeline(connection)
    assert [e.event_type for e in events] == ["CREATED", "UPDATED", "NOTE_ADDED"]
    assert all(name in events[1].note for name in changes)
    assert events[2].note == "Đang kiểm tra"


async def test_patch_rejections(client, connection, inventory, payload, authorization):
    created = success(await client.post(BASE, json=payload), 201)
    url = f"{BASE}/{created['id']}"
    change = {"title": "New title", "comment": "Review"}
    error(await client.patch(f"{BASE}/{uuid4()}", json=change), 404, "NOT_FOUND")
    error(await client.patch(url, json=change, headers=authorization(inventory.viewer)), 403, "FORBIDDEN")
    error(await client.patch(url, json=change, headers={"Authorization": ""}), 401, "UNAUTHORIZED")
    for invalid in ({"assignee_id": inventory.missing}, {"status": "RESOLVED", "resolution_note": "  abcd "}):
        error(await client.patch(url, json={**change, **invalid}), 422, "VALIDATION_ERROR")
    for target in ("DETECTED", "CLOSED"):
        error(await client.patch(url, json={**change, "status": target}), 409, "INVALID_STATE_TRANSITION")
    assert success(await client.get(url)) == created
    assert await counts(connection) == [1, 0, 1]
    success(await client.patch(url, json={"status": "RESOLVED", "resolution_note": "fixed"}))
    closed = success(await client.patch(url, json={"status": "CLOSED"}))
    error(await client.patch(url, json={"status": "INVESTIGATING"}), 409, "INVALID_STATE_TRANSITION")
    assert success(await client.get(url)) == closed
    assert await counts(connection) == [1, 0, 3]


async def test_patch_rollback_after_transition(client, connection, payload):
    created = success(await client.post(BASE, json=payload), 201)
    url = f"{BASE}/{created['id']}"
    success(await client.patch(url, json={"comment": "First comment"}))
    before = await timeline(connection)
    await connection.exec_driver_sql("CREATE UNIQUE INDEX test_event_once ON incident_events (event_type)")
    # The trigger succeeds, then inserting a second NOTE_ADDED fails.
    response = await client.patch(url, json={"status": "ACKNOWLEDGED", "title": "Changed", "comment": "Second"})
    error(response, 409, "CONFLICT")
    assert success(await client.get(url)) == created
    assert await timeline(connection) == before


async def test_concurrent_acknowledgements(setup_database):
    # Separate connections need a committed row in the disposable cluster.
    engine = setup_database
    env_id, key = uuid4(), uuid4()
    async with engine.begin() as conn:
        await conn.execute(Environment.__table__.insert().values(id=env_id, name="Concurrent", type="CLOUD"))
        await conn.execute(Incident.__table__.insert().values(
            id=key, code="INC-LOCK", environment_id=env_id, title="CPU load", severity="WARNING", started_at=START,
        ))

    async def acknowledge():
        async with AsyncSession(engine) as session:
            try:
                result = await update_incident(session, key, IncidentUpdateRequest(status="ACKNOWLEDGED"), None)
                return result.status
            except InvalidStateTransitionError as exc:
                return exc.code

    try:
        outcomes = await asyncio.gather(acknowledge(), acknowledge())
        assert set(outcomes) == {"ACKNOWLEDGED", "INVALID_STATE_TRANSITION"}
        async with engine.connect() as conn:
            events = await conn.execute(select(IncidentEvent.event_type).where(IncidentEvent.incident_id == key))
            assert events.scalar_one() == "STATUS_CHANGED"
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Incident).where(Incident.id == key))
            await conn.execute(delete(Environment).where(Environment.id == env_id))


async def test_invalid_routes_and_filters(client):
    error(await client.get(f"{BASE}/bad-id"), 422, "VALIDATION_ERROR")
    error(await client.get(f"{BASE}/{uuid4()}"), 404, "NOT_FOUND")
    for params in ({"sort": "-title"}, {"status": "BAD"}, {"page_size": 101},
                   {"from": START.isoformat(), "to": START.isoformat()}):
        error(await client.get(BASE, params=params), 422, "VALIDATION_ERROR")


async def test_permissions(client, inventory, authorization, payload, connection):
    viewer = authorization(inventory.viewer)
    error(await client.post(BASE, json=payload, headers=viewer), 403, "FORBIDDEN")
    assert success(await client.get(BASE, headers=viewer)) == []
    error(await client.get(BASE, headers={"Authorization": ""}), 401, "UNAUTHORIZED")
    assert await counts(connection) == [0, 0, 0]


async def test_rollback_on_event_insert_failure(client, connection, payload, deliver):
    await deliver(alert())
    original = success(await client.post(BASE, json=payload), 201)
    # Force a real PostgreSQL error while inserting the second incident's CREATED event.
    # The test's outer transaction rolls back the index as well as the seed records.
    await connection.exec_driver_sql("CREATE UNIQUE INDEX test_one_event ON incident_events (event_type)")
    response = await client.post(BASE, json={**payload, "alert_fingerprints": [FP]})
    error(response, 409, "CONFLICT")
    assert await counts(connection) == [1, 0, 1]
    assert str(await connection.scalar(select(Incident.id))) == original["id"]
    assert await connection.scalar(select(AlertHistory.fingerprint)) == FP


async def test_database_rechecks_alert_scope(client, connection, payload, deliver):
    await deliver(alert())
    # Simulate a concurrent reassignment after validation, before the existing BR-009 trigger.
    await connection.exec_driver_sql("""
        CREATE FUNCTION test_change_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE alert_history SET environment_id = NULL WHERE fingerprint = NEW.alert_fingerprint;
            RETURN NEW;
        END
        $$
    """)
    await connection.exec_driver_sql("""
        CREATE TRIGGER before_scope_check BEFORE INSERT ON incident_alerts
        FOR EACH ROW EXECUTE FUNCTION test_change_scope()
    """)
    response = await client.post(BASE, json={**payload, "alert_fingerprints": [FP]})
    detail, = error(response, 422, "VALIDATION_ERROR")["details"]
    assert detail["field"] == "alert_fingerprints"
    assert await counts(connection) == [0, 0, 0]
    assert str(await connection.scalar(select(AlertHistory.environment_id))) == payload["environment_id"]
