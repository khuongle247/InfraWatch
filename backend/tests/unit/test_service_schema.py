from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.enums import ServiceProtocol
from app.schemas.service import ServiceCreateRequest, ServiceUpdateRequest


def test_create_defaults_and_independent_lists():
    payload = {"name": "api", "environment_id": uuid4()}
    first = ServiceCreateRequest(**payload)
    second = ServiceCreateRequest(**payload)

    assert first.protocol is ServiceProtocol.HTTP
    assert first.description is first.endpoint_url is None
    assert first.node_ids == first.container_ids == []
    assert first.node_ids is not second.node_ids
    assert first.container_ids is not second.container_ids


@pytest.mark.parametrize("field", ["name", "environment_id"])
def test_create_requires_field(field):
    payload = {"name": "api", "environment_id": uuid4()}
    del payload[field]
    with pytest.raises(ValidationError) as error:
        ServiceCreateRequest(**payload)
    assert error.value.errors()[0]["loc"] == (field,)
    assert error.value.errors()[0]["type"] == "missing"


@pytest.mark.parametrize("schema", [ServiceCreateRequest, ServiceUpdateRequest])
@pytest.mark.parametrize("field,value,reason", [
    ("name", "x", "string_too_short"),
    ("name", "x" * 121, "string_too_long"),
    ("name", None, "string_type"),
    ("protocol", "FTP", "enum"),
    ("protocol", None, "enum"),
    ("endpoint_url", "x" * 501, "string_too_long"),
    ("node_ids", ["host-a"], "uuid_parsing"),
    ("container_ids", ["bad"], "uuid_parsing"),
    ("is_monitored", False, "extra_forbidden"),
])
def test_invalid_request(schema, field, value, reason):
    payload = {"name": "api", "environment_id": uuid4()} if schema is ServiceCreateRequest else {}
    payload[field] = value

    with pytest.raises(ValidationError) as error:
        schema.model_validate(payload)

    issue = error.value.errors()[0]
    assert (issue["loc"][0], issue["type"]) == (field, reason)


def test_invalid_environment_uuid():
    with pytest.raises(ValidationError) as error:
        ServiceCreateRequest(name="api", environment_id="invalid")
    assert error.value.errors()[0]["loc"] == ("environment_id",)


@pytest.mark.parametrize("field", ["id", "environment_id", "created_at", "updated_at", "deleted_at"])
def test_patch_forbids_read_only_fields(field):
    with pytest.raises(ValidationError) as error:
        ServiceUpdateRequest.model_validate({field: str(uuid4())})
    assert error.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.parametrize("changes", [
    {}, {"description": None}, {"endpoint_url": None}, {"node_ids": []}, {"container_ids": []},
    {"node_ids": None}, {"container_ids": None}, {"protocol": "TCP", "endpoint_url": "api.test:443"},
])
def test_patch_preserves_explicit_values_only(changes):
    request = ServiceUpdateRequest.model_validate(changes)

    assert request.model_fields_set == set(changes)
    assert request.model_dump(mode="json", exclude_unset=True) == changes


@pytest.mark.parametrize("name_length", [2, 120])
def test_create_accepts_boundary_lengths(name_length):
    request = ServiceCreateRequest(name="x" * name_length, environment_id=uuid4(), endpoint_url="a" * 500)
    assert len(request.name) == name_length
    assert len(request.endpoint_url) == 500
