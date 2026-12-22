from datetime import UTC, datetime

from app.integrations.prometheus.client import PrometheusClient
from app.models.infrastructure import Node
from app.schemas.metrics import (
    NODE_METRIC_UNITS, InstantMetricsQuery, InstantMetricsResponse,
    RangeMetricsQuery, RangeMetricsResponse,
)
from app.services.metrics import fetch_metrics, fetch_range_metrics, instant_value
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


async def instant_metrics(
    node: Node, params: InstantMetricsQuery, client: PrometheusClient,
) -> InstantMetricsResponse:
    # Evaluate all selectors at one instant, even across a scrape boundary.
    evaluated_at = datetime.now(UTC)
    results = await fetch_metrics(node_expressions(node.node_id), params.metric_keys, client.query, evaluated_at)
    metrics = {}
    for key, samples in results:
        # Each expression aggregates the selected node into a single series.
        sample = samples[0] if samples else None
        metrics[key] = instant_value(NODE_METRIC_UNITS[key], sample)
    return InstantMetricsResponse(target_id=node.id, target_type="node", metrics=metrics)


async def range_metrics(
    node: Node, params: RangeMetricsQuery, client: PrometheusClient,
) -> RangeMetricsResponse:
    return await fetch_range_metrics(
        client, params, node_expressions(node.node_id), target_id=node.id, target_type="node",
    )
