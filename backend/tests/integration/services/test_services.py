import pytest
from sqlalchemy import select

from app.models.infrastructure import Container, Node, Service, ServiceContainer, ServiceNode
from app.schemas.common import ErrorResponse
from app.schemas.service import ServiceDetailResponse

BASE = "/api/v1/services"


async def snapshot(conn):
    return {
        model: (await conn.execute(
            select(model.__table__).order_by(*model.__table__.primary_key)
        )).all()
        for model in (Service, ServiceNode, ServiceContainer, Node, Container)
    }


async def verify_success(response, conn, before, env, name, nodes, containers,
                         *, original=None, description=None, protocol="HTTP", endpoint_url=None):
    assert response.status_code == (200 if original else 201), response.text
    raw = response.json()
    assert {"id", "name", "environment_id", "description", "protocol", "endpoint_url",
            "is_monitored", "status", "nodes", "containers", "alerts"} <= raw["data"].keys()
    body = ServiceDetailResponse.model_validate(raw)
    assert body.meta.request_id == response.headers["X-Request-ID"]
    detail = body.data
    assert detail.alerts == []
    if original:
        assert detail.id == original.id
    else:
        assert response.headers["Location"] == f"{BASE}/{detail.id}"
        assert detail.id not in {row.id for row in before[Service]}

    after = await snapshot(conn)
    assert len(after[Service]) == len(before[Service]) + int(original is None)
    row, = [r for r in after[Service] if r.id == detail.id]
    for field, value in dict(environment_id=env.id, name=name, description=description,
                             protocol=protocol, endpoint_url=endpoint_url, is_monitored=True).items():
        assert getattr(row, field) == getattr(detail, field) == value
    assert row.deleted_at is None
    assert row.created_at == detail.created_at
    assert row.updated_at == detail.updated_at
    for table in (Node, Container):
        assert after[table] == before[table]
    for table in (Service, ServiceNode, ServiceContainer):
        key = "id" if table is Service else "service_id"
        assert {r for r in after[table] if getattr(r, key) != detail.id} == {
            r for r in before[table] if getattr(r, key) != detail.id
        }
    for links, field, expected, items in (
        (ServiceNode, "node_id", nodes, detail.nodes),
        (ServiceContainer, "container_id", containers, detail.containers),
    ):
        ids = sorted(item.id for item in expected)
        assert sorted(item.id for item in items) == ids
        assert sorted(getattr(r, field) for r in after[links] if r.service_id == detail.id) == ids
    return detail


@pytest.mark.parametrize("case", ["014-01", "014-02", "014-03", "014-05"])
async def test_create(case, client, connection, inventory):
    before = await snapshot(connection)
    env = inventory.b if case == "014-05" else inventory.a
    name = inventory.services[0].name if case == "014-05" else "payments"
    count = {"014-01": 1, "014-03": 2}.get(case, 0)
    nodes, containers = inventory.nodes[:count], inventory.containers[:count]
    fields = {}
    payload = {"name": name, "environment_id": str(env.id)}
    if case == "014-01":
        fields = dict(description="checkout", protocol="HTTPS", endpoint_url="https://example.test")
    if count:
        repeats = 2 if count == 2 else 1
        payload.update(node_ids=[str(n.id) for n in nodes] * repeats,
                       container_ids=[str(c.id) for c in containers] * repeats)

    response = await client.post(BASE, json={**payload, **fields})

    await verify_success(response, connection, before, env, name, nodes, containers, **fields)


@pytest.mark.parametrize("case, fields", [
    ("015-01", {"description": "changed"}),
    ("015-02", {"protocol": "TCP", "endpoint_url": "example.test:443"}),
    ("015-03", {"name": "renamed"}),
    ("015-04", {"name": "svc-a1"}),
    ("015-06", {"node_ids": [1, 1]}),
    ("015-07", {"container_ids": [1, 1]}),
    ("015-08", {"node_ids": []}),
    ("015-13", {"description": None}),
    ("empty-containers", {"container_ids": []}),
    ("null-mappings", {"node_ids": None, "container_ids": None}),
])
async def test_update(client, inventory, connection, case, fields):
    service = inventory.services[0]
    before = await snapshot(connection)
    payload = fields.copy()

    def resources(key, rows):
        if payload.get(key) is None:
            return rows[:1]
        indices = payload[key]
        payload[key] = [str(rows[i].id) for i in indices]
        return [rows[i] for i in sorted(set(indices))]

    nodes = resources("node_ids", inventory.nodes)
    containers = resources("container_ids", inventory.containers)
    response = await client.patch(f"{BASE}/{service.id}", json=payload)

    detail = await verify_success(
        response, connection, before, inventory.a, payload.get("name", service.name),
        nodes, containers, original=service, description=payload.get("description", service.description),
        protocol=payload.get("protocol", "HTTP"), endpoint_url=payload.get("endpoint_url"),
    )
    if case not in {"015-04", "null-mappings"}:
        assert detail.updated_at > service.updated_at


async def verify_error(response, connection, before, status):
    assert response.status_code == status, response.text
    error = ErrorResponse.model_validate(response.json()).error
    assert error.request_id == response.headers["X-Request-ID"]
    assert error.message
    assert error.code == {
        403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR",
    }[status]
    assert await snapshot(connection) == before
    return error


@pytest.mark.parametrize("case,status", [
    ("014-04", 409), ("014-06", 422), ("014-07", 422), ("014-08", 422),
    ("014-11", 422), ("014-12-missing", 422), ("014-12-short", 422),
    ("014-13", 422), ("014-14", 403),
    ("015-05", 409), ("015-09", 404), ("015-10", 422), ("015-11", 422),
    ("015-14", 422), ("015-15", 403),
])
async def test_rejected_write(case, status, client, connection, inventory, authorization):
    before = await snapshot(connection)
    missing = inventory.missing
    first, second, _ = inventory.services
    fields = {
        "014-04": {"name": first.name},
        "014-06": {"environment_id": missing},
        "014-07": {"node_ids": [missing]},
        "014-08": {"container_ids": [missing]},
        "014-11": {"protocol": "SMTP"},
        "014-12-missing": {},
        "014-12-short": {"name": "x"},
        "014-13": {"node_ids": [str(inventory.nodes[0].id), missing]},
        "014-14": {},
        "015-05": {"name": second.name},
        "015-09": {"description": "changed"},
        "015-10": {"node_ids": [missing]},
        "015-11": {"container_ids": [missing]},
        "015-14": {"description": "changed", "node_ids": [missing]},
        "015-15": {"description": "changed"},
    }[case]
    headers = authorization(inventory.viewer) if status == 403 else {}
    if case.startswith("014"):
        payload = {"name": "checkout", "environment_id": str(inventory.a.id), **fields}
        if case == "014-12-missing":
            del payload["name"]
        response = await client.post(BASE, json=payload, headers=headers)
    else:
        target = missing if case == "015-09" else first.id
        response = await client.patch(f"{BASE}/{target}", json=fields, headers=headers)

    await verify_error(response, connection, before, status)


@pytest.mark.parametrize("method", ["POST", "PATCH"])
async def test_mapping_fk_rollback(method, client, connection, inventory):
    """Force a real FK violation only after the parent INSERT/UPDATE is visible."""
    before = await snapshot(connection)
    # nextval survives SAVEPOINT rollback, proving the trigger saw the new value.
    await connection.exec_driver_sql("CREATE TEMP SEQUENCE write_seen")
    await connection.exec_driver_sql("""
        CREATE FUNCTION pg_temp.break_link() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT FROM services WHERE id = NEW.service_id
                       AND description = 'pending write') THEN
                PERFORM nextval('pg_temp.write_seen');
                NEW.node_id := gen_random_uuid();
            END IF;
            RETURN NEW;
        END $$
    """)
    await connection.exec_driver_sql("""
        CREATE TRIGGER break_link BEFORE INSERT ON service_nodes
        FOR EACH ROW EXECUTE FUNCTION pg_temp.break_link()
    """)
    payload = dict(description="pending write", node_ids=[str(inventory.nodes[1].id)],
                   container_ids=[str(inventory.containers[1].id)])
    if method == "POST":
        payload.update(name="rollback", environment_id=str(inventory.a.id))
        response = await client.post(BASE, json=payload)
    else:
        response = await client.patch(f"{BASE}/{inventory.services[0].id}", json=payload)

    assert (await connection.exec_driver_sql("SELECT is_called FROM pg_temp.write_seen")).scalar_one()
    error = await verify_error(response, connection, before, 422)
    assert [item.field for item in error.details] == ["node_ids"]


async def test_node_services_regression(client, connection, inventory):
    old, new = inventory.nodes[:2]

    async def linked_ids(node):
        result = await client.get(f"/api/v1/nodes/{node.id}/services")
        assert result.status_code == 200, result.text
        return {item["id"] for item in result.json()["data"]}

    before = await snapshot(connection)
    response = await client.post(BASE, json={
        "name": "linked", "environment_id": str(inventory.a.id), "node_ids": [str(old.id)],
    })
    created = await verify_success(response, connection, before, inventory.a, "linked", [old], [])
    assert str(created.id) in await linked_ids(old)
    assert str(created.id) not in await linked_ids(new)

    before = await snapshot(connection)
    response = await client.patch(f"{BASE}/{created.id}", json={"node_ids": [str(new.id)]})
    await verify_success(response, connection, before, inventory.a, "linked", [new], [], original=created)
    assert str(created.id) not in await linked_ids(old)
    assert str(created.id) in await linked_ids(new)

