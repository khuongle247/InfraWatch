"""API-033 HTTP and persistence checks against the private PostgreSQL cluster."""
import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import settings
from app.core.exceptions import AppValidationError, ResourceConflictError
from app.main import app
from app.models.alert import AlertHistory
from app.models.incident import Incident, IncidentAlert, IncidentEvent
from app.models.infrastructure import Environment
from app.schemas.common import ErrorResponse
from app.schemas.incident import IncidentDetailResponse, IncidentLinkAlertsRequest
from app.services.incident_service import link_alerts_to_incident

BASE = f"{settings.API_V1_STR}/incidents"
START = datetime(2026, 1, 1, tzinfo=UTC)
FIRST, SECOND, THIRD = "a" * 16, "b" * 16, "c" * 16


@pytest_asyncio.fixture
async def link_db(connection, inventory):
    async with AsyncSession(connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
        dc = Environment(name="DC", type="ON_PREM")
        db.add(dc)
        await db.commit()
        yield db, {"local": inventory.a.id, "cloud": inventory.b.id, "dc": dc.id}


def incident(environment_id):
    return Incident(
        id=uuid4(), code=uuid4().hex[:20], environment_id=environment_id,
        title="CPU high", severity="WARNING", started_at=START,
    )


def alert(environment_id, fingerprint):
    return AlertHistory(
        fingerprint=fingerprint, environment_id=environment_id, alertname="CPUHigh",
        severity="WARNING", status="FIRING", instance="host", summary="CPU high",
        labels={"instance": "host"}, starts_at=START,
    )


@pytest_asyncio.fixture
async def original(client, link_db, inventory):
    db, env = link_db
    db.add_all([alert(env["local"], fp) for fp in (FIRST, SECOND, THIRD)])
    await db.commit()
    created = await client.post(BASE, json={
        "title": "CPU high", "environment_id": str(env["local"]), "severity": "WARNING",
        "alert_fingerprints": [FIRST], "assignee_id": str(inventory.viewer.id),
    })
    assert created.status_code == 201, created.text
    return created.json()["data"]


async def post_alerts(client, original, fingerprints):
    request_id = str(uuid4())
    response = await client.post(
        f"{BASE}/{original['id']}/alerts", json={"alert_fingerprints": fingerprints},
        headers={"X-Request-ID": request_id},
    )
    assert response.status_code == 200, response.text
    body = IncidentDetailResponse.model_validate(response.json())
    assert body.meta.request_id == response.headers["X-Request-ID"] == request_id
    return response.json()["data"]


def check_error(response, status, code):
    assert response.status_code == status, response.text
    error = ErrorResponse.model_validate(response.json()).error
    assert error.code == code and error.message
    assert error.request_id == response.headers["X-Request-ID"]
    return error


@pytest.mark.parametrize("fingerprints", [
    pytest.param([SECOND], id="TC-01-single"),
    pytest.param([SECOND, THIRD], id="TC-02-multiple"),
])
async def test_post_alerts(client, original, fingerprints):
    data = await post_alerts(client, original, fingerprints)
    assert [a["fingerprint"] for a in data["linked_alerts"]] == [FIRST, *fingerprints]
    assert data == {**original, "linked_alerts": data["linked_alerts"]}


async def test_tc_14_timeline_after_link(client, original, inventory):
    await post_alerts(client, original, [SECOND, THIRD])
    response = await client.get(f"{BASE}/{original['id']}/timeline")
    assert response.status_code == 200, response.text
    created, *linked = response.json()["data"]
    assert created["event_type"] == "CREATED"
    for event, fp in zip(linked, [SECOND, THIRD], strict=True):
        assert event["event_type"] == "ALERT_LINKED"
        assert event["actor_id"] == str(inventory.owner.id)
        assert event["note"] == f"Linked alert CPUHigh ({fp})"
        assert event["from_status"] is event["to_status"] is None


async def test_tc_15_detail_after_link(client, original):
    data = await post_alerts(client, original, [SECOND, THIRD])
    response = await client.get(f"{BASE}/{original['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["data"] == data
    assert [a["fingerprint"] for a in data["linked_alerts"]] == [FIRST, SECOND, THIRD]
    assert data["linked_alerts"][0] == original["linked_alerts"][0]


@pytest.mark.parametrize("target,fingerprints,status,code", [
    pytest.param("missing", [FIRST], 404, "NOT_FOUND", id="TC-03-missing-incident"),
    pytest.param("closed", [FIRST], 409, "INVALID_STATE_TRANSITION", id="TC-04-closed"),
    pytest.param("linked", [FIRST.upper()], 409, "CONFLICT", id="TC-05-linked"),
    pytest.param("open", [THIRD], 422, "VALIDATION_ERROR", id="TC-06-missing-alert"),
    pytest.param("open", [SECOND], 422, "VALIDATION_ERROR", id="TC-07-other-environment"),
    pytest.param("open", [], 422, "VALIDATION_ERROR", id="TC-08-empty"),
    pytest.param("open", ["g" * 16], 422, "VALIDATION_ERROR", id="TC-09-format"),
    pytest.param("open", [FIRST, THIRD], 422, "VALIDATION_ERROR", id="TC-10-mixed-batch"),
    pytest.param("open", [FIRST, FIRST], 422, "VALIDATION_ERROR", id="TC-11-duplicate"),
    pytest.param("open", [FIRST, FIRST.upper()], 422, "VALIDATION_ERROR", id="TC-11-mixed-case"),
    pytest.param("open", [FIRST, SECOND, THIRD], 422, "VALIDATION_ERROR", id="all-invalid-references"),
    pytest.param("bad-id", [FIRST], 422, "VALIDATION_ERROR", id="invalid-uuid"),
])
async def test_post_rejected_without_changes(client, link_db, connection, target, fingerprints, status, code):
    db, env = link_db
    row = incident(env["local"])
    if target == "closed":
        row.status = "CLOSED"
    db.add_all([row, alert(env["local"], FIRST), alert(env["cloud"], SECOND)])
    await db.commit()
    key = {"missing": uuid4(), "bad-id": "invalid"}.get(target, row.id)
    url = f"{BASE}/{key}/alerts"
    if target == "linked":
        result = await client.post(url, json={"alert_fingerprints": [FIRST]})
        assert result.status_code == 200, result.text

    async def snapshot():
        return [(await connection.execute(select(model.__table__))).all()
                for model in (Incident, IncidentAlert, IncidentEvent)]

    before = await snapshot()
    response = await client.post(url, json={"alert_fingerprints": fingerprints})
    error = check_error(response, status, code)
    assert await snapshot() == before
    invalid = [fp for fp in fingerprints if fp in (SECOND, THIRD)]
    if invalid:
        for detail, fp in zip(error.details or [], invalid, strict=True):
            assert detail.field == "alert_fingerprints" and fp in detail.issue


async def test_post_requires_write_permission(client, link_db, inventory, authorization):
    db, env = link_db
    row = incident(env["local"])
    db.add_all([row, alert(env["local"], FIRST)])
    await db.commit()
    url = f"{BASE}/{row.id}/alerts"
    body = {"alert_fingerprints": [FIRST]}
    check_error(await client.post(url, json=body, headers={"Authorization": ""}), 401, "UNAUTHORIZED")
    check_error(await client.post(url, json=body, headers=authorization(inventory.viewer)), 403, "FORBIDDEN")
    assert await db.scalar(select(IncidentAlert.id)) is None
    assert await db.scalar(select(IncidentEvent.id)) is None


@pytest.mark.parametrize("source,target", [
    ("local", "local"), ("cloud", "cloud"), ("dc", "dc"),
    ("local", "cloud"), ("cloud", "dc"), ("local", "dc"),
])
async def test_link_environment_ids(link_db, inventory, source, target):
    db, env = link_db
    row = incident(env[source])
    key = row.id
    second = alert(env[target], SECOND)
    second.alertname = "HighNodeCPU"
    second.labels = {"instance": "host-2", "severity": "warning"}
    db.add_all([row, alert(env[source], FIRST), second])
    await db.commit()
    payload = IncidentLinkAlertsRequest(alert_fingerprints=[FIRST.upper(), SECOND])
    actor = inventory.owner.id
    if source != target:
        with pytest.raises(AppValidationError) as error:
            await link_alerts_to_incident(db, key, payload, actor)
        assert error.value.status_code == 422 and SECOND in error.value.details[0]["issue"]
        assert await db.scalar(select(IncidentAlert.id)) is None
        assert await db.scalar(select(IncidentEvent.id)) is None
        return

    before = datetime.now(UTC)
    result = await link_alerts_to_incident(db, key, payload, actor)
    after = datetime.now(UTC)
    assert result.status == await db.scalar(select(Incident.status).where(Incident.id == key)) == "DETECTED"
    assert [a.fingerprint for a in result.linked_alerts] == [FIRST, SECOND]
    assert all(a.environment_id == env[source] and a.state == "FIRING" for a in result.linked_alerts)
    links = (await db.scalars(select(IncidentAlert).order_by(IncidentAlert.alert_fingerprint))).all()
    events = (await db.scalars(select(IncidentEvent).order_by(IncidentEvent.id))).all()
    expected = [
        (FIRST, "CPUHigh", {"instance": "host"}),
        (SECOND, "HighNodeCPU", {"instance": "host-2", "severity": "warning"}),
    ]
    for link, event, (fp, name, labels) in zip(links, events, expected, strict=True):
        assert link.incident_id == event.incident_id == key
        assert (link.alert_fingerprint, link.alert_name, link.labels_snapshot) == (fp, name, labels)
        assert link.linked_by == event.actor_id == actor
        assert before <= link.linked_at == event.created_at <= after
        assert link.linked_at.utcoffset() == UTC.utcoffset(None)
        assert event.event_type == "ALERT_LINKED" and event.note == f"Linked alert {name} ({fp})"
        assert event.from_status is event.to_status is None


async def test_duplicate_is_scoped_to_incident_and_aborts_batch(link_db):
    db, env = link_db
    one, two = incident(env["local"]), incident(env["local"])
    key = one.id
    db.add_all([one, two, alert(env["local"], FIRST), alert(env["local"], SECOND)])
    await db.commit()
    single = IncidentLinkAlertsRequest(alert_fingerprints=[FIRST])
    await link_alerts_to_incident(db, key, single, None)
    await link_alerts_to_incident(db, two.id, single, None)

    batch = IncidentLinkAlertsRequest(alert_fingerprints=[SECOND, FIRST.upper()])
    with pytest.raises(ResourceConflictError) as error:
        await link_alerts_to_incident(db, key, batch, None)
    assert (error.value.status_code, error.value.code) == (409, "CONFLICT")
    assert FIRST in error.value.details[0]["issue"]
    assert (await db.scalars(select(IncidentAlert.alert_fingerprint))).all() == [FIRST, FIRST]
    assert len((await db.scalars(select(IncidentEvent.id))).all()) == 2


@pytest.mark.parametrize("index", [
    "CREATE UNIQUE INDEX test_one_link ON incident_alerts (incident_id)",
    "CREATE UNIQUE INDEX test_one_event ON incident_events (incident_id)",
], ids=["second-link", "TC-13-second-event"])
async def test_link_write_failure_rolls_back_entire_batch(client, link_db, connection, index):
    db, env = link_db
    row = incident(env["local"])
    row.status = "INVESTIGATING"
    db.add_all([row, alert(env["local"], FIRST), alert(env["local"], SECOND)])
    await db.commit()
    key = row.id
    state = select(Incident.status, Incident.updated_at).where(Incident.id == key)
    before = (await connection.execute(state)).one()
    # The temporary index makes PostgreSQL reject the second row of the batch.
    await connection.exec_driver_sql(index)
    response = await client.post(f"{BASE}/{key}/alerts", json={"alert_fingerprints": [FIRST, SECOND]})
    check_error(response, 409, "CONFLICT")
    assert (await connection.execute(state)).one() == before
    assert await connection.scalar(select(IncidentAlert.id)) is None
    assert await connection.scalar(select(IncidentEvent.id)) is None


async def test_tc_12_concurrent_post_creates_one_link_and_one_event(setup_database, monkeypatch):
    engine = setup_database
    env = Environment(id=uuid4(), name="Concurrent links", type="CLOUD")
    row = incident(env.id)
    row.status = "INVESTIGATING"
    async with AsyncSession(engine, expire_on_commit=False) as db:
        db.add(env)
        await db.flush()
        db.add_all([row, alert(env.id, FIRST)])
        await db.commit()

    async def independent_session():
        async with AsyncSession(engine) as db:
            yield db

    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    monkeypatch.setitem(app.dependency_overrides, get_db, independent_session)
    url = f"{BASE}/{row.id}/alerts"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Release the row only when both requests are waiting for PostgreSQL locks.
            async with asyncio.TaskGroup() as group:
                async with engine.begin() as gate:
                    await gate.execute(select(Incident.id).where(Incident.id == row.id).with_for_update())
                    tasks = [
                        group.create_task(client.post(url, json={"alert_fingerprints": [fp]}))
                        for fp in (FIRST, FIRST.upper())
                    ]
                    async with asyncio.timeout(10):
                        while await gate.scalar(text("""
                            SELECT count(DISTINCT pid) FROM pg_locks
                            WHERE NOT granted AND pid <> pg_backend_pid()
                              AND locktype IN ('transactionid', 'tuple')
                        """)) < 2:
                            await asyncio.sleep(0.01)
        winner, loser = sorted((task.result() for task in tasks), key=lambda r: r.status_code)
        assert winner.status_code == 200 and winner.json()["data"]["status"] == "INVESTIGATING"
        check_error(loser, 409, "CONFLICT")
        async with AsyncSession(engine) as db:
            assert await db.scalar(select(Incident.status).where(Incident.id == row.id)) == "INVESTIGATING"
            saved = (await db.scalars(select(IncidentAlert).where(IncidentAlert.incident_id == row.id))).one()
            event = (await db.scalars(select(IncidentEvent).where(IncidentEvent.incident_id == row.id))).one()
            assert saved.alert_fingerprint == FIRST and saved.linked_by is event.actor_id is None
            assert event.event_type == "ALERT_LINKED" and event.note == f"Linked alert CPUHigh ({FIRST})"
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Incident).where(Incident.id == row.id))
            await conn.execute(delete(AlertHistory).where(AlertHistory.environment_id == env.id))
            await conn.execute(delete(Environment).where(Environment.id == env.id))
