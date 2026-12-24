from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.api.dependencies import get_db
from app.api.v1.endpoints import webhooks
from app.core.config import settings
from app.main import app
from app.models.alert import AlertHistory
from app.models.enums import AlertStateEnum, SeverityEnum
from app.schemas.alert import (
    AlertHistoryItem, AlertHistoryQuery, AlertmanagerWebhookAlert, AlertmanagerWebhookPayload, WebhookResponse,
)

START = "2026-12-23T08:00:00+07:00"
FP = "0123456789aBCdef"
WEBHOOK_URL = f"{settings.API_V1_STR}/webhooks/alertmanager"
TOKEN = "test-webhook-secret"


@pytest.fixture
def alert():
    return {
        "fingerprint": FP, "status": "firing", "startsAt": START,
        "labels": {"alertname": "HighCPU", "instance": "host:9100", "severity": "warning", "node_id": "host"},
        "annotations": {"summary": "CPU above 90%", "description": "Check processes"},
    }


@pytest.mark.parametrize("severity", list(SeverityEnum))
def test_webhook_normalizes_severity_and_preserves_metadata(alert, severity):
    alert["labels"]["severity"] = severity.value.lower()
    alert["endsAt"] = "0001-01-01T00:00:00Z"
    payload = AlertmanagerWebhookPayload.model_validate({
        "version": "4", "receiver": "backend", "status": "firing", "groupLabels": {"job": "nodes"},
        "alerts": [alert, {**alert, "status": "resolved", "endsAt": "2026-12-23T01:00:00Z"}],
    })
    firing, resolved = payload.alerts
    assert firing.severity is severity
    assert firing.labels == alert["labels"] and firing.annotations == alert["annotations"]
    assert resolved.ends_at == resolved.starts_at
    assert payload.group_labels == {"job": "nodes"}
    assert WebhookResponse(processed=2).model_dump() == {"status": "accepted", "processed": 2}


@pytest.mark.parametrize("field,value", [
    ("fingerprint", "a" * 15), ("fingerprint", "a" * 17), ("fingerprint", "g" * 16),
    ("status", "FIRING"), ("status", "suppressed"),
    ("labels.severity", "high"), ("labels.alertname", "x" * 151), ("labels.instance", "x" * 256),
    ("labels.alertname", ""), ("labels.instance", "  "), ("annotations.summary", " \t"),
    ("startsAt", "2026-12-23"), ("startsAt", "2026-12-23T08:00:00"), ("startsAt", 1797987600),
    ("endsAt", "1797987600"), ("endsAt", "2026-02-30T00:00:00Z"), ("endsAt", "bad"),
])
def test_invalid_alert_identifies_field(alert, field, value):
    path = field.split(".")
    parent = alert if len(path) == 1 else alert[path[0]]
    parent[path[-1]] = value
    with pytest.raises(ValidationError) as error:
        AlertmanagerWebhookPayload(alerts=[alert])
    assert error.value.errors()[0]["loc"] == ("alerts", 0, *path)
    if field == "fingerprint":
        assert "16 ký tự hex" in error.value.errors()[0]["msg"]


@pytest.mark.parametrize("section,key", [
    ("labels", "alertname"), ("labels", "instance"), ("labels", "severity"), ("annotations", "summary"),
])
def test_required_webhook_fields(alert, section, key):
    del alert[section][key]
    with pytest.raises(ValidationError) as error:
        AlertmanagerWebhookAlert.model_validate(alert)
    assert error.value.errors()[0]["loc"] == (section, key)


@pytest.mark.parametrize("overrides", [{}, {"endsAt": None}, {"endsAt": "2026-12-23T00:59:59.999Z"}])
def test_resolved_requires_end_at_or_after_start(alert, overrides):
    with pytest.raises(ValidationError, match="endsAt.*startsAt"):
        AlertmanagerWebhookAlert.model_validate({**alert, "status": "resolved", **overrides})


def test_invalid_envelope_and_processed_count(alert):
    with pytest.raises(ValidationError):
        AlertmanagerWebhookPayload(alerts=[])
    with pytest.raises(ValidationError):
        AlertmanagerWebhookPayload(alerts=[alert], status="unknown")
    with pytest.raises(ValidationError):
        WebhookResponse(processed=-1)


@pytest.fixture
async def webhook_client(db, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "ALERTMANAGER_WEBHOOK_TOKEN", SecretStr(TOKEN))
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_webhook_accepts_shared_secret_without_user_jwt(webhook_client, alert, db, monkeypatch):
    record = AsyncMock(return_value=1)
    monkeypatch.setattr(webhooks, "record_alerts", record)
    response = await webhook_client.post(WEBHOOK_URL, headers={"X-Webhook-Token": TOKEN}, json={"alerts": [alert]})
    assert response.status_code == 200
    assert response.json() == {"status": "accepted", "processed": 1}
    record.assert_awaited_once_with(db, [AlertmanagerWebhookAlert.model_validate(alert)])


@pytest.mark.parametrize("headers", [
    {}, {"X-Webhook-Token": ""}, {"X-Webhook-Token": "wrong"},
    {"Authorization": f"Bearer {TOKEN}"}, {"Authorization": "Bearer user.jwt.token"},
    {"X-Webhook-Token": "wrong", "Authorization": f"Bearer {TOKEN}"},
])
async def test_webhook_requires_its_own_header(webhook_client, alert, db, headers):
    response = await webhook_client.post(WEBHOOK_URL, headers=headers, json={"alerts": [alert]})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    assert TOKEN not in response.text
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("secret", [None, SecretStr(""), SecretStr("   ")])
async def test_webhook_requires_configured_secret_even_without_user_auth(webhook_client, monkeypatch, alert, secret):
    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    monkeypatch.setattr(settings, "ALERTMANAGER_WEBHOOK_TOKEN", secret)
    response = await webhook_client.post(WEBHOOK_URL, headers={"X-Webhook-Token": TOKEN}, json={"alerts": [alert]})
    assert response.status_code == 401


def test_webhook_openapi_uses_only_shared_secret():
    schema = app.openapi()
    operation = schema["paths"][WEBHOOK_URL]["post"]
    assert operation["security"] == [{"AlertmanagerWebhookToken": []}]
    scheme = schema["components"]["securitySchemes"]["AlertmanagerWebhookToken"]
    assert (scheme["type"], scheme["in"], scheme["name"]) == ("apiKey", "header", "X-Webhook-Token")


async def test_webhook_rejects_entire_batch_before_writing(webhook_client, alert, db):
    response = await webhook_client.post(
        WEBHOOK_URL, headers={"X-Webhook-Token": TOKEN}, json={"alerts": [alert, {**alert, "annotations": {}}]},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    detail, = error["details"]
    assert detail["field"] == "alerts.1.annotations.summary" and detail["issue"]
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


def test_history_query_and_item():
    defaults = AlertHistoryQuery()
    assert (defaults.page, defaults.page_size, defaults.sort) == (1, 20, "-starts_at")
    query = AlertHistoryQuery.model_validate({
        "environment_id": f"{uuid4()},{uuid4()}", "node_id": str(uuid4()), "fingerprint": f"{FP},{'a' * 16}",
        "severity": "CRITICAL,WARNING", "status": "FIRING,RESOLVED", "q": "CPU",
        "from": START, "to": "2026-12-23T01:01:00Z", "sort": "severity,-ends_at",
    })
    assert query.from_time < query.to_time
    row = AlertHistory(
        id=uuid4(), fingerprint=FP, severity=SeverityEnum.WARNING, status=AlertStateEnum.RESOLVED,
        alertname="HighCPU", instance="host", summary="CPU high", labels={}, annotations={},
        starts_at=query.from_time, ends_at=query.to_time, created_at=query.to_time,
    )
    item = AlertHistoryItem.model_validate(row).model_dump(mode="json")
    assert item["starts_at"] == "2026-12-23T01:00:00Z"
    assert item["status"] == "RESOLVED" and item["severity"] == "WARNING"


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page_size": 101}, {"state": "FIRING"}, {"status": "FIRING,INHIBITED"},
    {"severity": "high"}, {"environment_id": "bad"}, {"node_id": "host"}, {"sort": "-alertname"},
    {"fingerprint": f"{FP},invalid"}, {"from": "invalid"}, {"from": START, "to": "2026-12-23T01:00:00Z"},
])
def test_invalid_history_query(params):
    with pytest.raises(ValidationError):
        AlertHistoryQuery.model_validate(params)
