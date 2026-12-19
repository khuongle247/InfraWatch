from uuid import uuid4

import pytest
from sqlalchemy import and_

from app.core.exceptions import AppValidationError, ResourceConflictError, ResourceNotFoundError
from app.models.infrastructure import Environment, Service
from app.services.service_validation import (
    get_service_or_404,
    validate_container_ids,
    validate_environment,
    validate_node_ids,
    validate_service_name,
)


async def test_missing_environment(db):
    env_id = uuid4()

    with pytest.raises(AppValidationError) as error:
        await validate_environment(db, env_id)

    assert (error.value.status_code, error.value.code) == (422, "VALIDATION_ERROR")
    assert error.value.details[0]["field"] == "environment_id"
    assert str(env_id) in error.value.details[0]["issue"]
    assert db.scalars.call_args.args[0].whereclause.compare(Environment.id == env_id)


@pytest.mark.parametrize("same_environment", [True, False])
async def test_name_uniqueness_scoped_to_active_services(db, service, same_environment):
    env_id = service.environment_id if same_environment else uuid4()
    db.scalars.return_value.all.return_value = [service.id] if same_environment else []

    if same_environment:
        with pytest.raises(ResourceConflictError) as error:
            await validate_service_name(db, env_id, service.name)
        assert (error.value.status_code, error.value.code) == (409, "CONFLICT")
        assert error.value.details[0]["field"] == "name"
    else:
        assert await validate_service_name(db, env_id, service.name) is None

    # Verify the actual query scope, independently of the mocked result.
    assert db.scalars.call_args.args[0].whereclause.compare(and_(
        Service.environment_id == env_id, Service.name == service.name,
        Service.deleted_at.is_(None),
    ))


async def test_patch_excludes_only_current_service(db, service):
    await validate_service_name(db, service.environment_id, "new", exclude_service_id=service.id)

    assert db.scalars.call_args.args[0].whereclause.compare(and_(
        Service.environment_id == service.environment_id, Service.name == "new",
        Service.deleted_at.is_(None), Service.id != service.id,
    ))


async def test_lookup_excludes_soft_deleted_services(db):
    service_id = uuid4()
    with pytest.raises(ResourceNotFoundError) as error:
        await get_service_or_404(db, service_id)

    assert (error.value.status_code, error.value.code) == (404, "NOT_FOUND")
    assert db.scalars.call_args.args[0].whereclause.compare(and_(
        Service.id == service_id, Service.deleted_at.is_(None),
    ))


@pytest.mark.parametrize("validate,field", [
    (validate_node_ids, "node_ids"), (validate_container_ids, "container_ids"),
])
@pytest.mark.parametrize("include_valid", [False, True])
async def test_missing_references_reject_whole_list(db, nodes, containers, validate, field, include_valid):
    valid = nodes[0] if field == "node_ids" else containers[0]
    first, second = uuid4(), uuid4()
    ids = [first, second, first]
    if include_valid:
        ids.insert(1, valid.id)
        db.scalars.return_value.all.return_value = [valid]

    with pytest.raises(AppValidationError) as error:
        await validate(db, ids)

    assert (error.value.status_code, error.value.code) == (422, "VALIDATION_ERROR")
    assert len(error.value.details) == 2
    for detail, missing in zip(error.value.details, (first, second), strict=True):
        assert detail["field"] == field
        assert str(missing) in detail["issue"]
    db.scalars.assert_awaited_once()


@pytest.mark.parametrize("validate", [validate_node_ids, validate_container_ids])
async def test_empty_mapping_needs_no_query(db, validate):
    assert await validate(db, []) == []
    db.scalars.assert_not_awaited()


@pytest.mark.parametrize("validate,table", [
    (validate_node_ids, "nodes"), (validate_container_ids, "containers"),
])
async def test_mapping_uses_primary_keys_and_preserves_first_occurrence(
    db, nodes, containers, validate, table,
):
    rows = nodes if table == "nodes" else containers
    db.scalars.return_value.all.return_value = rows

    result = await validate(db, [rows[1].id, rows[0].id, rows[1].id])

    assert result == rows[::-1]
    db.scalars.assert_awaited_once()
    query = str(db.scalars.call_args.args[0])
    assert f"{table}.id IN" in query
    assert "nodes.deleted_at IS NULL" in query
    if table == "containers":
        assert "JOIN nodes ON nodes.id = containers.node_id" in query
