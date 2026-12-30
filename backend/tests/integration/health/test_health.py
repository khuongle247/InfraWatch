"""API-042 with real services in an isolated local Docker Compose project."""
import os
import secrets
import subprocess
import time
from email.parser import Parser
from pathlib import Path
from uuid import uuid4

import pytest

from app.schemas.common import SingleResponse
from app.schemas.health import HealthCheckResponse


COMPOSE_FILE = Path(__file__).with_name("compose.yaml")
URL = "http://localhost:8000/api/v1/health"
DOCKER_HOST = "npipe:////./pipe/dockerDesktopLinuxEngine" if os.name == "nt" else "unix:///var/run/docker.sock"


@pytest.fixture(scope="module")
def setup_database():
    """Replace the parent migration fixture. SELECT 1 needs only the private postgres container."""
    project = f"iw-health-{uuid4().hex[:12]}"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "DOCKER_"))}
    env["HEALTH_TEST_PASSWORD"] = secrets.token_hex(24)

    def docker(*args, timeout=90):
        result = subprocess.run(
            ["docker", "--host", DOCKER_HOST, *args], env=env,
            capture_output=True, encoding="utf-8", timeout=timeout,
        )
        if result.returncode:
            pytest.fail(f"docker {args} failed: {result.stderr[-2000:]}")
        return result.stdout.strip()

    def compose(*args, timeout=90):
        return docker("compose", "-p", project, "-f", str(COMPOSE_FILE), *args, timeout=timeout)

    def backend_identity():
        container = compose("ps", "-q", "backend")
        return docker("inspect", "--format", "{{.Id}} {{.State.StartedAt}} {{.RestartCount}}", container)

    services = compose("config", "--services").splitlines()
    assert set(services) == {"backend", "postgres", "prometheus", "alertmanager"}
    print(f"Local project {project}: {services}")
    try:
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "90", timeout=600)
        identity = backend_identity()
        print(f"Backend ID, started, restarts: {identity}")
        wait_healthy(compose)
        yield compose
        final = backend_identity()
        print(f"Final backend ID, started, restarts: {final}")
        assert final == identity, "Backend was restarted or replaced during recovery"
    finally:
        compose("down", "--volumes", "--rmi", "local", timeout=120)


def read_health(compose):
    # Run inside the test backend so localhost never targets a pre-existing host service.
    raw = compose("exec", "-T", "backend", "curl", "-sS", "-i", "--max-time", "10", URL)
    headers, body = raw.split("\n\n", 1)
    status_line, fields = headers.split("\n", 1)
    code = int(status_line.split()[1])
    response = SingleResponse[HealthCheckResponse].model_validate_json(body)
    assert response.meta.request_id == Parser().parsestr(fields)["X-Request-ID"]
    data = response.data
    states = {name: probe.status for name, probe in data.dependencies.items()}
    print(f"{data.timestamp.isoformat()} HTTP {code} {data.status.value} {states} uptime={data.uptime_seconds}s")
    return code, data.status.value, states


def wait_healthy(compose):
    deadline = time.monotonic() + 60
    while True:
        result = read_health(compose)
        if result == (200, "HEALTHY", {"postgresql": "UP", "prometheus": "UP", "alertmanager": "UP"}):
            return
        if time.monotonic() >= deadline:
            pytest.fail(f"Services did not become healthy within 60 seconds: {result}")
        time.sleep(1)


def test_8_1_all_up(setup_database):
    wait_healthy(setup_database)


@pytest.mark.parametrize("service, dependency, expected_code, expected_status", [
    pytest.param("prometheus", "prometheus", 200, "DEGRADED", id="8.2-prometheus"),
    pytest.param("alertmanager", "alertmanager", 200, "DEGRADED", id="8.3-alertmanager"),
    pytest.param("postgres", "postgresql", 503, "UNHEALTHY", id="8.4-postgres"),
])
def test_single_outage(setup_database, service, dependency, expected_code, expected_status):
    compose = setup_database
    expected_states = {"postgresql": "UP", "prometheus": "UP", "alertmanager": "UP"}
    expected_states[dependency] = "DOWN"
    try:
        compose("stop", service)
        assert read_health(compose) == (expected_code, expected_status, expected_states)
    finally:
        compose("start", service)
        wait_healthy(compose)


def test_8_5_recovered(setup_database):
    wait_healthy(setup_database)
