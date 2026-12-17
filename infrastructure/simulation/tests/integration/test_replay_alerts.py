"""Opt-in live tests for replay metrics flowing into Prometheus alert rules."""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Iterator

import httpx
import pytest


FAULT_CASES = [
    ("cloud-instance-01", "cloud", "cpu", "SimulationWorkloadCpuHigh", True),
    ("dc-node-01", "dc", "cpu", "SimulationWorkloadCpuHigh", True),
    ("cloud-instance-01", "cloud", "memory", "SimulationWorkloadMemoryHigh", True),
    ("dc-node-01", "dc", "memory", "SimulationWorkloadMemoryHigh", True),
    (
        "cloud-instance-01",
        "cloud",
        "log_error",
        "SimulationWorkloadLogErrorsHigh",
        True,
    ),
    (
        "dc-node-01",
        "dc",
        "log_error",
        "SimulationWorkloadLogErrorsHigh",
        False,
    ),
    ("cloud-instance-01", "cloud", "disk_write", "CloudWorkloadDiskWriteHigh", True),
    ("cloud-instance-01", "cloud", "network_in", "CloudWorkloadNetworkInHigh", True),
    ("cloud-instance-01", "cloud", "http_5xx", "CloudWorkloadHttpErrorsHigh", True),
    (
        "cloud-instance-01",
        "cloud",
        "http_latency",
        "CloudWorkloadHttpLatencyHigh",
        True,
    ),
    ("dc-node-01", "dc", "log_fatal", "DCWorkloadFatalEventsHigh", False),
    ("dc-node-01", "dc", "log_anomaly", "DCWorkloadAnomaliesHigh", False),
]

FAULT_DURATION_SECONDS = 120
ALERT_WAIT_SECONDS = 75
RECOVERY_WAIT_SECONDS = 45
POLL_INTERVAL_SECONDS = 2


@pytest.fixture
def prom_client() -> Iterator[httpx.Client]:
    prometheus_url = os.getenv("PROMETHEUS_URL", "http://localhost:9090").rstrip("/")
    with httpx.Client(
        base_url=prometheus_url,
        timeout=10,
        trust_env=False,
    ) as client:
        yield client


_START_FAULT_CODE = """
import json, sys, urllib.request
payload = json.dumps({
    "mode": sys.argv[1],
    "duration_seconds": int(sys.argv[2]),
}).encode()
request = urllib.request.Request(
    "http://127.0.0.1:8001/control/fault",
    data=payload,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(request, timeout=5) as response:
    print(response.read().decode())
"""

_STOP_FAULT_CODE = """
import urllib.request
request = urllib.request.Request(
    "http://127.0.0.1:8001/control/fault/stop",
    data=b"",
    method="POST",
)
with urllib.request.urlopen(request, timeout=5) as response:
    print(response.read().decode())
"""


def _run_container_control(node_id: str, code: str, *args: str) -> None:
    result = subprocess.run(
        [
            "docker",
            "exec",
            f"infrawatch-{node_id}",
            "python",
            "-c",
            code,
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, (
        f"Docker control command failed for {node_id}: {result.stderr.strip()}"
    )


def _query_alerts(prom_client: httpx.Client) -> list[dict]:
    response = prom_client.get("/api/v1/alerts")
    assert response.status_code == 200, (
        f"Prometheus alerts API failed ({response.status_code}): {response.text}"
    )
    payload = response.json()
    assert payload.get("status") == "success", payload
    return payload.get("data", {}).get("alerts", [])


def _has_alert(
    alerts: list[dict], alert_name: str, node_id: str, environment: str
) -> bool:
    return any(
        alert.get("state") == "firing"
        and alert.get("labels", {}).get("alertname") == alert_name
        and alert.get("labels", {}).get("node_id") == node_id
        and alert.get("labels", {}).get("environment") == environment
        for alert in alerts
    )


def _query_metric(
    prom_client: httpx.Client, metric_name: str, node_id: str
) -> float | None:
    query = f'{metric_name}{{job="simulation-exporter",node_id="{node_id}"}}'
    response = prom_client.get("/api/v1/query", params={"query": query})
    assert response.status_code == 200, response.text
    result = response.json().get("data", {}).get("result", [])
    if not result:
        return None
    return float(result[0]["value"][1])


def _wait_for_alert(
    prom_client: httpx.Client,
    alert_name: str,
    node_id: str,
    environment: str,
    should_fire: bool,
    timeout_seconds: int,
) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        matching = [
            alert
            for alert in _query_alerts(prom_client)
            if alert.get("labels", {}).get("alertname") == alert_name
            and alert.get("labels", {}).get("node_id") == node_id
            and alert.get("labels", {}).get("environment") == environment
            and alert.get("state") in {"pending", "firing"}
        ]
        firing = any(
            alert.get("state") == "firing" for alert in matching
        )
        if (should_fire and firing) or (not should_fire and not matching):
            return True
        time.sleep(POLL_INTERVAL_SECONDS)
    return False


def _wait_for_fault_inactive(
    prom_client: httpx.Client, node_id: str, timeout_seconds: int
) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        fault_active = _query_metric(
            prom_client, "infrawatch_simulation_workload_fault_active", node_id
        )
        if fault_active == 0:
            return True
        time.sleep(POLL_INTERVAL_SECONDS)
    return False


@pytest.mark.simulation_e2e
@pytest.mark.parametrize(
    "node_id,environment,fault_mode,alert_name,expect_alert_to_clear",
    FAULT_CASES,
    ids=[f"{node}-{mode}" for node, _, mode, _, _ in FAULT_CASES],
)
def test_replay_fault_fires_and_recovers_prometheus_alert(
    prom_client: httpx.Client,
    node_id: str,
    environment: str,
    fault_mode: str,
    alert_name: str,
    expect_alert_to_clear: bool,
):
    """Verify a real replay target's bounded fault reaches and clears its alert."""
    if os.getenv("RUN_SIMULATION_REPLAY_ALERT_E2E") != "1":
        pytest.skip(
            "Set RUN_SIMULATION_REPLAY_ALERT_E2E=1 to inject bounded faults "
            "into the running simulation stack."
        )

    targets_response = prom_client.get("/api/v1/targets")
    assert targets_response.status_code == 200, targets_response.text
    targets = targets_response.json().get("data", {}).get("activeTargets", [])
    target = next(
        (
            target
            for target in targets
            if target.get("labels", {}).get("job") == "simulation-exporter"
            and target.get("labels", {}).get("node_id") == node_id
        ),
        None,
    )
    assert target is not None, f"Prometheus has no simulation target for {node_id}"
    assert target.get("health") == "up", (
        f"Replay target {node_id} is not UP: {target.get('lastError')}"
    )
    labels = target.get("labels", {})
    assert labels.get("environment") == environment
    assert labels.get("workload_mode") == "replay", (
        f"{node_id} is not configured as a replay target: {labels}"
    )

    for metric_name in (
        "infrawatch_simulation_workload_cpu_usage",
        "infrawatch_simulation_source_timestamp_seconds",
        "infrawatch_simulation_replay_sample_index",
    ):
        assert _query_metric(prom_client, metric_name, node_id) is not None, (
            f"Replay metric {metric_name} is missing for {node_id}"
        )

    active_alerts = _query_alerts(prom_client)
    if any(
        alert.get("labels", {}).get("alertname") == alert_name
        and alert.get("labels", {}).get("node_id") == node_id
        and alert.get("state") in {"pending", "firing"}
        for alert in active_alerts
    ):
        pytest.skip(
            f"{alert_name} is already active for {node_id}; current replay data "
            "does not allow this test to attribute the alert to the injected fault."
        )

    fault_started = False
    try:
        _run_container_control(
            node_id,
            _START_FAULT_CODE,
            fault_mode,
            str(FAULT_DURATION_SECONDS),
        )
        fault_started = True
        assert _wait_for_alert(
            prom_client,
            alert_name,
            node_id,
            environment,
            should_fire=True,
            timeout_seconds=ALERT_WAIT_SECONDS,
        ), (
            f"{alert_name} did not fire for {node_id} within "
            f"{ALERT_WAIT_SECONDS}s after injecting {fault_mode!r}."
        )
        firing_alert = next(
            (
                alert
                for alert in _query_alerts(prom_client)
                if _has_alert([alert], alert_name, node_id, environment)
            ),
            None,
        )
        assert firing_alert is not None, (
            f"{alert_name} stopped firing before its labels could be checked."
        )
        assert firing_alert.get("labels", {}).get("alert_class") == "workload"
        assert firing_alert.get("labels", {}).get("simulation") == "true"
    finally:
        if fault_started:
            _run_container_control(node_id, _STOP_FAULT_CODE)

    assert _wait_for_fault_inactive(
        prom_client, node_id, RECOVERY_WAIT_SECONDS
    ), f"Workload overlay stayed active for {node_id} after stop."
    if expect_alert_to_clear:
        assert _wait_for_alert(
            prom_client,
            alert_name,
            node_id,
            environment,
            should_fire=False,
            timeout_seconds=RECOVERY_WAIT_SECONDS,
        ), f"{alert_name} did not clear for {node_id} after stopping the overlay."
