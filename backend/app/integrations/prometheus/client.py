import math
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from app.core.config import settings


class PrometheusError(Exception):
    """Prometheus is unreachable or returned an unsuccessful or invalid response."""


class PrometheusTimeoutError(PrometheusError):
    """The request exceeded the configured timeout."""


@dataclass(frozen=True)
class Sample:
    labels: dict[str, str]
    timestamp: float  # Unix seconds used for telemetry freshness checks
    value: float
    collected_at: datetime = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "collected_at", datetime.fromtimestamp(self.timestamp, UTC))


@dataclass(frozen=True)
class TimeSeries:
    labels: dict[str, str]
    samples: list[Sample]


def _unix_seconds(value: datetime | float) -> float:
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError("Prometheus query times must be timezone-aware")
        return value.timestamp()
    if not math.isfinite(value):
        raise ValueError("Prometheus query times must be finite")
    return value


def _parse_series(payload: dict, *, instant: bool) -> list[TimeSeries]:
    data = payload["data"]
    kind = data["resultType"]
    if kind != "matrix" and not (instant and kind == "vector"):
        raise PrometheusError(f"Unexpected Prometheus result type: {kind}")
    if not isinstance(data["result"], list):
        raise PrometheusError("Invalid Prometheus result")

    result = []
    for series in data["result"]:
        labels = series["metric"]
        points = series["values"] if kind == "matrix" else [series["value"]]
        if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
            raise PrometheusError("Invalid Prometheus labels")
        if not isinstance(points, list):
            raise PrometheusError("Invalid Prometheus series")
        # An instant range selector (e.g. up[121s]) carries raw scrape times.
        # Never substitute an older sample when the newest one is non-finite.
        samples = []
        if instant:
            points = points[-1:]
        for point in points:
            if not isinstance(point, list):
                raise PrometheusError("Invalid Prometheus sample")
            timestamp, value = map(float, point)
            if math.isfinite(timestamp) and math.isfinite(value):
                samples.append(Sample(labels, timestamp, value))
        if samples:
            result.append(TimeSeries(labels, samples))
    return result


class PrometheusClient:
    async def query(self, expression: str, at: datetime | float | None = None) -> list[Sample]:
        """Return the latest sample per series at the given time (default: now)."""
        params: dict[str, str | float] = {"query": expression}
        if at is not None:
            params["time"] = _unix_seconds(at)
        series = await self._request("query", params)
        return [item.samples[0] for item in series]

    async def query_range(
        self,
        expression: str,
        start: datetime | float,
        end: datetime | float,
        step: str | float,
    ) -> list[TimeSeries]:
        """Return samples grouped by series. Step is in seconds or a duration like '1m'."""
        start, end = _unix_seconds(start), _unix_seconds(end)
        if start > end:
            raise ValueError("start must be at or before end")
        if isinstance(step, str):
            if not step.strip():
                raise ValueError("step must not be empty")
        elif not math.isfinite(step) or step <= 0:
            raise ValueError("step must be positive and finite")
        return await self._request(
            "query_range", {"query": expression, "start": start, "end": end, "step": step}
        )

    async def _request(self, endpoint: str, params: dict[str, str | float]) -> list[TimeSeries]:
        url = f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/{endpoint}"
        try:
            async with httpx.AsyncClient(timeout=settings.PROMETHEUS_TIMEOUT_SECONDS) as client:
                response = await client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise PrometheusTimeoutError(f"Prometheus {endpoint} timed out") from exc
        except (httpx.RequestError, httpx.InvalidURL) as exc:
            raise PrometheusError(f"Prometheus {endpoint} request failed") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise PrometheusError(f"Invalid Prometheus JSON (HTTP {response.status_code})") from exc
        if isinstance(payload, dict) and payload.get("status") == "error":
            message = payload.get("error", "Prometheus query failed")
            if payload.get("errorType") == "timeout":
                raise PrometheusTimeoutError(message)
            raise PrometheusError(message)
        if not response.is_success:
            raise PrometheusError(f"Prometheus returned HTTP {response.status_code}")
        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise PrometheusError("Invalid Prometheus response")
        try:
            return _parse_series(payload, instant=endpoint == "query")
        except (KeyError, ValueError, TypeError, OverflowError, OSError) as exc:
            raise PrometheusError("Invalid Prometheus response") from exc
