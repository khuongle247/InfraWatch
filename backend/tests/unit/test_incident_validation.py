from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.exceptions import AppValidationError, ResourceConflictError
from app.models.alert import AlertHistory
from app.schemas.incident import IncidentCreateRequest
from app.services.incident_validation import validate_alerts, validate_create


@pytest.mark.parametrize("field", ["environment_id", "assignee_id"])
async def test_missing_reference(db, field):
    payload = IncidentCreateRequest(
        title="Database down", severity="CRITICAL", environment_id=uuid4(), assignee_id=uuid4(),
    )
    db.scalars.return_value.all.return_value = [payload.environment_id] if field == "assignee_id" else []
    db.get.return_value = None
    with pytest.raises(AppValidationError) as error:
        await validate_create(db, payload)
    assert error.value.status_code == 422
    assert error.value.details[0]["field"] == field
    assert str(getattr(payload, field)) in error.value.details[0]["issue"]


async def test_manual_needs_no_alert_lookup(db):
    assert await validate_alerts(db, uuid4(), []) == []
    db.scalars.assert_not_awaited()


async def test_all_bad_fingerprints_identified(db):
    env = uuid4()
    valid, missing, foreign, unmapped = [c * 16 for c in "abcd"]
    db.scalars.return_value.all.return_value = [
        AlertHistory(fingerprint=valid, environment_id=env),
        AlertHistory(fingerprint=foreign, environment_id=uuid4()),
        AlertHistory(fingerprint=unmapped, environment_id=None),
    ]
    with pytest.raises(AppValidationError) as error:
        await validate_alerts(db, env, [valid, missing, foreign, unmapped])
    assert len(error.value.details) == 3
    for detail, key in zip(error.value.details, [missing, foreign, unmapped], strict=True):
        assert detail["field"] == "alert_fingerprints" and key in detail["issue"]
    db.scalars.assert_awaited_once()


@pytest.mark.parametrize("duplicate", ["a" * 16, "A" * 16])
async def test_duplicate_fingerprint(db, duplicate):
    with pytest.raises(ResourceConflictError) as error:
        await validate_alerts(db, uuid4(), ["a" * 16, duplicate])
    assert error.value.status_code == 409 and error.value.details[0]["field"] == "alert_fingerprints"
    db.scalars.assert_not_awaited()


async def test_fingerprint_case_and_order(db):
    env = uuid4()
    a, b = [AlertHistory(fingerprint=c * 16, environment_id=env) for c in "ab"]
    db.scalars.return_value = Mock(all=Mock(return_value=[b, a]))
    assert await validate_alerts(db, env, [a.fingerprint.upper(), b.fingerprint]) == [a, b]
