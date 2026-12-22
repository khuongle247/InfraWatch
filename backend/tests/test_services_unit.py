from datetime import datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.models.alert import AlertHistory
from app.models.infrastructure import Container, Environment, Node, Service
from app.schemas.enums import ContainerStatus, NodeStatus, ServiceStatus
from app.schemas.service import ServiceListQuery
from app.services import service_service
from app.services.node_telemetry import PrometheusClient, Sample
from app.services.service_service import ServiceInventory

TIMESTAMP = datetime.fromisoformat("2026-12-15T08:00:00+07:00")


@pytest.fixture(scope="session")
def setup_database():
    """Skip the integration database fixture for isolated service tests."""


@pytest.fixture
def services():
    environment = Environment(id=uuid4(), name="Local Server", type="ON_PREM")
    node = Node(id=uuid4(), node_id="monitoring-vm-01", hostname="local-host", environment_id=environment.id)
    container = Container(
        id=uuid4(), node=node, node_id=node.id, name="web-container", runtime_id="web",
        created_at=TIMESTAMP, updated_at=TIMESTAMP,
    )
    defaults = {
        "environment": environment, "environment_id": environment.id, "is_monitored": True,
        "created_at": TIMESTAMP, "updated_at": TIMESTAMP,
    }
    return {
        "web": Service(
            id=uuid4(), name="web-service", protocol="HTTP", nodes=[node], containers=[container], **defaults,
        ),
        "external": Service(id=uuid4(), name="external-service", protocol="HTTPS", **defaults),
        "api": Service(id=uuid4(), name="api-service", protocol="HTTP", endpoint_url="http://api", **defaults),
        "failed": Service(
            id=uuid4(), name="failed-service", protocol="HTTP", endpoint_url="http://failed", **defaults,
        ),
    }


@pytest.fixture
def inventory(monkeypatch):
    db = AsyncMock(spec=AsyncSession)

    def samples(expression, at):
        vector = {
            "probe_success[121s]": [
                Sample({"instance": "http://api"}, at, 1), Sample({"instance": "http://failed"}, at, 0),
            ],
            "container_last_seen[121s]": [Sample({"node_id": "monitoring-vm-01", "runtime_id": "web"}, at, at)],
            "container_runtime_state[121s]": [
                Sample({"node_id": "monitoring-vm-01", "runtime_id": "web", "state": "running"}, at, 1),
            ],
        }
        if expression.startswith("up{"):
            return [Sample({"node_id": "monitoring-vm-01"}, at, 1)]
        return vector.get(expression, [])

    prometheus = AsyncMock(spec=PrometheusClient)
    prometheus.query.side_effect = samples
    alertmanager = AsyncMock(return_value=[])
    monkeypatch.setattr(service_service, "_get_open_alerts", alertmanager)
    return ServiceInventory(db, prometheus), alertmanager


def test_api_012_query_defaults_and_accepts_multi_value_filters():
    defaults = ServiceListQuery()
    assert (defaults.page, defaults.page_size, defaults.sort) == (1, 20, "name")
    assert defaults.environment_id is defaults.status is defaults.protocol is defaults.q is None
    environments = f"{uuid4()}, {uuid4()}"
    query = ServiceListQuery(
        environment_id=environments, status="UP,UNKNOWN", protocol="HTTP,HTTPS", sort="-status,created_at",
    )
    assert (query.environment_id, query.status, query.protocol, query.sort) == (
        environments, "UP,UNKNOWN", "HTTP,HTTPS", "-status,created_at",
    )


@pytest.mark.parametrize(("field", "value"), [
    ("page", 0), ("page_size", 0), ("page_size", 101), ("environment_id", "bad-uuid"),
    ("status", "UP,INVALID"), ("protocol", "HTTP,FTP"), ("sort", "-open_alert_count"), ("extra", "value"),
])
def test_api_012_rejects_invalid_query(field, value):
    with pytest.raises(ValidationError) as error:
        ServiceListQuery.model_validate({field: value})
    assert error.value.errors()[0]["loc"] == (field,)


async def test_api_012_filters_and_sorts_status_before_paginating(inventory, services):
    service, alertmanager = inventory
    service.db.scalars.return_value = Mock(all=Mock(return_value=list(services.values())))

    page = await service.list_services(
        page=2, page_size=1, environment_ids=None, statuses=[ServiceStatus.UP, ServiceStatus.UNKNOWN],
        protocols=None, search_query=None, sort_specs=[("status", "asc"), ("name", "asc")],
    )

    assert [(item.name, item.status) for item in page.items] == [("api-service", ServiceStatus.UP)]
    assert page.items[0].open_alert_count == 0
    assert page.pagination.model_dump() == {"page": 2, "page_size": 1, "total_items": 3, "total_pages": 3}
    expressions = [call.args[0] for call in service.prometheus.query.await_args_list]
    assert len(expressions) == len(set(expressions))
    alertmanager.assert_awaited_once()


async def test_api_012_keeps_inventory_when_monitoring_is_unavailable(inventory, services):
    service, alertmanager = inventory
    service.db.scalars.return_value = Mock(all=Mock(return_value=[services["web"]]))
    service.prometheus.query.side_effect = TimeoutError()
    alertmanager.return_value = None

    page = await service.list_services(
        page=1, page_size=20, environment_ids=None, statuses=None, protocols=None,
        search_query=None, sort_specs=[("name", "asc")],
    )

    item, = page.items
    assert item.id == services["web"].id
    assert item.status is ServiceStatus.UNKNOWN and item.open_alert_count is None
    assert {warning.code for warning in page.warnings} == {"PROMETHEUS_UNAVAILABLE", "ALERTMANAGER_UNAVAILABLE"}


async def test_api_013_builds_detail_with_linked_resources_and_alerts(inventory, services):
    service, alertmanager = inventory
    web = services["web"]
    history = AlertHistory(
        id=uuid4(), fingerprint="0011223344556677", alertname="HighLatency", severity="WARNING", status="RESOLVED",
        service_id=web.id, instance="local-host", summary="Slow probe", starts_at=TIMESTAMP, ends_at=TIMESTAMP,
        created_at=TIMESTAMP, labels={}, annotations={},
    )
    service.db.scalars.side_effect = [Mock(all=Mock(return_value=rows)) for rows in ([web], [history])]

    detail, warnings = await service.get_service_by_id(service_id=web.id)

    assert warnings == []
    assert detail.id == web.id and detail.status is ServiceStatus.UP
    assert detail.open_alert_count == 0
    assert [(node.id, node.status) for node in detail.nodes] == [(web.nodes[0].id, NodeStatus.UP)]
    assert [(container.id, container.status) for container in detail.containers] == [
        (web.containers[0].id, ContainerStatus.RUNNING),
    ]
    assert [alert.id for alert in detail.alerts] == [history.id]
    assert detail.model_dump(mode="json")["created_at"] == "2026-12-15T01:00:00Z"
    assert service.db.scalars.await_count == 2
    alertmanager.assert_awaited_once()


async def test_api_013_returns_empty_mapping_without_probe(inventory, services):
    service, _ = inventory
    external = services["external"]
    service.db.scalars.side_effect = [Mock(all=Mock(return_value=rows)) for rows in ([external], [])]

    detail, warnings = await service.get_service_by_id(service_id=external.id)

    assert warnings == []
    assert detail.id == external.id
    assert detail.status is ServiceStatus.UNKNOWN
    assert detail.nodes == detail.containers == detail.alerts == []
    service.prometheus.query.assert_not_awaited()


async def test_api_013_missing_service_stops_before_loading_alerts_or_telemetry(inventory):
    service, alertmanager = inventory
    service.db.scalars.return_value = Mock(all=Mock(return_value=[]))

    with pytest.raises(ResourceNotFoundError) as error:
        await service.get_service_by_id(service_id=uuid4())

    assert (error.value.status_code, error.value.code) == (404, "NOT_FOUND")
    service.db.scalars.assert_awaited_once()
    service.prometheus.query.assert_not_awaited()
    alertmanager.assert_not_awaited()
