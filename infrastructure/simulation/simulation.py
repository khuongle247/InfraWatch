import bisect
import csv
import ipaddress
import json
import logging
import math
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Mapping, Sequence
from urllib.parse import urlsplit

if __package__:
    from .baseline import load_baseline_snapshot
else:
    from baseline import load_baseline_snapshot


DEFAULT_DATA_FILE = "/datasets/google-cluster/data-public/normalized.csv"
DEFAULT_DISK_PRESSURE_FILE = "/var/tmp/infrawatch-chaos-disk-pressure.bin"
MAX_REPLAY_SAMPLES = 100_000
MAX_CONTROL_BODY_BYTES = 4096
MIN_FAULT_DURATION_SECONDS = 15
MAX_FAULT_DURATION_SECONDS = 300
START_TIME = time.monotonic()
WORKLOAD_METRICS = {
    "cpu_usage": (
        "infrawatch_simulation_workload_cpu_usage",
        "Google Cluster aggregate CPU usage in source units, not per-entity CPU telemetry.",
    ),
    "memory_usage": (
        "infrawatch_simulation_workload_memory_usage",
        "Google Cluster aggregate memory usage in source units, not bytes or per-entity memory telemetry.",
    ),
    "nab_disk_write_bytes_peak": (
        "infrawatch_simulation_nab_disk_write_bytes_peak",
        "Peak sample of the historical NAB AWS CloudWatch disk-write series in each normalized replay interval.",
    ),
    "nab_network_in_bytes_peak": (
        "infrawatch_simulation_nab_network_in_bytes_peak",
        "Peak sample of the historical NAB AWS CloudWatch network-in series in each normalized replay interval.",
    ),
    "log_event_count": (
        "infrawatch_simulation_loghub_event_count",
        "LogHub events assigned to this normalized replay interval.",
    ),
    "log_warning_count": (
        "infrawatch_simulation_loghub_warning_count",
        "LogHub warning-level events assigned to this normalized replay interval.",
    ),
    "log_error_count": (
        "infrawatch_simulation_loghub_error_count",
        "LogHub error-level events assigned to this normalized replay interval.",
    ),
    "log_fatal_count": (
        "infrawatch_simulation_loghub_fatal_count",
        "LogHub fatal-level events assigned to this normalized replay interval.",
    ),
    "log_anomaly_count": (
        "infrawatch_simulation_loghub_anomaly_count",
        "BGL LogHub events with a non-empty anomaly label assigned to this normalized replay interval.",
    ),
    "http_request_count": (
        "infrawatch_simulation_loghub_http_request_count",
        "OpenStack LogHub requests with a parsed HTTP status assigned to this normalized replay interval.",
    ),
    "http_4xx_count": (
        "infrawatch_simulation_loghub_http_4xx_count",
        "OpenStack LogHub requests with an HTTP 4xx status assigned to this normalized replay interval.",
    ),
    "http_5xx_count": (
        "infrawatch_simulation_loghub_http_5xx_count",
        "OpenStack LogHub requests with an HTTP 5xx status assigned to this normalized replay interval.",
    ),
    "http_latency_seconds": (
        "infrawatch_simulation_loghub_http_latency_seconds",
        "Average response latency parsed from OpenStack LogHub requests in this normalized replay interval.",
    ),
}
REPLAY_FIELDS = set(WORKLOAD_METRICS)
PROFILE_SCENARIOS = {
    "cloud_instance": {"healthy", "instance-unavailable"},
    "dc_node": {"healthy", "node-unavailable"},
}
FAULT_FIELDS = {
    "cpu": {"cpu_usage"},
    "memory": {"memory_usage"},
    "log_error": {"log_error_count"},
    "http_5xx": {"http_5xx_count", "http_request_count"},
    "http_latency": {"http_latency_seconds"},
    "disk_write": {"nab_disk_write_bytes_peak"},
    "network_in": {"nab_network_in_bytes_peak"},
    "log_fatal": {"log_fatal_count"},
    "log_anomaly": {"log_anomaly_count"},
}
PROFILE_FAULTS = {
    "cloud_instance": {
        "cpu",
        "memory",
        "log_error",
        "http_5xx",
        "http_latency",
        "disk_write",
        "network_in",
    },
    "dc_node": {"cpu", "memory", "log_error", "log_fatal", "log_anomaly"},
}
DOMAIN_FAULTS = {
    "cloud_instance": ("SIMULATION_ZONE", "SIMULATION_UNAVAILABLE_ZONE", "zone", "zone-unavailable"),
    "dc_node": ("SIMULATION_RACK", "SIMULATION_UNAVAILABLE_RACK", "rack", "rack-unavailable"),
}


@dataclass(frozen=True)
class Sample:
    timestamp: float
    cpu_usage: float
    memory_usage: float | None = None
    additional_values: Mapping[str, float | None] = field(default_factory=dict)


@dataclass(frozen=True)
class ReplayPosition:
    sample: Sample
    index: int
    eof: bool


@dataclass(frozen=True)
class WorkloadSnapshot:
    cpu_usage: float
    memory_usage: float | None = None
    additional_values: Mapping[str, float | None] = field(default_factory=dict)
    source_timestamp: float | None = None
    sample_index: int | None = None
    eof: bool | None = None


@dataclass(frozen=True)
class FaultOverlay:
    mode: str
    values: Mapping[str, float]
    expires_at: float


class ReplaySeries:
    def __init__(
        self,
        samples: Sequence[Sample],
        speed: float = 1.0,
        started_at: float | None = None,
    ):
        if not samples:
            raise ValueError("Replay CSV contains no samples")
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("SIMULATION_REPLAY_SPEED must be a positive number")

        self.samples = tuple(samples)
        self.timestamps = tuple(sample.timestamp for sample in samples)
        maxima: dict[str, float] = {}
        for sample in samples:
            values = {
                "cpu_usage": sample.cpu_usage,
                "memory_usage": sample.memory_usage,
                **sample.additional_values,
            }
            for field_name, value in values.items():
                if value is not None:
                    maxima[field_name] = max(maxima.get(field_name, value), value)
        self.reference_maxima = maxima
        self.speed = speed
        self.started_at = time.monotonic() if started_at is None else started_at

    @classmethod
    def from_csv(
        cls,
        path: str | Path,
        speed: float = 1.0,
        started_at: float | None = None,
    ) -> "ReplaySeries":
        samples: list[Sample] = []
        with Path(path).open(newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames is None or not {"timestamp", "cpu_usage"}.issubset(
                reader.fieldnames
            ):
                raise ValueError(
                    "Replay CSV must contain timestamp,cpu_usage columns"
                )
            if len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise ValueError("Replay CSV contains duplicate column names")
            unsupported_columns = set(reader.fieldnames) - {
                "timestamp",
                *REPLAY_FIELDS,
            }
            if unsupported_columns:
                raise ValueError(
                    "Replay CSV contains unsupported columns: "
                    + ", ".join(sorted(unsupported_columns))
                )

            previous_timestamp = -math.inf
            for line_number, row in enumerate(reader, start=2):
                if len(samples) >= MAX_REPLAY_SAMPLES:
                    raise ValueError(
                        f"Replay CSV exceeds {MAX_REPLAY_SAMPLES} samples"
                    )
                try:
                    timestamp = float(row["timestamp"])
                    cpu_usage = float(row["cpu_usage"])
                except (TypeError, ValueError) as error:
                    raise ValueError(
                        f"Replay CSV line {line_number} has invalid timestamp or cpu_usage"
                    ) from error
                if not math.isfinite(cpu_usage) or cpu_usage < 0:
                    raise ValueError(
                        f"Replay CSV line {line_number} cpu_usage must be finite and non-negative"
                    )
                additional_values: dict[str, float | None] = {}
                memory_usage = None
                for field_name in set(reader.fieldnames) & REPLAY_FIELDS:
                    if field_name == "cpu_usage":
                        continue
                    raw_value = row[field_name]
                    try:
                        metric_value = (
                            float(raw_value) if raw_value is not None and raw_value.strip() else None
                        )
                    except ValueError as error:
                        raise ValueError(
                            f"Replay CSV line {line_number} has invalid {field_name}"
                        ) from error
                    if metric_value is not None and (
                        not math.isfinite(metric_value) or metric_value < 0
                    ):
                        raise ValueError(
                            f"Replay CSV line {line_number} {field_name} must be finite and non-negative"
                        )
                    if field_name == "memory_usage":
                        memory_usage = metric_value
                    else:
                        additional_values[field_name] = metric_value
                if not math.isfinite(timestamp) or timestamp < 0:
                    raise ValueError(
                        f"Replay CSV line {line_number} timestamp must be finite and non-negative"
                    )
                if timestamp <= previous_timestamp:
                    raise ValueError(
                        f"Replay CSV line {line_number} timestamps must increase"
                    )
                samples.append(
                    Sample(timestamp, cpu_usage, memory_usage, additional_values)
                )
                previous_timestamp = timestamp

        return cls(samples, speed=speed, started_at=started_at)

    def current(self, now: float | None = None) -> ReplayPosition:
        elapsed = max(
            0.0, (time.monotonic() if now is None else now) - self.started_at
        )
        replay_timestamp = self.timestamps[0] + elapsed * self.speed
        index = max(0, bisect.bisect_right(self.timestamps, replay_timestamp) - 1)
        index = min(index, len(self.samples) - 1)
        return ReplayPosition(
            sample=self.samples[index],
            index=index,
            eof=replay_timestamp >= self.timestamps[-1],
        )


class SimulationService:
    def __init__(
        self,
        node_id: str,
        role: str,
        replay: ReplaySeries | None = None,
        baseline_values: Mapping[str, float | None] | None = None,
        reference_maxima: Mapping[str, float] | None = None,
        profile: str = "cloud_instance",
        scenario: str = "healthy",
        fault_domain: str = "none",
        disk_pressure_file: str | Path = DEFAULT_DISK_PRESSURE_FILE,
        error: str | None = None,
        started_at: float | None = None,
    ):
        self.node_id = node_id
        self.role = role
        self.replay = replay
        self.baseline_values = dict(baseline_values or {})
        self.reference_maxima = dict(reference_maxima or {})
        self.profile = profile
        self.scenario = scenario
        self.fault_domain = fault_domain
        self.disk_pressure_file = Path(disk_pressure_file)
        self.error = error
        self.started_at = time.monotonic() if started_at is None else started_at
        self._fault: FaultOverlay | None = None
        self._fault_lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self.error is None

    @property
    def entity_available(self) -> bool:
        return self.scenario == "healthy"

    def _base_snapshot(self, now: float | None = None) -> WorkloadSnapshot:
        if self.replay is not None:
            position = self.replay.current(now)
            return WorkloadSnapshot(
                cpu_usage=position.sample.cpu_usage,
                memory_usage=position.sample.memory_usage,
                additional_values=position.sample.additional_values,
                source_timestamp=position.sample.timestamp,
                sample_index=position.index,
                eof=position.eof,
            )
        if self.baseline_values.get("cpu_usage") is None:
            raise RuntimeError("Available baseline service has no cpu_usage snapshot")
        additional_values = {
            field_name: value
            for field_name, value in self.baseline_values.items()
            if field_name not in {"cpu_usage", "memory_usage"}
        }
        return WorkloadSnapshot(
            cpu_usage=self.baseline_values["cpu_usage"],
            memory_usage=self.baseline_values.get("memory_usage"),
            additional_values=additional_values,
        )

    def snapshot(self, now: float | None = None) -> WorkloadSnapshot:
        if not self.available:
            raise RuntimeError(f"Simulation service unavailable: {self.error}")
        base = self._base_snapshot(now)
        current_time = time.monotonic() if now is None else now
        with self._fault_lock:
            if self._fault is None:
                return base
            if current_time >= self._fault.expires_at:
                self._fault = None
                return base
            updated = {
                "cpu_usage": base.cpu_usage,
                "memory_usage": base.memory_usage,
                **base.additional_values,
            }
            updated.update(self._fault.values)
        return WorkloadSnapshot(
            cpu_usage=updated["cpu_usage"],
            memory_usage=updated.get("memory_usage"),
            additional_values={
                field_name: value
                for field_name, value in updated.items()
                if field_name not in {"cpu_usage", "memory_usage"}
            },
            source_timestamp=base.source_timestamp,
            sample_index=base.sample_index,
            eof=base.eof,
        )

    def start_fault(self, mode: str, duration: int) -> float:
        if mode not in PROFILE_FAULTS.get(self.profile, set()):
            raise ValueError(f"Fault mode {mode!r} is not valid for {self.profile}")
        if type(duration) is not int or not (
            MIN_FAULT_DURATION_SECONDS <= duration <= MAX_FAULT_DURATION_SECONDS
        ):
            raise ValueError(
                f"Fault duration must be from {MIN_FAULT_DURATION_SECONDS} "
                f"through {MAX_FAULT_DURATION_SECONDS} seconds"
            )

        now = time.monotonic()
        current = self._base_snapshot(now)
        current_values = {
            "cpu_usage": current.cpu_usage,
            "memory_usage": current.memory_usage,
            **current.additional_values,
        }
        fields = FAULT_FIELDS[mode]
        fault_values: dict[str, float] = {}
        for field_name in fields:
            reference = self.reference_maxima.get(field_name)
            if reference is None:
                raise ValueError(f"Fault mode {mode!r} has no reference for {field_name}")
            current_value = current_values.get(field_name)
            peak = max(reference, current_value or 0)
            if field_name.endswith("_count"):
                fault_values[field_name] = math.floor(peak) + 1
            else:
                fault_values[field_name] = peak + max(abs(peak) * 0.25, 1)

        if mode == "http_5xx":
            error_count = fault_values["http_5xx_count"]
            request_reference = self.reference_maxima.get("http_request_count", 0)
            fault_values["http_request_count"] = max(
                request_reference, current_values.get("http_request_count") or 0, error_count
            )

        with self._fault_lock:
            if self._fault is not None and now < self._fault.expires_at:
                raise ValueError("A workload fault is already active on this node")
            if self._fault is not None and now < self._fault.expires_at:
                raise ValueError("A workload fault is already active on this node")
            self._fault = FaultOverlay(
                mode=mode,
                values=fault_values,
                expires_at=now + duration,
            )
        return now + duration

    def stop_fault(self) -> bool:
        with self._fault_lock:
            was_active = self._fault is not None
            self._fault = None
        return was_active

    def health_payload(self, now: float | None = None) -> dict[str, object]:
        payload: dict[str, object] = {
            "status": "ok" if self.available else "unavailable",
            "node_id": self.node_id,
            "role": self.role,
            "profile": self.profile,
            "scenario": self.scenario,
            "fault_domain": self.fault_domain,
            "entity_available": self.entity_available,
        }
        current_time = time.monotonic() if now is None else now
        with self._fault_lock:
            active_fault = self._fault if self._fault and current_time < self._fault.expires_at else None
        payload["workload_fault"] = active_fault.mode if active_fault else "none"
        payload["workload_fault_expires_at"] = active_fault.expires_at if active_fault else None
        if self.available and self.role == "replay":
            payload["eof"] = self.snapshot(now).eof
        if self.error is not None:
            payload["error"] = self.error
        return payload

    def render_metrics(self, now: float | None = None) -> str:
        snapshot = self.snapshot(now)
        uptime = max(
            0.0, (time.monotonic() if now is None else now) - self.started_at
        )
        try:
            disk_pressure_bytes = self.disk_pressure_file.stat().st_size
        except FileNotFoundError:
            disk_pressure_bytes = 0
        lines = [
            "# HELP infrawatch_simulation_up Whether the simulation is configured and ready.",
            "# TYPE infrawatch_simulation_up gauge",
            "infrawatch_simulation_up 1",
            "# HELP infrawatch_simulation_uptime_seconds Seconds since the exporter started.",
            "# TYPE infrawatch_simulation_uptime_seconds gauge",
            f"infrawatch_simulation_uptime_seconds {uptime:.6f}",
            "# HELP infrawatch_simulation_entity_available Whether the simulated Cloud Instance or Data Center Node is available.",
            "# TYPE infrawatch_simulation_entity_available gauge",
            (
                "infrawatch_simulation_entity_available"
                f'{{entity_type="{self.profile}",scenario="{self.scenario}",fault_domain="{self.fault_domain}"}} {int(self.entity_available)}'
            ),
            "# HELP infrawatch_simulation_scenario_info Current finite simulation scenario, represented as a one-hot info metric.",
            "# TYPE infrawatch_simulation_scenario_info gauge",
            (
                "infrawatch_simulation_scenario_info"
                f'{{entity_type="{self.profile}",scenario="{self.scenario}",fault_domain="{self.fault_domain}"}} 1'
            ),
            "# HELP infrawatch_simulation_disk_pressure_bytes Size of the bounded disk-pressure test file inside this simulation container.",
            "# TYPE infrawatch_simulation_disk_pressure_bytes gauge",
            f"infrawatch_simulation_disk_pressure_bytes {disk_pressure_bytes}",
        ]
        snapshot_values = {
            "cpu_usage": snapshot.cpu_usage,
            "memory_usage": snapshot.memory_usage,
            **snapshot.additional_values,
        }
        for field_name, (metric_name, help_text) in WORKLOAD_METRICS.items():
            metric_value = snapshot_values.get(field_name)
            if metric_value is not None:
                lines.extend(
                    [
                        f"# HELP {metric_name} {help_text}",
                        f"# TYPE {metric_name} gauge",
                        f"{metric_name} {metric_value:.12g}",
                    ]
                )
        with self._fault_lock:
            fault = self._fault
        lines.extend(
            [
                "# HELP infrawatch_simulation_workload_fault_active Whether a bounded workload overlay is active.",
                "# TYPE infrawatch_simulation_workload_fault_active gauge",
                f"infrawatch_simulation_workload_fault_active {int(fault is not None and (time.monotonic() if now is None else now) < fault.expires_at)}",
            ]
        )
        if snapshot.source_timestamp is not None:
            lines.extend(
                [
                    "# HELP infrawatch_simulation_source_timestamp_seconds Normalized replay timestamp for the current sample.",
                    "# TYPE infrawatch_simulation_source_timestamp_seconds gauge",
                    (
                        "infrawatch_simulation_source_timestamp_seconds "
                        f"{snapshot.source_timestamp!r}"
                    ),
                    "# HELP infrawatch_simulation_replay_sample_index Zero-based index of the current replay sample.",
                    "# TYPE infrawatch_simulation_replay_sample_index gauge",
                    f"infrawatch_simulation_replay_sample_index {snapshot.sample_index}",
                    "# HELP infrawatch_simulation_replay_eof Whether replay has reached its final sample.",
                    "# TYPE infrawatch_simulation_replay_eof gauge",
                    f"infrawatch_simulation_replay_eof {int(bool(snapshot.eof))}",
                ]
            )
        return "\n".join(lines) + "\n"


def load_service(environ: Mapping[str, str] | None = None) -> SimulationService:
    values = os.environ if environ is None else environ
    node_id = values.get("NODE_ID", "unknown")
    role = values.get("SIMULATION_ROLE", "")
    profile = values.get("SIMULATION_PROFILE", "")
    scenario = values.get("SIMULATION_SCENARIO", "healthy")
    fault_domain = "none"
    started_at = time.monotonic()
    try:
        if not node_id.strip():
            raise ValueError("NODE_ID must not be empty")
        allowed_scenarios = PROFILE_SCENARIOS.get(profile)
        if allowed_scenarios is None:
            raise ValueError(
                "SIMULATION_PROFILE must be cloud_instance or dc_node"
            )
        if scenario not in allowed_scenarios:
            raise ValueError(
                f"SIMULATION_SCENARIO {scenario!r} is not valid for profile {profile!r}"
            )
        location_key, selector_key, domain_name, domain_scenario = DOMAIN_FAULTS[profile]
        location = values.get(location_key, "").strip()
        selector = values.get(selector_key, "").strip()
        if scenario == "healthy" and location and selector and location == selector:
            scenario = domain_scenario
            fault_domain = domain_name
        elif scenario != "healthy":
            fault_domain = "instance" if profile == "cloud_instance" else "node"
        if role == "replay":
            speed = float(values.get("SIMULATION_REPLAY_SPEED", "1"))
            replay = ReplaySeries.from_csv(
                values.get("SIMULATION_DATA_FILE", DEFAULT_DATA_FILE),
                speed=speed,
                started_at=started_at,
            )
            return SimulationService(
                node_id=node_id,
                role=role,
                replay=replay,
                reference_maxima=replay.reference_maxima,
                profile=profile,
                scenario=scenario,
                fault_domain=fault_domain,
                disk_pressure_file=values.get(
                    "SIMULATION_DISK_PRESSURE_FILE", DEFAULT_DISK_PRESSURE_FILE
                ),
                started_at=started_at,
            )
        if role == "baseline":
            baseline_path = values.get("SIMULATION_DATA_FILE", "")
            if not baseline_path.strip():
                raise ValueError("SIMULATION_DATA_FILE must be configured for baseline")
            snapshot = load_baseline_snapshot(baseline_path, profile)
            return SimulationService(
                node_id=node_id,
                role=role,
                baseline_values=snapshot.values,
                reference_maxima=snapshot.reference_maxima,
                profile=profile,
                scenario=scenario,
                fault_domain=fault_domain,
                disk_pressure_file=values.get(
                    "SIMULATION_DISK_PRESSURE_FILE", DEFAULT_DISK_PRESSURE_FILE
                ),
                started_at=started_at,
            )
        raise ValueError("SIMULATION_ROLE must be replay or baseline")
    except (OSError, ValueError, csv.Error) as error:
        logging.error("Simulation service %s unavailable: %s", node_id, error)
        return SimulationService(
            node_id=node_id,
            role=role or "unknown",
            profile=profile or "unknown",
            scenario=scenario,
            fault_domain=fault_domain,
            disk_pressure_file=values.get(
                "SIMULATION_DISK_PRESSURE_FILE", DEFAULT_DISK_PRESSURE_FILE
            ),
            error=str(error),
            started_at=started_at,
        )


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, service: SimulationService, **kwargs):
        self.service = service
        super().__init__(*args, **kwargs)

    def _respond(self, status: int, body: str, content_type: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/health":
            status = 200 if self.service.available else 503
            body = json.dumps(self.service.health_payload()) + "\n"
            self._respond(status, body, "application/json; charset=utf-8")
            return
        if path == "/metrics":
            if not self.service.available:
                self._respond(
                    503,
                    f"Simulation service unavailable: {self.service.error}\n",
                    "text/plain; charset=utf-8",
                )
                return
            self._respond(
                200,
                self.service.render_metrics(),
                "text/plain; version=0.0.4; charset=utf-8",
            )
            return
        self._respond(404, "Not Found\n", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path not in {"/control/fault", "/control/fault/stop"}:
            self._respond(404, "Not Found\n", "text/plain; charset=utf-8")
            return
        try:
            remote_address = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            remote_address = None
        if remote_address is None or not remote_address.is_loopback:
            self._respond(403, "Fault control is restricted to loopback.\n", "text/plain; charset=utf-8")
            return

        if path == "/control/fault/stop":
            stopped = self.service.stop_fault()
            self._respond(
                200,
                json.dumps({"stopped": stopped}) + "\n",
                "application/json; charset=utf-8",
            )
            return

        content_length = self.headers.get("Content-Length")
        try:
            body_length = int(content_length) if content_length is not None else -1
        except ValueError:
            body_length = -1
        if body_length < 0 or body_length > MAX_CONTROL_BODY_BYTES:
            self._respond(400, "Invalid fault request body size.\n", "text/plain; charset=utf-8")
            return
        try:
            payload = json.loads(self.rfile.read(body_length))
            if not isinstance(payload, dict) or set(payload) != {"mode", "duration_seconds"}:
                raise ValueError("Request must contain mode and duration_seconds only")
            mode = payload["mode"]
            duration = payload["duration_seconds"]
            if not isinstance(mode, str):
                raise ValueError("mode must be a string")
            expiry = self.service.start_fault(mode, duration)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
            self._respond(
                400,
                json.dumps({"error": str(error)}) + "\n",
                "application/json; charset=utf-8",
            )
            return
        self._respond(
            202,
            json.dumps({"mode": mode, "expires_at_monotonic": expiry}) + "\n",
            "application/json; charset=utf-8",
        )

    def log_message(self, format: str, *args: object) -> None:
        logging.info("%s - %s", self.address_string(), format % args)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    service = load_service()
    logging.info(
        "Starting simulation node=%s role=%s available=%s",
        service.node_id,
        service.role,
        service.available,
    )
    server = ThreadingHTTPServer(("0.0.0.0", 8001), partial(Handler, service=service))

    def handle_sigterm(signum: int, frame: object) -> None:
        logging.debug("Received signal %s at frame %r", signum, frame)
        sys.exit(0)

    signal.signal(signal.SIGTERM, handle_sigterm)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
