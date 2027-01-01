"""API-033 request validation and service transaction checks without PostgreSQL."""
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.exceptions import (
    AppValidationError, InvalidStateTransitionError, ResourceConflictError, ResourceNotFoundError,
    ServiceUnavailableError,
)
from app.models.alert import AlertHistory
from app.models.incident import Incident, IncidentAlert, IncidentEvent
from app.schemas.incident import IncidentLinkAlertsRequest
from app.services.incident_service import link_alerts_to_incident

NOW = datetime(2026, 12, 24, 8, tzinfo=UTC)
FP = "0123456789aBCdef"


@pytest.fixture
def incident():
    return Incident(
        id=uuid4(), environment_id=uuid4(), status="INVESTIGATING", updated_at=NOW,
        code="INC-033", title="CPU high", severity="WARNING", created_at=NOW, started_at=NOW,
    )


@pytest.fixture
def alerts(incident):
    return [
        AlertHistory(
            fingerprint=c * 16, environment_id=incident.environment_id, alertname="CPUHigh",
            labels={"instance": c}, status="FIRING", severity="WARNING", instance=c,
            summary="CPU high", annotations={}, starts_at=NOW, created_at=NOW,
        )
        for c in "ab"
    ]


@pytest.mark.parametrize("fingerprints", [[FP], ["a1b2c3d4e5f67890", "b2c3d4e5f6789012"]])
def test_link_alerts_preserves_fingerprints(fingerprints):
    request = IncidentLinkAlertsRequest(alert_fingerprints=fingerprints)
    assert request.alert_fingerprints == fingerprints


@pytest.mark.parametrize("body", [
    {}, {"alert_fingerprints": None}, {"alert_fingerprints": []}, {"alert_fingerprints": FP},
    {"alert_fingerprints": [FP[:-1]]}, {"alert_fingerprints": [FP + "0"]},
    {"alert_fingerprints": [FP, "g" * 16]}, {"alert_fingerprints": [1234567890123456]},
    {"alert_fingerprints": [FP, FP]}, {"alert_fingerprints": [FP, FP.upper()]},
    {"alert_fingerprints": [FP], "title": "CPU high"},
])
def test_invalid_link_alerts(body):
    with pytest.raises(ValidationError):
        IncidentLinkAlertsRequest.model_validate(body)


@pytest.mark.parametrize("missing,exception,status,code", [
    (True, ResourceNotFoundError, 404, "NOT_FOUND"),
    (False, InvalidStateTransitionError, 409, "INVALID_STATE_TRANSITION"),
])
async def test_link_checks_incident_before_alerts(db, incident, missing, exception, status, code):
    incident.status = "CLOSED"
    db.scalar.return_value = None if missing else incident
    payload = IncidentLinkAlertsRequest(alert_fingerprints=["a" * 16])
    with pytest.raises(exception) as error:
        await link_alerts_to_incident(db, incident.id, payload, None)
    assert (error.value.status_code, error.value.code) == (status, code)
    db.scalars.assert_not_awaited()
    db.add.assert_not_called()
    db.commit.assert_not_awaited()
    db.rollback.assert_awaited_once()


@pytest.mark.parametrize("duplicate", [False, True])
async def test_link_rejects_whole_batch_before_writing(db, incident, alerts, duplicate):
    db.scalar.return_value = incident
    first, second = [a.fingerprint for a in alerts]
    if duplicate:
        db.scalars.side_effect = [Mock(all=Mock(return_value=alerts)), Mock(all=Mock(return_value=[second]))]
        expected, status, code = ResourceConflictError, 409, "CONFLICT"
        invalid = [second]
    else:
        alerts[1].environment_id = uuid4()
        db.scalars.return_value.all.return_value = alerts
        expected, status, code = AppValidationError, 422, "VALIDATION_ERROR"
        invalid = [second, "c" * 16, "d" * 16]
    payload = IncidentLinkAlertsRequest(alert_fingerprints=[first, *invalid])
    with pytest.raises(expected) as error:
        await link_alerts_to_incident(db, incident.id, payload, None)
    assert (error.value.status_code, error.value.code) == (status, code)
    for fp, detail in zip(invalid, error.value.details, strict=True):
        assert detail["field"] == "alert_fingerprints" and fp in detail["issue"]
    assert incident.updated_at == NOW
    db.add.assert_not_called()
    db.add_all.assert_not_called()
    db.flush.assert_not_awaited()
    db.commit.assert_not_awaited()
    db.rollback.assert_awaited_once()


@pytest.mark.parametrize("count", [1, 2], ids=["TC-01", "TC-02"])
async def test_link_commits_links_and_events_together(db, incident, alerts, count):
    selected = alerts[:count]
    actor = uuid4()
    payload = IncidentLinkAlertsRequest(alert_fingerprints=[a.fingerprint for a in selected])
    db.scalar.return_value = incident
    db.scalars.side_effect = [Mock(all=Mock(return_value=selected)), Mock(all=Mock(return_value=[]))]
    db.execute.return_value = [(Mock(), a) for a in selected]

    result = await link_alerts_to_incident(db, incident.id, payload, actor)

    assert result.status == incident.status == "INVESTIGATING"
    assert [a.fingerprint for a in result.linked_alerts] == payload.alert_fingerprints
    writes = [call.args[0] for call in db.add.call_args_list]
    links = [row for row in writes if isinstance(row, IncidentAlert)]
    events = [row for row in writes if isinstance(row, IncidentEvent)]
    for link, event, alert in zip(links, events, selected, strict=True):
        assert link.incident_id == event.incident_id == incident.id
        assert link.linked_by == event.actor_id == actor
        assert link.linked_at == event.created_at
        assert link.labels_snapshot == alert.labels and link.labels_snapshot is not alert.labels
        assert link.alert_fingerprint == alert.fingerprint
        assert event.event_type == "ALERT_LINKED"
        assert event.note == f"Linked alert {alert.alertname} ({alert.fingerprint})"
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.mark.parametrize("stage", ["flush", "commit"])
async def test_link_rolls_back_on_database_failure(db, incident, alerts, stage):
    payload = IncidentLinkAlertsRequest(alert_fingerprints=[a.fingerprint for a in alerts])
    db.scalar.return_value = incident
    db.scalars.side_effect = [Mock(all=Mock(return_value=alerts)), Mock(all=Mock(return_value=[]))]
    db.execute.return_value = [(Mock(), a) for a in alerts]
    getattr(db, stage).side_effect = OSError("database unavailable")
    with pytest.raises(ServiceUnavailableError) as error:
        await link_alerts_to_incident(db, incident.id, payload, None)
    assert (error.value.status_code, error.value.code) == (503, "DATABASE_UNAVAILABLE")
    db.rollback.assert_awaited_once()
    if stage == "flush":
        db.commit.assert_not_awaited()
