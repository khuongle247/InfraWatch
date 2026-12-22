from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.exceptions import UpstreamError
from app.integrations.alertmanager.client import AlertStatus, OpenAlert
from app.schemas.alert import AlertItem, AlertListQuery, AlertListResponse, AlertSummaryResponse
from app.schemas.common import SingleResponse
from app.schemas.enums import AlertState, Severity
from app.services.alert_mapping import map_alerts, normalize_severity, normalize_state, summarize_alerts


def test_alert_list_query():
    defaults = AlertListQuery()
    assert (defaults.page, defaults.page_size, defaults.sort) == (1, 20, "-severity,-starts_at")
    assert defaults.include_inhibited is True
    query = AlertListQuery(
        environment_id=f"{uuid4()},{uuid4()}", node_id=str(uuid4()), service_id=str(uuid4()),
        severity="CRITICAL,WARNING", state="FIRING,INHIBITED,SUPPRESSED", include_inhibited="false",
        q="CPU", alertname="NodeDown,ContainerDown", sort="alertname,-starts_at",
    )
    assert query.include_inhibited is False


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page_size": 101}, {"state": "FIRING,RESOLVED"}, {"severity": "high"},
    {"environment_id": f"{uuid4()},bad"}, {"node_id": "cloud-instance-01"}, {"service_id": "api"},
    {"sort": "-severity,instance"}, {"unknown": "value"},
])
def test_invalid_query(params):
    with pytest.raises(ValidationError):
        AlertListQuery(**params)


@pytest.mark.parametrize("status,expected", [
    ({"state": "active"}, AlertState.FIRING),
    ({"state": "suppressed", "inhibitedBy": ["parent"], "silencedBy": ["mute"]}, AlertState.INHIBITED),
    ({"state": "active", "inhibitedBy": ["parent"]}, AlertState.INHIBITED),
    ({"state": "active", "silencedBy": ["mute"]}, AlertState.SUPPRESSED),
    ({"state": "suppressed"}, AlertState.SUPPRESSED),
    ({"state": "unprocessed"}, None),
])
def test_state_precedence(status, expected):
    assert normalize_state(AlertStatus.model_validate(status)) == expected


@pytest.mark.parametrize("severity", list(Severity))
def test_severity(severity):
    assert normalize_severity(severity.value.lower()) == severity


@pytest.mark.parametrize("invalid", [
    {"fingerprint": "invalid"}, {"updatedAt": None}, {"labels": {"alertname": ""}},
])
async def test_bad_alert_is_an_upstream_error(db, invalid):
    alert = OpenAlert.model_validate({
        "fingerprint": "0123456789abcdef", "labels": {"alertname": "CPU"},
        "startsAt": "2026-12-15T01:00:00Z", "updatedAt": "2026-12-15T01:01:00Z", **invalid,
    })
    with pytest.raises(UpstreamError):
        await map_alerts(db, [alert])
    db.execute.assert_not_awaited()


def test_summary_and_response_envelopes():
    env = uuid4()
    items = [
        AlertItem(
            fingerprint=f"{i:016x}", alertname="CPU", severity=severity, state=state,
            environment_id=environment_id, instance="host", summary="CPU", labels={}, annotations={},
            starts_at="2026-12-15T08:00:00+07:00", updated_at="2026-12-15T08:01:00+07:00",
        )
        for i, (state, severity, environment_id) in enumerate([
            ("FIRING", "CRITICAL", env), ("FIRING", "INFO", None),
            ("INHIBITED", "WARNING", env), ("SUPPRESSED", "CRITICAL", env),
        ])
    ]
    page = AlertListResponse(data=items, meta={
        "request_id": "test", "pagination": {"page": 1, "page_size": 20, "total_items": 4, "total_pages": 1},
    }).model_dump(mode="json")
    assert page["data"][0]["starts_at"] == "2026-12-15T01:00:00Z"
    assert page["data"][1]["environment_id"] is None
    result = SingleResponse[AlertSummaryResponse](
        data=summarize_alerts(items), meta={"request_id": "test"},
    ).model_dump(mode="json")["data"]
    assert result["total"] == 2
    assert result["by_severity"] == {"CRITICAL": 1, "WARNING": 0, "INFO": 1}
    assert {row["environment_id"]: row["total"] for row in result["by_environment"]} == {str(env): 1, None: 1}
    assert summarize_alerts(items, include_inhibited=True).total == 3
    assert summarize_alerts([]).total == 0
