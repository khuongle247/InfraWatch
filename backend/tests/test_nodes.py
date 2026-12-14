
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from app.api.dependencies import get_db
from app.core.config import settings
from app.main import app
from app.models.infrastructure import Container, Environment, Node, NodeTag, Service
from app.models.user import User
from app.services.node_telemetry import NodeTelemetry, PrometheusClient, Sample, node_job_matcher, node_metric_queries

ROOT = f"{settings.API_V1_STR}/nodes"
UP_QUERY = f"up{{{node_job_matcher()}}}[121s]"
CPU_QUERY, MEMORY_QUERY = node_metric_queries()


async def test_instant_metrics_allow_prometheus_timestamp_rounding():
    client = PrometheusClient()
    client.query = AsyncMock(
        side_effect=lambda expression, at: [Sample({"node_id": "local"}, at + 0.0004, 12.0)]
    )
    cpu, memory = await NodeTelemetry(client).metrics({"local"})
    assert cpu["local"].value == memory["local"].value == 12.0


def test_container_missing_during_exporter_outage_is_unknown():
    telemetry = NodeTelemetry(PrometheusClient())
    exporter = Sample({"node_id": "local"}, telemetry.at, 0)
    status = telemetry.container_status(({}, {}, {"local": exporter}), "UP", ("local", "container-1"))
    assert status == "UNKNOWN"


@pytest.fixture
def inventory_monitor(monkeypatch):
    vectors = {
        UP_QUERY: [
            ({"node_id": "beta", "job": "node"}, 120, 1),
            ({"instance": "alpha"}, 0, 0),
            ({"node_id": "delta"}, 120.01, 1),
            ({"node_id": "external"}, 0, 0),
        ],
        CPU_QUERY: [({"node_id": "beta"}, 0, 28), ({"node_id": "alpha"}, 0, 14)],
        MEMORY_QUERY: [({"instance": "alpha"}, 0, 61)],
        'up{job="cadvisor"}[121s]': [({"node_id": "beta"}, 0, 1)],
    }

    async def query(expression, at):
        vector = vectors.get(expression, [])
        if isinstance(vector, Exception):
            raise vector
        return [
            Sample(labels, at - age, value(at) if callable(value) else value)
            for labels, age, value in vector
        ]

    mocked = AsyncMock(side_effect=query)
    monkeypatch.setattr(PrometheusClient, "query", mocked)
    return mocked, vectors


@pytest.fixture
async def nodes(db_session):
    cloud = Environment(name="Node Test Cloud", type="CLOUD")
    onprem = Environment(name="Node Test On Prem", type="ON_PREM")
    db_session.add_all([cloud, onprem])
    await db_session.flush()
    result = {}
    for name, ip, environment, metadata in [
        ("alpha", "10.0.0.1", cloud, dict(provider="aws", region="sea", dc="shared", rack="r1")),
        ("beta", "10.0.0.2", cloud, dict(provider="gcp", region="sea", dc="shared", rack="r2")),
        ("gamma", "10.0.0.3/24", cloud, {}),
        ("delta", "2001:db8::4", cloud, {}),
        ("external", "10.0.0.5", onprem, dict(provider="azure", region="new", dc="shared", rack="r1")),
        ("deleted", "10.0.0.6", cloud, dict(provider="deleted", deleted_at=datetime.now(UTC))),
    ]:
        node = Node(
            environment_id=environment.id, node_id=name, hostname=f"HOST-{name}",
            ip_address=ip, last_seen_at=datetime.now(UTC), **metadata,
        )
        db_session.add(node)
        result[name] = node
    await db_session.flush()
    return result


def ids(response):
    assert response.status_code == 200, response.text
    return [row["node_id"] for row in response.json()["data"]]


async def test_filters_search_sort_and_page(client, nodes, inventory_monitor):
    assert ids(await client.get(ROOT, params={
        "environment_id": str(nodes["alpha"].environment_id),
        "env_type": "CLOUD", "provider": "gcp,azure,aws", "q": "host-",
        "sort": "dc,-hostname",
    })) == ["beta", "alpha"]
    ip = await client.get(ROOT, params={"q": "10.0.0.3"})
    assert ids(ip) == ["gamma"]
    assert ip.json()["data"][0]["ip_address"] == "10.0.0.3"
    assert ids(await client.get(ROOT, params={"q": "DB8"})) == ["delta"]
    assert ids(await client.get(ROOT, params={"q": "%"})) == []
    assert ids(await client.get(ROOT, params={
        "environment_id": f'{nodes["alpha"].environment_id},{nodes["external"].environment_id}',
        "status": "DOWN",
    })) == ["alpha", "external"]
    assert inventory_monitor[0].await_count == 4
    filtered = await client.get(ROOT, params={"page_size": 1, "status": "UP"})
    assert ids(filtered) == ["beta"]
    assert filtered.json()["meta"]["pagination"] == {
        "page": 1, "page_size": 1, "total_items": 1, "total_pages": 1,
    }
    for page, expected in [(1, ["beta", "delta"]), (2, ["gamma", "alpha"]), (3, ["external"]), (4, [])]:
        response = await client.get(ROOT, params={"sort": "-status,node_id", "page_size": 2, "page": page})
        assert ids(response) == expected
        assert response.json()["meta"]["pagination"]["total_items"] == 5


@pytest.mark.parametrize("params", [
    {"sort": "ip_address"}, {"sort": "--status"}, {"page_size": 101}, {"page": 0},
    {"include": "disk"}, {"status": "EXITED"}, {"env_type": "ONPREM"},
    {"environment_id": "bad"}, {"hostname": "unsupported"},
])
async def test_list_validation(client, params):
    request_id = str(uuid4())
    response = await client.get(ROOT, params=params, headers={"X-Request-ID": request_id})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["request_id"] == response.headers["X-Request-ID"] == request_id


async def test_batch_metrics_and_freshness(client, nodes, inventory_monitor):
    monitor, vectors = inventory_monitor
    result = await client.get(ROOT, params={"page_size": 2})
    assert ids(result) == ["alpha", "beta"]
    assert all("latest_metrics" not in row for row in result.json()["data"])
    assert [call.args[0] for call in monitor.await_args_list] == [UP_QUERY]
    monitor.reset_mock()

    request_id = str(uuid4())
    response = await client.get(
        ROOT, params={"include": "latest_metrics"}, headers={"X-Request-ID": request_id}
    )
    data = {row["node_id"]: row for row in response.json()["data"]}
    assert data["alpha"]["latest_metrics"]["cpu_usage_percent"] == 14
    assert data["alpha"]["latest_metrics"]["memory_usage_percent"] == 61
    assert data["beta"]["latest_metrics"]["cpu_usage_percent"] == 28
    assert data["beta"]["latest_metrics"]["memory_usage_percent"] is None
    assert data["beta"]["latest_metrics"]["collected_at"].endswith("Z")
    assert data["beta"]["status"] == "UP"
    assert data["delta"]["status"] == data["gamma"]["status"] == "UNKNOWN"
    assert response.headers["X-Request-ID"] == response.json()["meta"]["request_id"] == request_id
    assert [call.args[0] for call in monitor.await_args_list] == [UP_QUERY, CPU_QUERY, MEMORY_QUERY]
    monitor.reset_mock()

    await client.get(ROOT, params={"include": "latest_metrics", "page": 100})
    assert [call.args[0] for call in monitor.await_args_list] == [UP_QUERY]
    vectors[MEMORY_QUERY] = httpx.ReadTimeout("RAM timeout")
    degraded = (await client.get(ROOT, params={"include": "latest_metrics"})).json()
    assert degraded["data"][1]["status"] == "UP"
    assert degraded["data"][1]["latest_metrics"] is None
    assert degraded["meta"]["warnings"][0]["code"] == "PROMETHEUS_UNAVAILABLE"
    vectors[UP_QUERY] = httpx.ReadTimeout("Node timeout")
    degraded = (await client.get(ROOT)).json()
    assert all(node["status"] == "UNKNOWN" for node in degraded["data"])
    assert degraded["meta"]["warnings"][0]["code"] == "PROMETHEUS_UNAVAILABLE"


async def test_options_and_grouping(client, nodes, inventory_monitor):
    scope = {"environment_id": str(nodes["alpha"].environment_id)}
    response = await client.get(f"{ROOT}/filter-options", params=scope)
    assert response.status_code == 200
    assert response.json()["data"] == {
        "providers": ["aws", "gcp"], "regions": ["sea"], "dcs": ["shared"],
        "racks": ["r1", "r2"], "statuses": ["DOWN", "UNKNOWN", "UP"],
    }
    empty = await client.get(f"{ROOT}/filter-options", params={"environment_id": str(uuid4())})
    assert all(value == [] for value in empty.json()["data"].values())
    for group_by, parent, children, leaf in [
        ("dc_rack", "dc", "racks", "rack"),
        ("provider_region", "provider", "regions", "region"),
    ]:
        response = await client.get(f"{ROOT}/grouped", params={**scope, "group_by": group_by})
        assert response.status_code == 200
        groups = response.json()["data"]["groups"]
        assert groups[-1][parent] is None
        unlabelled = groups[-1][children][0]
        assert unlabelled[leaf] is None
        assert unlabelled["total"] == unlabelled["unknown"] == 2
        filtered = await client.get(
            f"{ROOT}/grouped", params={**scope, "group_by": group_by, "status": "UP"}
        )
        leaves = filtered.json()["data"]["groups"][0][children]
        assert len(leaves) == leaves[0]["total"] == leaves[0]["up"] == 1
        assert leaves[0]["nodes"][0]["node_id"] == "beta"
    assert (await client.get(f"{ROOT}/grouped?group_by=hostname")).status_code == 422


async def test_node_detail(client, db_session, nodes, inventory_monitor):
    node = nodes["beta"]
    node.metadata_ = {"zone": "a"}
    node.agent_version = "v1"
    db_session.add(NodeTag(node_id=node.id, tag_key="team", tag_value="infra"))
    await db_session.flush()
    response = await client.get(f"{ROOT}/{node.id}", headers={"X-Request-ID": "invalid"})
    assert response.status_code == 200
    payload = response.json()
    request_id = response.headers["X-Request-ID"]
    assert str(UUID(request_id)) == payload["meta"]["request_id"]
    data = payload["data"]
    assert data["metadata"] == {"zone": "a"}
    assert data["tags"][0]["tag_value"] == "infra"
    assert data["labels"] == {"node_id": "beta", "job": "node"}
    assert data["agent_version"] == "v1"
    assert data["last_seen_at"].endswith("Z")


@pytest.mark.parametrize("suffix", ["", "/containers", "/services"])
async def test_node_id_errors(client, nodes, suffix):
    for value, expected, code in [
        ("invalid", 422, "VALIDATION_ERROR"), (uuid4(), 404, "NOT_FOUND"),
        (nodes["deleted"].id, 404, "NOT_FOUND"),
    ]:
        response = await client.get(f"{ROOT}/{value}{suffix}")
        assert response.status_code == expected
        error = response.json()["error"]
        assert error["code"] == code
        assert error["request_id"] == response.headers["X-Request-ID"]


async def test_child_inventory_and_service_health(client, db_session, nodes, inventory_monitor):
    beta, external = nodes["beta"], nodes["external"]
    base = f"{ROOT}/{beta.id}"
    for suffix, bad_sort in [("containers", "started_at"), ("services", "created_at")]:
        empty = await client.get(f"{base}/{suffix}")
        assert empty.json()["data"] == []
        assert (await client.get(f"{base}/{suffix}", params={"sort": bad_sort})).status_code == 422

    local = Container(node_id=beta.id, runtime_id="shared", name="Running", image="Image:tag")
    paused = Container(node_id=beta.id, runtime_id="paused", name="Paused")
    absent = Container(node_id=beta.id, runtime_id="absent", name="Absent")
    remote = Container(node_id=external.id, runtime_id="shared", name="Remote")
    service = Service(
        environment_id=beta.environment_id, name="Multi", endpoint_url="http://service",
        nodes=[beta, external], containers=[local, remote],
    )
    remote_service = Service(environment_id=external.environment_id, name="Other", nodes=[external])
    deleted_service = Service(
        environment_id=beta.environment_id, name="Deleted", nodes=[beta], deleted_at=datetime.now(UTC),
    )
    db_session.add_all([local, paused, absent, remote, service, remote_service, deleted_service])
    await db_session.flush()
    _, vectors = inventory_monitor
    vectors["container_last_seen[121s]"] = [
        ({"node_id": "beta", "runtime_id": runtime}, 0, lambda at: at - 120)
        for runtime in ("shared", "paused")
    ]
    vectors["container_runtime_state[121s]"] = [
        ({"node_id": "external", "runtime_id": "shared", "state": "dead"}, 0, 1),
        ({"node_id": "beta", "runtime_id": "shared", "state": "running"}, 0, 1),
        ({"node_id": "beta", "runtime_id": "paused", "state": "paused"}, 0, 1),
    ]
    vectors["probe_success[121s]"] = [({"service_id": str(service.id)}, 0, 1)]
    container_response = await client.get(f"{base}/containers", params={
        "status": "PAUSED,EXITED", "sort": "created_at,name",
    })
    assert container_response.status_code == 200
    assert {row["name"]: row["status"] for row in container_response.json()["data"]} == {
        "Paused": "PAUSED", "Absent": "EXITED",
    }
    matching = await client.get(f"{base}/containers", params={"status": "RUNNING", "q": "image"})
    assert [row["name"] for row in matching.json()["data"]] == ["Running"]
    remote_response = await client.get(f"{ROOT}/{external.id}/containers")
    assert remote_response.json()["data"][0]["status"] == "UNKNOWN"

    response = await client.get(f"{base}/services", params={"status": "DEGRADED", "q": "MULT"})
    payload = response.json()
    assert [row["id"] for row in payload["data"]] == [str(service.id)]
    assert payload["meta"]["pagination"]["total_items"] == 1
    vectors["probe_success[121s]"] = [({"service_id": str(service.id)}, 0, 0)]
    response = await client.get(f"{base}/services")
    assert [row["status"] for row in response.json()["data"]] == ["DOWN"]


async def test_auth_allows_active_viewer(client, db_session, monkeypatch, inventory_monitor):
    secret = "test-secret-for-inventory-auth-" * 2
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", SecretStr(secret))
    user = User(
        username="node-viewer", email="node-viewer@example.com", full_name="Inventory Viewer",
        password_hash="unused", role="VIEWER",
    )
    db_session.add(user)
    await db_session.flush()
    denied = await client.get(ROOT)
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "UNAUTHORIZED"
    token = jwt.encode({
        "sub": str(user.id), "exp": datetime.now(UTC) + timedelta(minutes=2), "token_type": "access",
    }, secret, algorithm="HS256")
    accepted = await client.get(ROOT, headers={"Authorization": f"Bearer {token}"})
    assert accepted.status_code == 200


async def test_database_failure(client, db_session, monkeypatch):
    monkeypatch.setattr(db_session, "scalars", AsyncMock(
        side_effect=OperationalError("SELECT", {}, OSError("database offline"))
    ))
    response = await client.get(ROOT)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"


def test_openapi_response_models():
    paths = app.openapi()["paths"]
    models = {
        "": "PaginatedResponse_NodeItem_", "/filter-options": "SingleResponse_NodeFilterOptions_",
        "/grouped": "SingleResponse_Annotated", "/{id}": "SingleResponse_NodeDetail_",
        "/{id}/containers": "PaginatedResponse_ContainerItem_",
        "/{id}/services": "PaginatedResponse_ServiceItem_",
    }
    assert {path for path in paths if path.startswith(ROOT)} == {ROOT + suffix for suffix in models}
    for suffix, model in models.items():
        schema = paths[ROOT + suffix]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema["$ref"].split("/")[-1].startswith(model)


async def test_prometheus_client_reads_raw_sample_timestamp(respx_mock):
    route = respx_mock.get(f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/query").mock(
        return_value=httpx.Response(200, json={
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [{
                    "metric": {"node_id": "alpha"},
                    "values": [[860, "0"], [880, "1"]],
                }],
            },
        }),
    )
    samples = await PrometheusClient().query(UP_QUERY, 1000)
    assert samples == [Sample({"node_id": "alpha"}, 880, 1)]
    assert route.calls.last.request.url.params["time"] == "1000"
    assert route.calls.last.request.url.params["query"] == UP_QUERY


async def test_inventory_with_sync_postgresql_session(db_session):
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.main import create_application

    engine = create_engine(
        db_session.bind.engine.url.set(drivername="postgresql+psycopg2"),
        connect_args={"options": f"-csearch_path={db_session.info['schema']}"},
    )
    application = create_application()

    def get_test_db():
        with Session(engine) as session:
            yield session

    application.dependency_overrides[get_db] = get_test_db
    try:
        async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
            response = await client.get(f"{ROOT}/filter-options", params={"environment_id": str(uuid4())})
        assert response.status_code == 200
        assert response.json()["data"]["statuses"] == []
        assert response.json()["meta"]["request_id"] == response.headers["X-Request-ID"]
    finally:
        engine.dispose()
