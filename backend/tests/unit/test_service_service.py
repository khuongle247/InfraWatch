from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.exceptions import (
    AppValidationError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceUnavailableError,
)
from app.models.enums import ServiceProtocolEnum
from app.models.infrastructure import Service
from app.schemas.service import ServiceCreateRequest, ServiceDetail, ServiceUpdateRequest
from app.services.service_service import create_service, update_service


def rows(*items):
    """One scalar result for each expected SELECT, in execution order."""
    return Mock(all=Mock(return_value=list(items)))


def write_error(state, constraint):
    driver = Exception("simulated driver error")
    driver.sqlstate = state
    driver.constraint_name = constraint
    return IntegrityError(None, None, driver)


@pytest.fixture
def create_payload(nodes):
    return ServiceCreateRequest(name="billing", environment_id=nodes[0].environment_id)


@pytest.fixture
def patch_db(db, service):
    # The mock supplies only the timestamp normally refreshed from PostgreSQL.
    def refresh(row, attribute_names):
        assert attribute_names == ["updated_at"]
        row.updated_at = row.created_at + timedelta(seconds=1)

    db.refresh.side_effect = refresh
    db.is_modified.return_value = True
    db.scalars.side_effect = [rows(service), rows()]
    return db


@pytest.mark.parametrize("count", [0, 1, 2], ids=["no-mapping", "single", "multiple"])
async def test_create_service(db, nodes, containers, count):
    selected_nodes = nodes[:count]
    selected_containers = containers[:count]
    payload = ServiceCreateRequest(
        name="billing", environment_id=nodes[0].environment_id, protocol="GRPC",
        endpoint_url="billing.test:443", description="Billing RPC",
        node_ids=[n.id for n in selected_nodes],
        container_ids=[c.id for c in selected_containers],
    )
    queries = [rows(payload.environment_id), rows()]
    if count:
        queries.extend([rows(*selected_nodes), rows(*selected_containers)])
    db.scalars.side_effect = queries
    generated_id = uuid4()

    def flush():
        row = db.add.call_args.args[0]
        row.id = generated_id
        row.created_at = row.updated_at = datetime.now(UTC)
        row.is_monitored = Service.is_monitored.property.columns[0].default.arg

    db.flush.side_effect = flush

    result = await create_service(db, payload)

    db.add.assert_called_once()
    row = db.add.call_args.args[0]
    assert isinstance(row, Service)
    assert row.nodes == selected_nodes and row.containers == selected_containers
    assert row.protocol == ServiceProtocolEnum.GRPC
    assert isinstance(result, ServiceDetail)
    assert result.id == generated_id and result.environment_id == payload.environment_id
    assert result.name == payload.name and result.description == payload.description
    assert result.endpoint_url == payload.endpoint_url and result.is_monitored
    assert [n.id for n in result.nodes] == payload.node_ids
    assert [c.id for c in result.containers] == payload.container_ids
    db.flush.assert_awaited_once()
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.mark.parametrize("field", ["environment_id", "node_ids", "container_ids"])
async def test_create_invalid_reference_does_not_write(db, create_payload, field):
    queries = []
    if field != "environment_id":
        setattr(create_payload, field, [uuid4()])
        queries.extend([rows(create_payload.environment_id), rows()])
    db.scalars.side_effect = [*queries, rows()]

    with pytest.raises(AppValidationError) as error:
        await create_service(db, create_payload)

    assert (error.value.status_code, error.value.code) == (422, "VALIDATION_ERROR")
    assert error.value.details[0]["field"] == field
    db.add.assert_not_called()
    db.flush.assert_not_awaited()
    db.commit.assert_not_awaited()


async def test_create_duplicate_name_stops_before_add(db, create_payload):
    db.scalars.side_effect = [rows(create_payload.environment_id), rows(uuid4())]

    with pytest.raises(ResourceConflictError) as error:
        await create_service(db, create_payload)

    assert (error.value.status_code, error.value.code) == (409, "CONFLICT")
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("constraint,expected,status,code,field", [
    ("uq_services_env_name", ResourceConflictError, 409, "CONFLICT", "name"),
    ("service_nodes_node_id_fkey", AppValidationError, 422, "VALIDATION_ERROR", "node_ids"),
    ("service_containers_container_id_fkey", AppValidationError, 422, "VALIDATION_ERROR", "container_ids"),
])
async def test_create_constraint_failure_after_validation(
    db, create_payload, nodes, containers, constraint, expected, status, code, field,
):
    create_payload.node_ids = [nodes[0].id]
    create_payload.container_ids = [containers[0].id]
    db.scalars.side_effect = [rows(create_payload.environment_id), rows(), rows(nodes[0]), rows(containers[0])]
    db.flush.side_effect = write_error("23505" if status == 409 else "23503", constraint)

    with pytest.raises(expected) as error:
        await create_service(db, create_payload)

    assert (error.value.status_code, error.value.code) == (status, code)
    assert error.value.details[0]["field"] == field
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()


async def test_create_unrelated_unique_error_is_not_a_name_conflict(db, create_payload):
    db.scalars.side_effect = [rows(create_payload.environment_id), rows()]
    failure = write_error("23505", "services_pkey")
    db.flush.side_effect = failure

    with pytest.raises(IntegrityError) as error:
        await create_service(db, create_payload)

    assert error.value is failure
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()


async def test_patch_service_not_found(db):
    with pytest.raises(ResourceNotFoundError) as error:
        await update_service(db, uuid4(), ServiceUpdateRequest(description="new"))

    assert (error.value.status_code, error.value.code) == (404, "NOT_FOUND")
    db.flush.assert_not_awaited()
    db.commit.assert_not_awaited()


async def test_patch_scalar_fields_and_clear_nullable_values(patch_db, service):
    request = ServiceUpdateRequest(protocol="TCP", description=None, endpoint_url=None)

    result = await update_service(patch_db, service.id, request)

    assert result.protocol.value == "TCP"
    assert result.description is result.endpoint_url is None
    assert result.name == "billing" and result.id == service.id
    assert result.updated_at > result.created_at
    patch_db.commit.assert_awaited_once()
    patch_db.rollback.assert_not_awaited()


async def test_patch_description_preserves_other_fields_and_mappings(patch_db, service, nodes, containers):
    result = await update_service(patch_db, service.id, ServiceUpdateRequest(description="Updated"))

    assert result.description == "Updated"
    assert (result.name, result.protocol.value, result.endpoint_url) == ("billing", "HTTPS", "https://billing.test")
    assert [n.id for n in result.nodes] == [nodes[0].id]
    assert [c.id for c in result.containers] == [containers[0].id]
    assert patch_db.scalars.await_count == 2  # service and alerts only


async def test_patch_rename(patch_db, service):
    patch_db.scalars.side_effect = [rows(service), rows(), rows()]

    result = await update_service(patch_db, service.id, ServiceUpdateRequest(name="billing-v2"))

    assert result.name == service.name == "billing-v2"
    lookup = patch_db.scalars.await_args_list[1].args[0]
    assert service.id in lookup.compile().params.values()
    patch_db.commit.assert_awaited_once()


async def test_patch_same_name_skips_uniqueness_query(patch_db, service):
    patch_db.is_modified.return_value = False
    original_time = service.updated_at

    result = await update_service(patch_db, service.id, ServiceUpdateRequest(name=service.name))

    assert result.name == "billing" and result.updated_at == original_time
    assert patch_db.scalars.await_count == 2
    patch_db.flush.assert_not_awaited()


@pytest.mark.parametrize("during_flush", [False, True])
async def test_patch_duplicate_name(patch_db, service, during_flush):
    if during_flush:
        patch_db.scalars.side_effect = [rows(service), rows()]
        patch_db.flush.side_effect = write_error("23505", "uq_services_env_name")
    else:
        patch_db.scalars.side_effect = [rows(service), rows(uuid4())]

    with pytest.raises(ResourceConflictError) as error:
        await update_service(patch_db, service.id, ServiceUpdateRequest(name="taken"))

    assert (error.value.status_code, error.value.code) == (409, "CONFLICT")
    if not during_flush:
        assert service.name == "billing"
        patch_db.flush.assert_not_awaited()
    patch_db.rollback.assert_awaited_once()
    patch_db.commit.assert_not_awaited()


@pytest.mark.parametrize("field", ["node_ids", "container_ids"])
@pytest.mark.parametrize("clear", [True, False], ids=["clear", "replace"])
async def test_patch_only_requested_collection(patch_db, service, nodes, containers, field, clear):
    replacement = nodes[1] if field == "node_ids" else containers[1]
    ids = [] if clear else [replacement.id, replacement.id]
    queries = [rows(service)]
    if not clear:
        queries.append(rows(replacement))
    patch_db.scalars.side_effect = [*queries, rows()]
    payload = ServiceUpdateRequest.model_validate({field: ids})

    result = await update_service(patch_db, service.id, payload)

    expected = [] if clear else [replacement]
    assert service.nodes == (expected if field == "node_ids" else nodes[:1])
    assert service.containers == (expected if field == "container_ids" else containers[:1])
    assert [n.id for n in result.nodes] == [n.id for n in service.nodes]
    assert [c.id for c in result.containers] == [c.id for c in service.containers]
    patch_db.delete.assert_not_called()
    patch_db.commit.assert_awaited_once()


async def test_patch_invalid_container_prevents_all_mutations(patch_db, service, nodes, containers):
    patch_db.scalars.side_effect = [rows(service), rows(nodes[1]), rows()]
    payload = ServiceUpdateRequest(description="new", node_ids=[nodes[1].id], container_ids=[uuid4()])

    with pytest.raises(AppValidationError) as error:
        await update_service(patch_db, service.id, payload)

    assert (error.value.status_code, error.value.code) == (422, "VALIDATION_ERROR")
    assert error.value.details[0]["field"] == "container_ids"
    assert service.description == "Original"
    assert service.nodes == nodes[:1] and service.containers == containers[:1]
    patch_db.flush.assert_not_awaited()
    patch_db.commit.assert_not_awaited()


async def test_patch_failed_commit_rolls_back(patch_db, service):
    patch_db.commit.side_effect = OperationalError(None, None, Exception("connection lost"))

    with pytest.raises(ServiceUnavailableError) as error:
        await update_service(patch_db, service.id, ServiceUpdateRequest(description="new"))

    assert (error.value.status_code, error.value.code) == (503, "DATABASE_UNAVAILABLE")
    patch_db.commit.assert_awaited_once()
    patch_db.rollback.assert_awaited_once()
