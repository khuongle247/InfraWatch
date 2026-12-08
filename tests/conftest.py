import os
from datetime import datetime, timezone
import httpx
import pytest
from dotenv import load_dotenv

load_dotenv()


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "smoke: basic infrastructure and health checks")
    config.addinivalue_line("markers", "rules: verify Prometheus alerting rules loaded")
    config.addinivalue_line("markers", "api: backend REST API contract integration tests")


def _use_env_proxy(url: str) -> bool:
    """Bypass ambient HTTP(S)_PROXY for local/SSH-tunnel endpoints unless explicitly enabled."""
    override = os.getenv("HTTPX_TRUST_ENV")
    if override is not None:
        return override.strip().lower() in {"1", "true", "yes"}
    lowered = url.lower()
    return not (
        lowered.startswith("http://localhost")
        or lowered.startswith("https://localhost")
        or lowered.startswith("http://127.0.0.1")
        or lowered.startswith("https://127.0.0.1")
    )


@pytest.fixture(scope="session")
def prometheus_url() -> str:
    return os.getenv("PROMETHEUS_URL", "http://localhost:9090").rstrip("/")


@pytest.fixture(scope="session")
def alertmanager_url() -> str:
    return os.getenv("ALERTMANAGER_URL", "http://localhost:9093").rstrip("/")


@pytest.fixture(scope="session")
def api_base_url() -> str:
    raw = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
    return raw[:-7] if raw.endswith("/api/v1") else raw


@pytest.fixture(scope="session")
def http_timeout() -> float:
    return float(os.getenv("HTTP_TIMEOUT", "10"))


@pytest.fixture(scope="session")
def prom_client(prometheus_url: str, http_timeout: float):
    with httpx.Client(
        base_url=prometheus_url,
        timeout=http_timeout,
        trust_env=_use_env_proxy(prometheus_url),
    ) as client:
        yield client


@pytest.fixture(scope="session")
def am_client(alertmanager_url: str, http_timeout: float):
    with httpx.Client(
        base_url=alertmanager_url,
        timeout=http_timeout,
        trust_env=_use_env_proxy(alertmanager_url),
    ) as client:
        yield client


@pytest.fixture(scope="session")
def backend_client(api_base_url: str, http_timeout: float):
    with httpx.Client(
        base_url=api_base_url,
        timeout=http_timeout,
        trust_env=_use_env_proxy(api_base_url),
    ) as client:
        yield client


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
