"""Exercise the service's own INSERT and SELECT statements without external services."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models.alert import AlertHistory
from app.models.enums import AlertStateEnum, SeverityEnum
from app.schemas.alert import AlertHistoryQuery, AlertmanagerWebhookAlert, AlertmanagerWebhookPayload
from app.services import alert_history_service as history
from app.services.alert_inventory import AlertInventory

FP = "a1b2c3d4e5f67890"
START = "2026-12-23T02:00:00Z"
END = "2026-12-23T02:15:00Z"


def alert(status="firing", *, fingerprint=FP, start=START, instance="host-a", severity="warning"):
    return AlertmanagerWebhookAlert.model_validate({
        "fingerprint": fingerprint, "status": status, "startsAt": start,
        "endsAt": END if status == "resolved" else "0001-01-01T00:00:00Z",
        "labels": {"alertname": "HighNodeCPU", "severity": severity, "instance": instance},
        "annotations": {"summary": f"CPU high on {instance}", "description": "CPU above 90%"},
    })


@pytest.fixture
def inventory():
    return AlertInventory(environment_id=uuid4(), node_id=uuid4(), service_id=uuid4())


@pytest.fixture
def store(db, monkeypatch, inventory):
    # SQLite runs the real conflict clauses. Only the storage types and external
    # lookups are substituted, so the fixture implements no state transitions.
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TABLE alert_history (
                id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, alertname TEXT, severity TEXT,
                status TEXT NOT NULL, environment_id TEXT, node_id TEXT, service_id TEXT,
                instance TEXT, summary TEXT, description TEXT, labels JSON, annotations JSON,
                starts_at DATETIME NOT NULL, ends_at DATETIME, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (fingerprint, starts_at)
            )
        """)

    async def resolve(_, labels):
        return [inventory if item["instance"] == "host-a" else AlertInventory() for item in labels]

    monkeypatch.setattr(history, "resolve_inventories", resolve)
    monkeypatch.setattr(history, "update_impact_stopped", AsyncMock())
    with Session(engine) as session:
        db.execute.side_effect = session.execute
        db.scalar.side_effect = session.scalar
        db.scalars.side_effect = session.scalars
        db.commit.side_effect = session.commit
        yield session
    engine.dispose()


def rows(store):
    return store.scalars(select(AlertHistory).order_by(AlertHistory.starts_at, AlertHistory.fingerprint)).all()


@pytest.mark.parametrize("status,action", [("firing", "NOTHING"), ("resolved", "UPDATE")])
def test_postgres_targets_the_occurrence_constraint(status, action, inventory):
    # SQLite accepts an unnamed conflict target. Verify the PostgreSQL target separately.
    statement = history._history_statement(alert(status), inventory)
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert f"ON CONFLICT ON CONSTRAINT uq_alert_history_occurrence DO {action}" in sql


async def test_new_firing_creates_one_open_occurrence(db, store, inventory):
    firing = alert()
    assert await history.record_alerts(db, [firing]) == 1
    row, = rows(store)
    assert row.status is AlertStateEnum.FIRING and row.ends_at is None
    assert row.fingerprint == FP and row.starts_at.replace(tzinfo=UTC) == firing.starts_at
    assert row.severity is SeverityEnum.WARNING and row.alertname == "HighNodeCPU"
    assert row.instance == "host-a" and row.summary == "CPU high on host-a"
    assert row.labels == firing.labels and row.annotations == firing.annotations
    assert (row.environment_id, row.node_id, row.service_id) == (
        inventory.environment_id, inventory.node_id, inventory.service_id,
    )
    db.commit.assert_awaited_once()
    history.update_impact_stopped.assert_not_awaited()


async def test_duplicate_firing_preserves_original_row(db, store):
    await history.record_alerts(db, [alert()])
    original_id = rows(store)[0].id
    await history.record_alerts(db, [alert()])
    row, = rows(store)
    assert row.id == original_id and row.status is AlertStateEnum.FIRING and row.ends_at is None


async def test_resolved_updates_existing_occurrence(db, store):
    await history.record_alerts(db, [alert()])
    original, = rows(store)
    identity = original.id, original.starts_at
    await history.record_alerts(db, [alert("resolved")])
    row, = rows(store)
    assert (row.id, row.starts_at) == identity
    assert row.status is AlertStateEnum.RESOLVED
    assert row.ends_at.replace(tzinfo=UTC) == datetime.fromisoformat(END)
    history.update_impact_stopped.assert_awaited_once_with(db, {FP})


@pytest.mark.parametrize("retry", ["resolved", "firing"], ids=["duplicate-resolution", "late-firing"])
async def test_retries_preserve_resolution(db, store, retry):
    await history.record_alerts(db, [alert(), alert("resolved")])
    original, = rows(store)
    identity = original.id, original.starts_at, original.ends_at
    assert original.ends_at is not None
    await history.record_alerts(db, [alert(retry)])
    row, = rows(store)
    assert (row.id, row.starts_at, row.ends_at) == identity
    assert row.status is AlertStateEnum.RESOLVED


async def test_new_start_creates_separate_occurrence(db, store):
    await history.record_alerts(db, [alert("resolved")])
    later = alert(start="2026-12-23T03:00:00Z")
    await history.record_alerts(db, [later])
    first, second = rows(store)
    assert first.fingerprint == second.fingerprint == FP and first.id != second.id
    assert first.starts_at < second.starts_at and first.status is AlertStateEnum.RESOLVED
    assert second.status is AlertStateEnum.FIRING and second.ends_at is None


async def test_multi_alert_webhook_keeps_each_mapping_and_commits_once(db, store, inventory):
    other = alert("resolved", fingerprint="0000000000000001", instance="unknown", severity="critical")
    payload = AlertmanagerWebhookPayload(alerts=[alert(), other])
    assert await history.record_alerts(db, payload.alerts) == 2
    resolved, firing = rows(store)
    assert (resolved.fingerprint, resolved.status, resolved.severity) == (
        other.fingerprint, AlertStateEnum.RESOLVED, SeverityEnum.CRITICAL,
    )
    assert resolved.node_id is None and resolved.summary == "CPU high on unknown"
    assert (firing.fingerprint, firing.status, firing.node_id) == (FP, AlertStateEnum.FIRING, inventory.node_id)
    history.update_impact_stopped.assert_awaited_once_with(db, {other.fingerprint})
    db.commit.assert_awaited_once()


async def test_unknown_node_keeps_alert_with_null_foreign_keys(db, store):
    await history.record_alerts(db, [alert(instance="unknown")])
    row, = rows(store)
    assert row.instance == "unknown" and row.status is AlertStateEnum.FIRING
    assert row.environment_id is row.node_id is row.service_id is None


async def test_history_filters_apply_before_pagination(db, store, inventory):
    await history.record_alerts(db, [
        alert("resolved"), alert("resolved", fingerprint="0000000000000002", severity="critical"),
        alert("resolved", fingerprint="0000000000000003", instance="unknown"),
        alert(start="2026-12-23T03:00:00Z"),
    ])
    query = AlertHistoryQuery(
        environment_id=str(inventory.environment_id), node_id=str(inventory.node_id),
        status="RESOLVED", severity="WARNING", q="highnodecpu", page_size=1,
    )
    page = await history.list_alert_history(db, query)
    item, = page.items
    assert item.fingerprint == FP and item.ends_at == datetime.fromisoformat(END)
    assert page.pagination.total_items == page.pagination.total_pages == 1
    empty = await history.list_alert_history(db, AlertHistoryQuery(q="no match"))
    assert empty.items == [] and empty.pagination.total_items == 0
