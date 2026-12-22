import asyncio
from collections.abc import Callable
from datetime import timedelta
from typing import Literal
from uuid import UUID

from app.core.exceptions import ServiceUnavailableError, UpstreamTimeoutError
from app.integrations.prometheus.client import (
    PrometheusClient, PrometheusError, PrometheusTimeoutError, Sample, TimeSeries,
)
from app.schemas.metrics import (
    InstantMetricValue, MetricSeries, RangeMetricsQuery, RangeMetricsResponse, TimeSeriesPoint,
)


async def fetch_metrics(expressions: dict[str, str], keys: list[str], query, *args):
    """Monitoring requests fail on upstream errors, unlike inventory enrichment."""
    try:
        results = await asyncio.gather(*(query(expressions[key], *args) for key in keys))
    except (PrometheusTimeoutError, TimeoutError) as exc:
        raise UpstreamTimeoutError() from exc
    except PrometheusError as exc:
        raise ServiceUnavailableError() from exc
    return zip(keys, results, strict=True)


def instant_value(unit: str, sample: Sample | None) -> InstantMetricValue:
    return InstantMetricValue(
        unit=unit,
        value=sample.value if sample else None,
        timestamp=sample.collected_at if sample else None,
    )


async def fetch_range_metrics(
    client: PrometheusClient, params: RangeMetricsQuery, expressions: dict[str, str],
    *, target_id: UUID, target_type: Literal["node", "container"],
    matches: Callable[[TimeSeries], bool] | None = None,
) -> RangeMetricsResponse:
    step = params.step_seconds
    timestamps = [params.from_time + timedelta(seconds=i * step) for i in range(params.points)]
    # Prometheus includes its end time. Request the last grid point strictly before "to".
    results = await fetch_metrics(
        expressions, params.metric_keys, client.query_range, timestamps[0], timestamps[-1], step,
    )
    series = []
    for key, rows in results:
        # Node queries aggregate to one row. cAdvisor labels can change during the window.
        selected = filter(matches, rows) if matches is not None else rows[:1]
        # Check the exclusive boundary before rounding to Prometheus millisecond precision.
        values_by_ms = {
            round((s.collected_at - params.from_time).total_seconds() * 1000): s.value
            for row in selected
            for s in row.samples
            if params.from_time <= s.collected_at < params.to_time
        }
        series.append(MetricSeries(
            metric=key, unit=params.units[key],
            points=[
                TimeSeriesPoint(timestamp=timestamp, value=values_by_ms.get(i * step * 1000))
                for i, timestamp in enumerate(timestamps)
            ],
        ))
    return RangeMetricsResponse(
        target_id=target_id, target_type=target_type, from_time=params.from_time, to_time=params.to_time,
        step_seconds=step, series=series,
    )
