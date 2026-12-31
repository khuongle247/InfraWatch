from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    AppValidationError, ResourceConflictError, ResourceNotFoundError, ServiceUnavailableError,
)
from app.models.alert import AlertHistory
from app.models.incident import Incident, IncidentAlert
from app.models.user import User
from app.schemas.alert import AlertmanagerWebhookAlert
from app.schemas.incident import IncidentCreateRequest, IncidentListQuery, IncidentSummaryQuery, IncidentTimelineQuery
from app.services import alert_history_service as history
from app.services.alert_inventory import AlertInventory
from app.services.incident_service import (
    create_incident, get_incident_detail, get_incident_summary, get_incident_timeline, list_incidents,
)

NOW = datetime(2026, 12, 24, 8, tzinfo=UTC)


@pytest.fixture
def incident():
    return Incident(
        id=uuid4(), code="INC-2026-0042", title="CPU high", environment_id=uuid4(), severity="WARNING",
        status="DETECTED", started_at=NOW - timedelta(minutes=3), created_at=NOW, updated_at=NOW,
    )


@pytest.fixture
def alerts(incident):
    return [
        AlertHistory(
            fingerprint=c * 16, environment_id=incident.environment_id, alertname="CPUHigh", severity="WARNING",
            status="FIRING", instance="host", summary="CPU high", labels={"instance": "host"}, annotations={},
            starts_at=NOW - timedelta(minutes=i), created_at=NOW,
        )
        for i, c in enumerate("ab", 1)
    ]


@pytest.mark.parametrize("count,explicit", [(0, False), (0, True), (1, False), (2, False), (2, True)])
async def test_create(db, incident, alerts, count, explicit):
    selected = alerts[:count]
    actor_id = uuid4()
    owner = User(id=uuid4(), full_name="Operator")
    payload = IncidentCreateRequest(
        title=incident.title, severity=incident.severity, environment_id=incident.environment_id,
        started_at=incident.started_at if explicit else None, assignee_id=owner.id,
        alert_fingerprints=[a.fingerprint for a in selected],
    )
    db.scalars.side_effect = [Mock(all=Mock(return_value=[incident.environment_id])),
                              Mock(all=Mock(return_value=selected))]
    db.get.return_value = owner
    db.flush.side_effect = lambda: setattr(db.add.call_args.args[0], "id", uuid4())
    result = await create_incident(db, payload, actor_id)
    row = db.add.call_args.args[0]
    assert result.id == row.id and result.status == row.status == "DETECTED"
    assert result.assignee.id == row.assignee_id == owner.id
    assert result.created_by == row.created_by == actor_id
    expected_start = selected[-1].starts_at if selected else result.created_at
    assert result.started_at == (incident.started_at if explicit else expected_start)
    assert result.created_at.tzinfo is UTC
    assert [a.fingerprint for a in result.linked_alerts] == payload.alert_fingerprints
    for link, source in zip(row.linked_alerts, selected, strict=True):
        assert (link.alert_fingerprint, link.labels_snapshot, link.linked_by) == (
            source.fingerprint, source.labels, actor_id,
        )
    event, = row.events
    assert (event.event_type, event.actor_id, event.to_status) == ("CREATED", actor_id, "DETECTED")
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.mark.parametrize("stage,sqlstate,expected", [
    ("flush", "23505", ResourceConflictError), ("flush", "23503", AppValidationError),
    ("commit", None, ServiceUnavailableError), ("flush", "23514", IntegrityError),
])
async def test_transaction_rollback(db, incident, stage, sqlstate, expected):
    db.scalars.return_value.all.return_value = [incident.environment_id]
    db.flush.side_effect = lambda: setattr(db.add.call_args.args[0], "id", uuid4())
    driver = Exception("database failure")
    driver.sqlstate = sqlstate
    getattr(db, stage).side_effect = IntegrityError(None, None, driver) if sqlstate else OSError()
    payload = IncidentCreateRequest(title=incident.title, severity="INFO", environment_id=incident.environment_id)
    with pytest.raises(expected):
        await create_incident(db, payload, None)
    db.rollback.assert_awaited_once()
    if stage == "flush":
        db.commit.assert_not_awaited()


@pytest.mark.parametrize("field,value,sql", [
    ("environment_id", str(uuid4()), "incidents.environment_id IN"),
    ("assignee_id", str(uuid4()), "incidents.assignee_id IN"),
    ("severity", "CRITICAL,INFO", "incidents.severity IN"),
    ("status", "DETECTED,RESOLVED", "incidents.status IN"),
    ("from", NOW, "incidents.created_at >="), ("to", NOW, "incidents.created_at <"),
    ("q", "CPU%", "incidents.title ILIKE"),
])
async def test_list_filters_apply_to_count_and_rows(db, incident, field, value, sql):
    db.scalar.return_value = 7
    db.scalars.return_value.all.return_value = [incident]
    query = IncidentListQuery.model_validate({field: value, "page": 3, "page_size": 3})
    result = await list_incidents(db, query)
    assert result.items[0].id == incident.id
    assert (result.pagination.total_items, result.pagination.total_pages) == (7, 3)
    count, page = db.scalar.call_args.args[0], db.scalars.call_args.args[0]
    assert page.whereclause.compare(count.whereclause)
    statement = str(page.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert sql in statement and "LIMIT 3 OFFSET 6" in statement
    assert "ORDER BY incidents.created_at DESC, incidents.id ASC" in statement
    if field == "q":
        assert "incidents.description ILIKE" in statement and "ESCAPE" in statement


@pytest.mark.parametrize("sort,expected", [
    ("created_at", "created_at ASC"), ("-updated_at", "updated_at DESC"),
    ("severity", "severity DESC"), ("-severity,status", "severity ASC, incidents.status ASC"),
    ("-status", "status DESC"),
])
async def test_combined_list_query(db, incident, sort, expected):
    db.scalar.return_value = 1
    db.scalars.return_value.all.return_value = [incident]
    query = IncidentListQuery(environment_id=str(incident.environment_id), status="DETECTED", severity="WARNING",
                              q="cpu", sort=sort)
    await list_incidents(db, query)
    statement = db.scalars.call_args.args[0]
    assert len(statement.whereclause.clauses) == 4
    assert f"ORDER BY incidents.{expected}, incidents.id ASC" in str(statement)


@pytest.mark.parametrize("total", [0, 1])
async def test_empty_or_out_of_range(db, total):
    db.scalar.return_value = total
    result = await list_incidents(db, IncidentListQuery(page=2))
    assert result.items == [] and result.pagination.total_items == total
    db.scalars.assert_not_awaited()


async def test_summary_database_unavailable(db):
    db.execute.side_effect = OSError()
    with pytest.raises(ServiceUnavailableError) as error:
        await get_incident_summary(db, IncidentSummaryQuery())
    assert error.value.code == "DATABASE_UNAVAILABLE" and error.value.status_code == 503


@pytest.mark.parametrize("operation", ["scalar", "scalars"])
async def test_timeline_database_unavailable(db, operation):
    db.scalar.return_value = 1
    getattr(db, operation).side_effect = OSError()
    with pytest.raises(ServiceUnavailableError) as error:
        await get_incident_timeline(db, uuid4(), IncidentTimelineQuery())
    assert error.value.code == "DATABASE_UNAVAILABLE" and error.value.status_code == 503


async def test_detail_missing(db):
    db.scalar.return_value = None
    with pytest.raises(ResourceNotFoundError):
        await get_incident_detail(db, uuid4())
    db.execute.assert_not_awaited()


@pytest.mark.parametrize("ack,resolved", [(False, False), (True, False), (True, True)])
async def test_detail_kpis_and_nulls(db, incident, ack, resolved):
    if ack:
        incident.acknowledged_at = NOW + timedelta(seconds=40)
    if resolved:
        incident.resolved_at = NOW + timedelta(minutes=10)
    db.scalar.return_value = incident
    db.execute.return_value = []
    result = await get_incident_detail(db, incident.id)
    assert result.id == incident.id and result.assignee is None and not result.linked_alerts
    assert result.mtta_seconds == (40 if ack else None)
    assert result.mttr_seconds == (780 if resolved else None)


async def test_detail_includes_history_and_snapshots(db, incident, alerts):
    alerts[0].status = "RESOLVED"
    alerts[0].ends_at = NOW
    snapshot = IncidentAlert(alert_name="Old", alert_fingerprint="c" * 16, linked_at=NOW,
                             labels_snapshot={"instance": "old"})
    db.scalar.return_value = incident
    db.execute.return_value = [(Mock(), alerts[0]), (Mock(), alerts[1]), (snapshot, None)]
    result = await get_incident_detail(db, incident.id)
    assert [a.state for a in result.linked_alerts] == ["RESOLVED", "FIRING", None]
    assert result.linked_alerts[-1].instance == "old"
    assert all(a.incident_id == incident.id for a in result.linked_alerts)
    db.execute.assert_awaited_once()


@pytest.mark.parametrize("status", ["firing", "resolved"])
async def test_webhook_writes_only_history_without_incidents(db, monkeypatch, status):
    monkeypatch.setattr(history, "resolve_inventories", AsyncMock(return_value=[AlertInventory()]))
    db.scalars.return_value.all.return_value = []
    alert = AlertmanagerWebhookAlert.model_validate({
        "fingerprint": "a" * 16, "status": status, "startsAt": NOW.isoformat(),
        "endsAt": (NOW + timedelta(minutes=1)).isoformat() if status == "resolved" else None,
        "labels": {"alertname": "CPUHigh", "instance": "host", "severity": "warning"},
        "annotations": {"summary": "CPU high"},
    })
    assert await history.record_alerts(db, [alert]) == 1
    db.add.assert_not_called()
    db.add_all.assert_not_called()
    db.execute.assert_awaited_once()
    assert db.execute.call_args.args[0].table.name == "alert_history"
    db.commit.assert_awaited_once()
