import pytest
from pydantic import ValidationError

from app.schemas.common import SingleResponse
from app.schemas.health import DependencyHealth, HealthCheckResponse, HealthStatus


@pytest.fixture
def health_data():
    return {
        "status": "HEALTHY",
        "version": "1.0.0",
        "uptime_seconds": 60,
        "timestamp": "2026-12-28T08:00:00+07:00",
        "dependencies": {
            "postgresql": {"status": "UP", "latency_ms": 2, "version": "17"},
            "prometheus": {"status": "UP", "latency_ms": 0},
            "alertmanager": {"status": "UP", "latency_ms": 1},
        },
    }


@pytest.mark.parametrize("status, failed", [
    ("HEALTHY", None),
    ("DEGRADED", "prometheus"),
    ("UNHEALTHY", "postgresql"),
])
def test_health_single_response(health_data, status, failed):
    health_data["status"] = status
    if failed:
        health_data["dependencies"][failed] = {"status": "DOWN", "latency_ms": None, "error": "timeout"}

    response = SingleResponse[HealthCheckResponse].model_validate({
        "data": health_data, "meta": {"request_id": "test-health"},
    })
    assert response.data.status is HealthStatus(status)
    assert isinstance(response.data.dependencies["alertmanager"], DependencyHealth)
    assert response.data.dependencies["alertmanager"].version is None
    assert response.data.dependencies["alertmanager"].error is None

    body = response.model_dump(mode="json", exclude_unset=True)
    assert body["data"] == {**health_data, "timestamp": "2026-12-28T01:00:00Z"}
    assert body["meta"]["request_id"] == "test-health"


@pytest.mark.parametrize("dependency", [
    {"status": "UNKNOWN", "latency_ms": 1},
    {"status": "UP"},
])
def test_dependency_requires_valid_status_and_explicit_latency(dependency):
    with pytest.raises(ValidationError):
        DependencyHealth.model_validate(dependency)


def test_reject_invalid_health_status(health_data):
    with pytest.raises(ValidationError, match="status"):
        HealthCheckResponse.model_validate({**health_data, "status": "UP"})


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_health_requires_exact_dependency_keys(health_data, change):
    dependencies = health_data["dependencies"]
    if change == "missing":
        del dependencies["alertmanager"]
    else:
        dependencies["backend"] = {"status": "UP", "latency_ms": 1}
    with pytest.raises(ValidationError, match="dependencies"):
        HealthCheckResponse.model_validate(health_data)
