import bisect
import csv
import json
import logging
import math
import os
import signal
import sys
import time
from dataclasses import dataclass
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Mapping, Sequence
from urllib.parse import urlsplit


DEFAULT_DATA_FILE = "/datasets/google-cluster/data-public/normalized.csv"
MAX_REPLAY_SAMPLES = 100_000
START_TIME = time.monotonic()


@dataclass(frozen=True)
class Sample:
    timestamp: float
    value: float


@dataclass(frozen=True)
class ReplayPosition:
    sample: Sample
    index: int
    eof: bool


@dataclass(frozen=True)
class WorkloadSnapshot:
    value: float
    source_timestamp: float | None = None
    sample_index: int | None = None
    eof: bool | None = None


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
            if reader.fieldnames is None or not {"timestamp", "value"}.issubset(
                reader.fieldnames
            ):
                raise ValueError("Replay CSV must contain timestamp,value columns")
            if len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise ValueError("Replay CSV contains duplicate column names")

            previous_timestamp = -math.inf
            for line_number, row in enumerate(reader, start=2):
                if len(samples) >= MAX_REPLAY_SAMPLES:
                    raise ValueError(
                        f"Replay CSV exceeds {MAX_REPLAY_SAMPLES} samples"
                    )
                try:
                    timestamp = float(row["timestamp"])
                    value = float(row["value"])
                except (TypeError, ValueError) as error:
                    raise ValueError(
                        f"Replay CSV line {line_number} has invalid timestamp or value"
                    ) from error
                if not math.isfinite(timestamp) or timestamp < 0:
                    raise ValueError(
                        f"Replay CSV line {line_number} timestamp must be finite and non-negative"
                    )
                if not math.isfinite(value) or value < 0:
                    raise ValueError(
                        f"Replay CSV line {line_number} value must be finite and non-negative"
                    )
                if timestamp <= previous_timestamp:
                    raise ValueError(
                        f"Replay CSV line {line_number} timestamps must increase"
                    )
                samples.append(Sample(timestamp, value))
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
        baseline_value: float | None = None,
        error: str | None = None,
        started_at: float | None = None,
    ):
        self.node_id = node_id
        self.role = role
        self.replay = replay
        self.baseline_value = baseline_value
        self.error = error
        self.started_at = time.monotonic() if started_at is None else started_at

    @property
    def available(self) -> bool:
        return self.error is None

    def snapshot(self, now: float | None = None) -> WorkloadSnapshot:
        if not self.available:
            raise RuntimeError(f"Simulation service unavailable: {self.error}")
        if self.replay is not None:
            position = self.replay.current(now)
            return WorkloadSnapshot(
                value=position.sample.value,
                source_timestamp=position.sample.timestamp,
                sample_index=position.index,
                eof=position.eof,
            )
        if self.baseline_value is None:
            raise RuntimeError("Available baseline service has no configured value")
        return WorkloadSnapshot(value=self.baseline_value)

    def health_payload(self, now: float | None = None) -> dict[str, object]:
        payload: dict[str, object] = {
            "status": "ok" if self.available else "unavailable",
            "node_id": self.node_id,
            "role": self.role,
        }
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
        lines = [
            "# HELP infrawatch_simulation_up Whether the simulation is configured and ready.",
            "# TYPE infrawatch_simulation_up gauge",
            "infrawatch_simulation_up 1",
            "# HELP infrawatch_simulation_uptime_seconds Seconds since the exporter started.",
            "# TYPE infrawatch_simulation_uptime_seconds gauge",
            f"infrawatch_simulation_uptime_seconds {uptime:.6f}",
            "# HELP infrawatch_simulation_workload_value Current replay or baseline workload value.",
            "# TYPE infrawatch_simulation_workload_value gauge",
            f"infrawatch_simulation_workload_value {snapshot.value:.12g}",
        ]
        if snapshot.source_timestamp is not None:
            lines.extend(
                [
                    "# HELP infrawatch_simulation_source_timestamp_seconds Source timestamp for the current replay sample.",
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
    started_at = time.monotonic()
    try:
        if not node_id.strip():
            raise ValueError("NODE_ID must not be empty")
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
                started_at=started_at,
            )
        if role == "baseline":
            raw_value = values.get("SIMULATION_BASELINE_VALUE", "")
            if not raw_value.strip():
                raise ValueError("SIMULATION_BASELINE_VALUE must be configured")
            baseline_value = float(raw_value)
            if not math.isfinite(baseline_value) or baseline_value < 0:
                raise ValueError(
                    "SIMULATION_BASELINE_VALUE must be finite and non-negative"
                )
            return SimulationService(
                node_id=node_id,
                role=role,
                baseline_value=baseline_value,
                started_at=started_at,
            )
        raise ValueError("SIMULATION_ROLE must be replay or baseline")
    except (OSError, ValueError, csv.Error) as error:
        logging.error("Simulation service %s unavailable: %s", node_id, error)
        return SimulationService(
            node_id=node_id,
            role=role or "unknown",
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
