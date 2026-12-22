from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppValidationError, ResourceNotFoundError
from app.integrations.prometheus.client import TimeSeries
from app.models.infrastructure import Container, Node
from app.schemas.container import ContainerItem, ContainerListQuery
from app.schemas.enums import ContainerStatus, NodeStatus
from app.schemas.metrics import ContainerInstantMetricsQuery, ContainerRangeMetricsQuery
from app.services.container_service import ContainerService
from app.services.node_telemetry import NodeTelemetry, PrometheusClient, Sample
from app.utils.query_parser import parse_enum_list, parse_uuid_list, validate_include_param, validate_sort_param

RUNTIME_ID = "a" * 64


@pytest.fixture(scope="session")
def setup_database():
    """Override the integration database fixture for these unit tests."""


@pytest.fixture
def containers():
    timestamp = datetime.fromisoformat("2026-12-14T08:00:00+07:00")
    rows = []
    for code in ("local", "cloud"):
        node = Node(id=uuid4(), node_id=code, hostname=f"{code}-host")
        rows.append(Container(
            id=uuid4(),
            node_id=node.id,
            node=node,
            name=f"{code}-worker",
            runtime_id=RUNTIME_ID,
            started_at=timestamp,
            created_at=timestamp,
            updated_at=timestamp,
        ))
    return rows


@pytest.fixture
def service(containers):
    db = AsyncMock(spec=AsyncSession)
    db.scalars.return_value = Mock(all=Mock(return_value=containers))
    prometheus = AsyncMock(spec=PrometheusClient)
    prometheus.query.return_value = []
    return ContainerService(db, prometheus)


def test_parse_container_list_query():
    first, second = uuid4(), uuid4()
    query = ContainerListQuery(
        node_id=f"{first}, {second}",
        status="RUNNING,PAUSED",
        sort="-started_at,name",
        include="latest_metrics",
    )

    assert (query.page, query.page_size) == (1, 20)
    assert parse_uuid_list(query.node_id, "node_id") == [first, second]
    assert parse_enum_list(query.status, ContainerStatus, "status") == [ContainerStatus.RUNNING, ContainerStatus.PAUSED]
    assert validate_sort_param(query.sort, {"name", "status", "started_at"}) == [("started_at", "desc"), ("name", "asc")]
    assert validate_include_param(query.include, {"latest_metrics"}) == {"latest_metrics"}


@pytest.mark.parametrize("field", ("node_id", "environment_id"))
def test_invalid_uuid_list_reports_filter_field(field):
    with pytest.raises(AppValidationError) as error:
        parse_uuid_list(f"{uuid4()},invalid", field)

    assert error.value.status_code == 422
    assert error.value.details[0]["field"] == field


def test_container_item_rejects_unknown_status(containers):
    with pytest.raises(ValidationError) as error:
        ContainerItem.model_validate({**vars(containers[0]), "status": "running"})

    assert error.value.errors()[0]["loc"] == ("status",)


@pytest.mark.parametrize(
    ("heartbeat_age", "exporter_up", "expected"),
    (
        (120, 1, ContainerStatus.RUNNING),
        (120.5, 1, ContainerStatus.EXITED),
        (None, 0, ContainerStatus.UNKNOWN),
    ),
)
def test_container_status_with_stale_or_missing_heartbeat(heartbeat_age, exporter_up, expected):
    telemetry = NodeTelemetry(AsyncMock(spec=PrometheusClient))
    key = ("local", RUNTIME_ID)
    if heartbeat_age is None:
        seen, states = {}, {}
    else:
        seen = {key: Sample({}, telemetry.at, telemetry.at - heartbeat_age)}
        states = {key: Sample({"state": "running"}, telemetry.at, 1)}
    exporters = {"local": Sample({}, telemetry.at, exporter_up)}

    assert telemetry.container_status((seen, states, exporters), NodeStatus.UP, key) is expected


async def test_latest_metrics_match_node_and_runtime_and_omit_stale_samples(service):
    def query(expression, at):
        local = {"node_id": "local", "id": f"/docker/{RUNTIME_ID}"}
        cloud = {"node_id": "cloud", "container_id": RUNTIME_ID}
        if "container_cpu_usage_seconds_total" in expression:
            return [Sample(local, at, 20.5), Sample(cloud, at, 145.5)]
        if "container_memory_working_set_bytes" in expression:
            return [Sample(local, at - 1, 0), Sample(cloud, at - 120.5, 65536)]
        return []

    service.prometheus.query.side_effect = query
    result = await service.list_containers(include_latest_metrics=True)

    metrics = {item.name: item.latest_metrics for item in result.items}
    assert result.warnings == []
    assert result.pagination.total_items == 2
    assert metrics["local-worker"].cpu_usage_percent == 20.5
    assert metrics["local-worker"].memory_usage_bytes == 0
    assert metrics["cloud-worker"].cpu_usage_percent == 145.5
    assert metrics["cloud-worker"].memory_usage_bytes is None
    assert metrics["local-worker"].model_dump(mode="json")["collected_at"].endswith("Z")


async def test_instant_metrics_keep_cpu_when_ram_missing(service, containers):
    def query(expression, at):
        if "container_cpu_usage_seconds_total" in expression:
            labels = {"node_id": "local", "runtime_id": RUNTIME_ID}
            return [Sample(labels, at.timestamp(), 12.5)]
        return []

    service.prometheus.query.side_effect = query
    result = await service.instant_metrics(containers[0].id, ContainerInstantMetricsQuery())
    assert result.metrics["container_cpu_usage_percent"].value == 12.5
    assert result.metrics["container_memory_usage_bytes"].value is None
    assert result.metrics["container_memory_usage_bytes"].timestamp is None


async def test_range_merges_matching_series_only(service, containers):
    query = ContainerRangeMetricsQuery.model_validate({
        "metrics": "container_memory_usage_bytes", "step": "15s",
        "from": "2026-12-19T02:00:00Z", "to": "2026-12-19T02:00:30.000100Z",
    })
    start = query.from_time.timestamp()

    def series(labels, points):
        return TimeSeries(labels, [Sample(labels, start + offset, value) for offset, value in points])

    service.prometheus.query_range.return_value = [
        series({"node_id": "local", "runtime_id": RUNTIME_ID}, [(0, 0)]),
        series({"node_id": "local", "id": f"/docker/{RUNTIME_ID}"}, [(30, 512), (30.0001, 999)]),
        series({"node_id": "cloud", "runtime_id": RUNTIME_ID}, [(15, 999)]),
        series({"node_id": "local", "container_id": "other"}, [(0, 999)]),
    ]
    result = await service.range_metrics(containers[0].id, query)
    assert len(result.series) == 1
    assert [p.value for p in result.series[0].points] == [0, None, 512]
    service.prometheus.query.assert_not_awaited()
    service.prometheus.query_range.assert_awaited_once()
    expression, first, last, step = service.prometheus.query_range.await_args.args
    assert "container_memory_working_set_bytes" in expression
    assert (first, last, step) == (query.from_time, query.from_time + timedelta(seconds=30), 15)


async def test_container_list_keeps_inventory_on_prometheus_timeout(service, containers):
    service.prometheus.query.side_effect = TimeoutError()

    result = await service.list_containers(include_latest_metrics=True)

    assert {item.id for item in result.items} == {row.id for row in containers}
    assert {item.status for item in result.items} == {ContainerStatus.UNKNOWN}
    assert all(item.model_dump(exclude_unset=True)["latest_metrics"] is None for item in result.items)
    assert [warning.code for warning in result.warnings] == ["PROMETHEUS_UNAVAILABLE"]


async def test_container_detail_returns_host_summary_and_utc_timestamps(service, containers):
    target = containers[1]
    service.db.scalars.return_value.all.return_value = [target]

    detail, warnings = await service.get_container_by_id(container_id=target.id)

    assert warnings == []
    assert detail.id == target.id
    assert detail.status is ContainerStatus.UNKNOWN
    output = detail.model_dump(mode="json")
    assert output["node"] == {
        "id": str(target.node_id),
        "node_id": "cloud",
        "hostname": "cloud-host",
        "status": "UNKNOWN",
    }
    assert output["started_at"] == "2026-12-14T01:00:00Z"


async def test_container_detail_missing_uuid_returns_not_found(service):
    service.db.scalars.return_value.all.return_value = []

    with pytest.raises(ResourceNotFoundError) as error:
        await service.get_container_by_id(container_id=uuid4())

    assert (error.value.status_code, error.value.code) == (404, "NOT_FOUND")
    service.prometheus.query.assert_not_awaited()
