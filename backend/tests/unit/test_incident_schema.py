from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.main import app
from app.schemas.common import PaginatedResponse, SingleResponse
from app.schemas.incident import (
    IncidentCreateRequest, IncidentDetail, IncidentDetailResponse, IncidentItem,
    IncidentListQuery, IncidentListResponse, IncidentUpdateRequest,
)

START = "2026-12-24T08:00:00+07:00"
END = "2026-12-24T01:05:00Z"
FP = "0123456789aBCdef"


@pytest.fixture
def payload():
    return {"title": "CPU high", "severity": "CRITICAL", "environment_id": str(uuid4())}


@pytest.mark.parametrize("length", [5, 255])
def test_create_manual_and_from_alerts(payload, length):
    payload["title"] = "x" * length
    manual = IncidentCreateRequest.model_validate(payload)
    assert manual.description is manual.started_at is manual.assignee_id is None
    assert manual.alert_fingerprints == []
    assigned = IncidentCreateRequest(
        **payload, description="Host down", assignee_id=uuid4(), started_at=START, alert_fingerprints=[FP],
    )
    assert assigned.started_at.tzinfo is not None
    assert assigned.alert_fingerprints == [FP]


@pytest.mark.parametrize("overrides", [
    {"title": "abcd"}, {"title": "x" * 256}, {"severity": "HIGH"}, {"environment_id": "host"},
    {"assignee_id": "user"}, {"started_at": "2026-12-24"}, {"started_at": 1234567890},
    {"alert_fingerprints": [FP, "g" * 16]}, {"alert_fingerprints": FP}, {"alerts": []},
])
def test_invalid_create(payload, overrides):
    with pytest.raises(ValidationError):
        IncidentCreateRequest.model_validate({**payload, **overrides})


@pytest.mark.parametrize("body", [
    {}, {"status": None}, {"status": "OPEN"}, {"title": None}, {"title": " test "},
    {"title": "a" * 256}, {"severity": None}, {"severity": "HIGH"}, {"assignee_id": "abc"},
    {"comment": "   "}, {"impact_stopped_at": "2026-12-24T08:00:00"}, {"started_at": START},
    {"created_at": END}, {"resolved_at": END}, {"actor_id": str(uuid4())},
    {"status": "RESOLVED"}, {"status": "RESOLVED", "resolution_note": None},
    {"status": "RESOLVED", "resolution_note": "  abcd\t ", "comment": "Đã xử lý"},
])
def test_invalid_patch(body):
    with pytest.raises(ValidationError):
        IncidentUpdateRequest.model_validate(body)


def test_patch_only_supplied_fields():
    patch = IncidentUpdateRequest(status="RESOLVED", resolution_note="  fixed  ", assignee_id=None)
    assert patch.model_dump(exclude_unset=True) == {
        "status": "RESOLVED", "resolution_note": "fixed", "assignee_id": None,
    }


def test_incident_filters_and_defaults():
    defaults = IncidentListQuery()
    assert (defaults.page, defaults.page_size, defaults.sort) == (1, 20, "-created_at")
    query = IncidentListQuery.model_validate({
        "status": "DETECTED,ACKNOWLEDGED", "severity": "CRITICAL,WARNING",
        "environment_id": f"{uuid4()},{uuid4()}", "assignee_id": str(uuid4()),
        "from": START, "to": END, "q": "CPU", "sort": "-severity,status,updated_at", "page_size": 100,
    })
    assert query.from_time < query.to_time
    assert query.q == "CPU"


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page_size": 0}, {"page_size": 101}, {"status": "DETECTED,OPEN"},
    {"severity": "WARNING,HIGH"}, {"assignee_id": "bad"}, {"environment_id": f"{uuid4()},bad"},
    {"sort": "severity,-title"}, {"state": "DETECTED"}, {"from": "2026-12-24T08:00:00"},
    {"from": START, "to": "2026-12-24T01:00:00Z"}, {"from": END, "to": START},
])
def test_invalid_query(params):
    with pytest.raises(ValidationError):
        IncidentListQuery.model_validate(params)


def test_incident_responses(payload):
    summary = {
        **payload, "id": uuid4(), "code": "INC-2026-0042", "description": None, "status": "DETECTED",
        "assignee": {"id": uuid4(), "full_name": "An"}, "started_at": START, "created_at": END,
    }
    item = IncidentItem(**summary, updated_at=END)
    assert item.model_dump(mode="json")["started_at"] == "2026-12-24T01:00:00Z"
    detail = IncidentDetail(
        **summary, resolution_note=None, acknowledged_at=None, impact_stopped_at=None,
        resolved_at=None, closed_at=None, mtta_seconds=None, mttr_seconds=None, linked_alerts=[],
    )
    assert detail.assignee.full_name == "An"
    assert IncidentListResponse is PaginatedResponse[IncidentItem]
    assert IncidentDetailResponse is SingleResponse[IncidentDetail]


async def test_swagger_incident_schemas():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        docs = await client.get("/docs")
        assert docs.status_code == 200 and app.openapi_url in docs.text
        response = await client.get(app.openapi_url)
    assert response.status_code == 200
    schemas = response.json()["components"]["schemas"]
    summary = response.json()["paths"]["/api/v1/incidents/summary"]["get"]
    assert {p["name"] for p in summary["parameters"]} == {"environment_id", "from", "to"}
    assert {"200", "401", "422", "503"} <= summary["responses"].keys()
    assert summary["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/SingleResponse_IncidentSummaryResponse_"
    )
    assert set(schemas["IncidentSummaryResponse"]["required"]) == {"total", "open", "by_status", "by_severity"}
    timeline = response.json()["paths"]["/api/v1/incidents/{id}/timeline"]["get"]
    assert {p["name"] for p in timeline["parameters"]} == {"id", "page", "page_size", "sort"}
    assert {"200", "401", "404", "422", "503"} <= timeline["responses"].keys()
    timeline_schema = timeline["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert timeline_schema.endswith("/PaginatedResponse_IncidentTimelineItem_")
    assert set(schemas["IncidentTimelineItem"]["properties"]) == {
        "id", "incident_id", "event_type", "from_status", "to_status", "note", "actor_id", "created_at",
    }
    link = response.json()["paths"]["/api/v1/incidents/{id}/alerts"]["post"]
    assert link["summary"] == "API-033 · Liên kết thêm Alert vào Incident"
    path_id, = link["parameters"]
    assert (path_id["name"], path_id["in"], path_id["schema"]["format"]) == ("id", "path", "uuid")
    body = link["requestBody"]["content"]["application/json"]["schema"]
    assert body["$ref"].endswith("/IncidentLinkAlertsRequest")
    assert schemas["IncidentLinkAlertsRequest"]["properties"]["alert_fingerprints"]["minItems"] == 1
    responses = link["responses"]
    assert responses["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/SingleResponse_IncidentDetail_")
    for code in ("401", "403", "404", "409", "422", "503"):
        assert responses[code]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
    patch = response.json()["paths"]["/api/v1/incidents/{id}"]["patch"]
    assert patch["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/IncidentUpdateRequest")
    assert {"200", "401", "403", "404", "409", "422", "503"} <= patch["responses"].keys()
    assert set(schemas["IncidentUpdateRequest"]["properties"]) == {
        "title", "description", "severity", "assignee_id", "status", "comment", "resolution_note", "impact_stopped_at",
    }
    create = schemas["IncidentCreateRequest"]
    assert set(create["required"]) == {"title", "severity", "environment_id"}
    title = create["properties"]["title"]
    assert (title["minLength"], title["maxLength"]) == (5, 255)
    assert {"from", "to", "sort", "q"} <= schemas["IncidentListQuery"]["properties"].keys()
    assert "updated_at" in schemas["IncidentItem"]["properties"]
    detail = schemas["IncidentDetail"]["properties"]
    assert detail["linked_alerts"]["items"]["$ref"] == "#/components/schemas/IncidentLinkedAlert"
    linked = schemas["IncidentLinkedAlert"]["properties"]
    assert linked.keys() == schemas["AlertItem"]["properties"].keys()
    states, missing = linked["state"]["anyOf"]
    assert set(states["enum"]) == {"FIRING", "RESOLVED"} and missing["type"] == "null"
    assert {"mtta_seconds", "mttr_seconds"} <= detail.keys()
    assert schemas["PaginatedResponse_IncidentItem_"]["properties"]["data"]["items"]["$ref"].endswith("/IncidentItem")
    assert schemas["SingleResponse_IncidentDetail_"]["properties"]["data"]["$ref"].endswith("/IncidentDetail")
