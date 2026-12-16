
import asyncio
import json
import math
import re
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.schemas.common import WarningItem
from app.schemas.enums import ContainerStatus, NodeStatus, ServiceStatus

FRESHNESS_SECONDS = 120
DOCKER_CGROUP_ID = re.compile(r"(?:^|/)(?:docker-)?([a-f0-9]{64})(?:\.scope)?$")


def node_job_matcher() -> str:
    regex = json.dumps(settings.PROMETHEUS_NODE_JOB_REGEX, ensure_ascii=False)
    return f"job=~{regex}"


def node_metric_queries() -> tuple[str, str]:
    job = node_job_matcher()
    cpu = (
        '100 * (1 - avg by (node_id, instance) '
        f'(rate(node_cpu_seconds_total{{{job},mode="idle"}}[5m])))'
    )
    memory = (
        f'100 * (1 - node_memory_MemAvailable_bytes{{{job}}} '
        f'/ node_memory_MemTotal_bytes{{{job}}})'
    )
    return cpu, memory


@dataclass(frozen=True)
class Sample:
    labels: dict[str, str]
    timestamp: float
    value: float


class PrometheusClient:
    async def query(self, expression: str, at: float) -> list[Sample]:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/query",
                params={"query": expression, "time": at},
            )
            response.raise_for_status()
        payload = response.json()
        if payload["status"] != "success":
            raise ValueError("Prometheus query failed")
        data = payload["data"]
        if data["resultType"] not in {"matrix", "vector"}:
            raise ValueError("Expected Prometheus time series")
        samples = []
        for series in data["result"]:
            timestamp, value = series["values"][-1] if "values" in series else series["value"]
            timestamp, value = float(timestamp), float(value)
            if math.isfinite(timestamp) and math.isfinite(value):
                samples.append(Sample(series["metric"], timestamp, value))
        return samples


def node_key(sample: Sample) -> str | None:
    return sample.labels.get("node_id") or sample.labels.get("instance")


def container_key(sample: Sample) -> tuple[str, str] | None:
    node = node_key(sample)
    runtime = sample.labels.get("runtime_id") or sample.labels.get("container_id")
    if not runtime:
        match = DOCKER_CGROUP_ID.search(sample.labels.get("id", ""))
        runtime = match.group(1) if match else None
    return (node, runtime) if node and runtime else None


def active_container_key(sample: Sample) -> tuple[str, str] | None:
    return container_key(sample) if sample.value == 1 else None


def environment_label(labels: dict[str, str]) -> str:
    return (labels.get("environment_id") or labels.get("environment") or labels.get("env") or "").casefold()


def service_key(sample: Sample) -> str | tuple[str, str] | None:
    if service_id := sample.labels.get("service_id"):
        return service_id.casefold()
    if endpoint := sample.labels.get("instance"):
        return environment_label(sample.labels), endpoint
    return None


class NodeTelemetry:
    def __init__(self, client: PrometheusClient):
        self.client = client
        self.at = time.time()
        self.warnings: list[WarningItem] = []

    def fresh(self, timestamp: float) -> bool:
        return 0 <= self.at - timestamp <= FRESHNESS_SECONDS

    async def fetch(self, expression: str, key=node_key, *, raw=True, keys=None):
        # Range selectors preserve the original scrape timestamp. The extra
        # second keeps the inclusive freshness boundary inside the range.
        query = f"{expression}[121s]" if raw else expression
        try:
            samples = await self.client.query(query, self.at)
            indexed = {}
            for sample in samples:
                identity = key(sample)
                if not identity or (keys is not None and identity not in keys):
                    continue
                previous = indexed.get(identity)
                if (not raw or self.fresh(sample.timestamp)) and (
                    previous is None
                    or (sample.timestamp, sample.value, sorted(sample.labels.items()))
                    > (previous.timestamp, previous.value, sorted(previous.labels.items()))
                ):
                    indexed[identity] = sample
            return indexed
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            if not self.warnings:
                self.warnings.append(WarningItem(
                    code="PROMETHEUS_UNAVAILABLE",
                    message="Không truy vấn được dữ liệu giám sát từ Prometheus.",
                ))
            return None

    async def nodes(self):
        return await self.fetch(f'up{{{node_job_matcher()}}}')

    async def metrics(self, keys):
        cpu, memory = node_metric_queries()
        return await asyncio.gather(
            self.fetch(cpu, raw=False, keys=keys),
            self.fetch(memory, raw=False, keys=keys),
        )

    async def container_metrics(self, keys: set[tuple[str, str]]):
        cpu_series = 'container_cpu_usage_seconds_total{job="cadvisor"}'
        cpu = (
            '100 * sum by (node_id, instance, runtime_id, container_id, id) ('
            f'rate({cpu_series}[5m]) and (time() - timestamp({cpu_series}) <= {FRESHNESS_SECONDS}))'
        )
        memory = 'container_memory_working_set_bytes{job="cadvisor"}'
        return await asyncio.gather(
            self.fetch(cpu, container_key, raw=False, keys=keys),
            self.fetch(memory, container_key, keys=keys),
        )

    async def containers(self):
        return await asyncio.gather(
            self.fetch("container_last_seen", container_key),
            self.fetch("container_runtime_state", active_container_key),
            self.fetch('up{job="cadvisor"}'),
        )

    async def probes(self):
        success = self.fetch("probe_success", service_key)
        if settings.SERVICE_LATENCY_WARNING_MS is None:
            return await success, {}
        return await asyncio.gather(success, self.fetch("probe_duration_seconds", service_key))

    @staticmethod
    def node_status(samples, node_id):
        sample = (samples or {}).get(node_id)
        return {1: NodeStatus.UP, 0: NodeStatus.DOWN}.get(
            sample.value if sample else None, NodeStatus.UNKNOWN
        )

    def container_status(self, samples, node, container):
        seen, states, exporters = samples
        if node != NodeStatus.UP or seen is None or states is None:
            return ContainerStatus.UNKNOWN
        last_seen, state = seen.get(container), states.get(container)
        if state:
            runtime = state.labels.get("state", "").upper()
            if runtime == "RUNNING":
                if last_seen and self.fresh(last_seen.value):
                    return ContainerStatus.RUNNING
            elif runtime in ContainerStatus.__members__:
                return ContainerStatus[runtime]
        exporter = (exporters or {}).get(container[0])
        if exporter and exporter.value == 1 and (last_seen is None or not self.fresh(last_seen.value)):
            return ContainerStatus.EXITED
        return ContainerStatus.UNKNOWN

    @staticmethod
    def service_status(resources, probe_configured, probe, latency):
        if probe and probe.value == 0:
            return ServiceStatus.DOWN
        failures = {NodeStatus.DOWN, ContainerStatus.EXITED}
        if resources and all(status in failures for status in resources):
            return ServiceStatus.DOWN
        if probe_configured and (probe is None or probe.value != 1):
            return ServiceStatus.UNKNOWN
        threshold = settings.SERVICE_LATENCY_WARNING_MS
        if probe and (
            any(status in failures for status in resources)
            or (latency and threshold is not None and latency.value * 1000 > threshold)
        ):
            return ServiceStatus.DEGRADED
        if (resources or probe) and all(
            status in {NodeStatus.UP, ContainerStatus.RUNNING} for status in resources
        ):
            return ServiceStatus.UP
        return ServiceStatus.UNKNOWN
