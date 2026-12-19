import asyncio
from datetime import UTC, datetime, timedelta

from app.core.exceptions import ServiceUnavailableError, UpstreamTimeoutError
from app.integrations.prometheus.client import PrometheusClient, PrometheusError, PrometheusTimeoutError
from app.models.infrastructure import Node
from app.schemas.metrics import (
    NODE_METRIC_UNITS, InstantMetricsQuery, InstantMetricsResponse, InstantMetricValue,
    MetricSeries, RangeMetricsQuery, RangeMetricsResponse, TimeSeriesPoint,
)
from app.services.node_telemetry import node_job_matcher, node_metric_queries


def node_expressions(node_id: str) -> dict[str, str]:
    labels = node_job_matcher(node_id)
    root = f'{labels},mountpoint="/"'
    network = f'{labels},device!~"lo|veth.*|br-.*|docker0"'
    cpu, memory = node_metric_queries(node_id)
    return {
        "cpu_usage_percent": f"avg({cpu})",
        "memory_usage_percent": f"avg({memory})",
        "disk_usage_percent": (
            f"max(100 * (1 - node_filesystem_free_bytes{{{root}}} / node_filesystem_size_bytes{{{root}}}))"
        ),
        "network_receive_bytes_per_sec": f"sum(rate(node_network_receive_bytes_total{{{network}}}[5m]))",
        "network_transmit_bytes_per_sec": f"sum(rate(node_network_transmit_bytes_total{{{network}}}[5m]))",
        "disk_read_bytes_per_sec": f"sum(rate(node_disk_read_bytes_total{{{labels}}}[5m]))",
        "disk_write_bytes_per_sec": f"sum(rate(node_disk_written_bytes_total{{{labels}}}[5m]))",
        "temperature_celsius": f"max(node_hwmon_temp_celsius{{{labels}}})",
    }


async def _fetch(node: Node, keys: list[str], query, *args):
    expressions = node_expressions(node.node_id)
    try:
        results = await asyncio.gather(*(query(expressions[key], *args) for key in keys))
    except (PrometheusTimeoutError, TimeoutError) as exc:
        raise UpstreamTimeoutError() from exc
    except PrometheusError as exc:
        raise ServiceUnavailableError() from exc
    return zip(keys, results, strict=True)


async def instant_metrics(
    node: Node, params: InstantMetricsQuery, client: PrometheusClient,
) -> InstantMetricsResponse:
    # Evaluate all selectors at one instant, even across a scrape boundary.
    evaluated_at = datetime.now(UTC)
    results = await _fetch(node, params.metric_keys, client.query, evaluated_at)
    metrics = {}
    for key, samples in results:
        # Each expression aggregates the selected node into a single series.
        sample = samples[0] if samples else None
        metrics[key] = InstantMetricValue(
            unit=NODE_METRIC_UNITS[key],
            value=sample.value if sample else None,
            timestamp=sample.collected_at if sample else None,
        )
    return InstantMetricsResponse(target_id=node.id, target_type="node", metrics=metrics)


async def range_metrics(
    node: Node, params: RangeMetricsQuery, client: PrometheusClient,
) -> RangeMetricsResponse:
    step = params.step_seconds
    timestamps = [params.from_time + timedelta(seconds=i * step) for i in range(params.points)]
    # Prometheus includes its end time. Only request the last point strictly before "to".
    results = await _fetch(
        node, params.metric_keys, client.query_range, timestamps[0], timestamps[-1], step,
    )
    series = []
    for key, rows in results:
        samples = rows[0].samples if rows else []
        # Filter before rounding to Prometheus millisecond precision. A fractional
        # end time must never overwrite the preceding point.
        values_by_ms = {
            round((s.collected_at - params.from_time).total_seconds() * 1000): s.value
            for s in samples
            if params.from_time <= s.collected_at < params.to_time
        }
        series.append(MetricSeries(
            metric=key, unit=NODE_METRIC_UNITS[key],
            points=[
                TimeSeriesPoint(timestamp=timestamp, value=values_by_ms.get(i * step * 1000))
                for i, timestamp in enumerate(timestamps)
            ],
        ))
    return RangeMetricsResponse(
        target_id=node.id, target_type="node", from_time=params.from_time, to_time=params.to_time,
        step_seconds=step, series=series,
    )
