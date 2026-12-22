
import asyncio
import json
import re
import time

import httpx

from app.core.config import settings
from app.integrations.prometheus.client import PrometheusClient, PrometheusError, Sample, TimeSeries
from app.schemas.common import WarningItem
from app.schemas.enums import ContainerStatus, NodeStatus, ServiceStatus

FRESHNESS_SECONDS = 120
DOCKER_CGROUP_ID = re.compile(r"(?:^|/)(?:docker-)?([a-f0-9]{64})(?:\.scope)?$")


def node_job_matcher(node_id: str | None = None) -> str:
    regex = json.dumps(settings.PROMETHEUS_NODE_JOB_REGEX, ensure_ascii=False)
    if node_id is not None:
        return f"job=~{regex},node_id={json.dumps(node_id, ensure_ascii=False)}"
    return f"job=~{regex}"


def node_metric_queries(node_id: str | None = None) -> tuple[str, str]:
    job = node_job_matcher(node_id)
    cpu = (
        '100 * (1 - avg by (node_id, instance) '
        f'(rate(node_cpu_seconds_total{{{job},mode="idle"}}[5m])))'
    )
    memory = (
        f'100 * (1 - node_memory_MemAvailable_bytes{{{job}}} '
        f'/ node_memory_MemTotal_bytes{{{job}}})'
    )
    return cpu, memory


def node_key(sample: Sample | TimeSeries) -> str | None:
    return sample.labels.get("node_id") or sample.labels.get("instance")


def _container_cpu_query(selectors: list[str]) -> str:
    rates = []
    for labels in selectors:
        cpu = f"container_cpu_usage_seconds_total{{{labels}}}"
        rates.append(f"(rate({cpu}[5m]) and (time() - timestamp({cpu}) <= {FRESHNESS_SECONDS}))")
    return '100 * sum by (node_id, instance, runtime_id, container_id, id) (' + ' or '.join(rates) + ')'


def container_expressions(node_id: str, runtime_id: str) -> dict[str, str]:
    # cAdvisor can expose the runtime as a label or embed it in a Docker cgroup path.
    base = f'job="cadvisor",node_id={json.dumps(node_id, ensure_ascii=False)}'
    runtime = json.dumps(runtime_id, ensure_ascii=False)
    selectors = [f"{base},runtime_id={runtime}", f"{base},container_id={runtime}"]
    if re.fullmatch(r"[a-f0-9]{64}", runtime_id):
        cgroup = rf"(.*/)?(docker-)?{runtime_id}(\.scope)?"
        selectors.append(f"{base},id=~{json.dumps(cgroup)}")
    memory = []
    for labels in selectors:
        ram = f"container_memory_working_set_bytes{{{labels}}}"
        memory.append(f"({ram} and (time() - timestamp({ram}) <= {FRESHNESS_SECONDS}))")
    return {
        "container_cpu_usage_percent": _container_cpu_query(selectors),
        "container_memory_usage_bytes": " or ".join(memory),
    }


def container_key(sample: Sample | TimeSeries) -> tuple[str, str] | None:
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
        self.first_error: Exception | None = None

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
        except (PrometheusError, httpx.HTTPError, TimeoutError) as exc:
            if not self.warnings:
                self.first_error = exc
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
        cpu = _container_cpu_query(['job="cadvisor"'])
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
