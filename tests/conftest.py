import os
from datetime import datetime, timezone
import httpx
import pytest
from dotenv import load_dotenv

load_dotenv()


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "smoke: basic infrastructure and health checks")
    config.addinivalue_line("markers", "rules: verify Prometheus alerting rules loaded")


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
    with httpx.Client(base_url=prometheus_url, timeout=http_timeout) as client:
        yield client


@pytest.fixture(scope="session")
def am_client(alertmanager_url: str, http_timeout: float):
    with httpx.Client(base_url=alertmanager_url, timeout=http_timeout) as client:
        yield client


@pytest.fixture(scope="session")
def backend_client(api_base_url: str, http_timeout: float):
    with httpx.Client(base_url=api_base_url, timeout=http_timeout) as client:
        yield client


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
