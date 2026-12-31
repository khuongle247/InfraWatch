import uuid
import httpx
import pytest

from tests.fixtures.environments import POSTGRES_CONTAINER, SIMULATION_SERVICES


EXPECTED_15_ALERT_RULES = {
    "NodeDown",
    "HostHighCpuUsageWarning",
    "HostHighCpuUsageCritical",
    "HostHighMemoryUsageWarning",
    "HostHighMemoryUsageCritical",
    "HostDiskSpaceFillingWarning",
    "HostDiskSpaceFillingCritical",
    "HostHighNetworkUsage",
    "ContainerHighCpuUsage",
    "ContainerHighMemoryUsage",
    "ContainerDown",
    "ServiceEndpointDown",
    "BlackboxHighLatency",
    "ScrapeTargetDown",
    "HostMetricsStale",
}

EXPECTED_21_SIMULATION_ALERT_RULES = {
    "CloudInstanceUnavailable",
    "DCNodeUnavailable",
    "CloudZoneUnavailable",
    "DCRackUnavailable",
    "CloudSimulationServiceDown",
    "DCSimulationServiceDown",
    "CloudSimulationContainerHighCpu",
    "DCSimulationContainerHighCpu",
    "CloudSimulationContainerHighMemory",
    "DCSimulationContainerHighMemory",
    "CloudSimulationDiskPressure",
    "DCSimulationDiskPressure",
    "SimulationWorkloadCpuHigh",
    "SimulationWorkloadMemoryHigh",
    "SimulationWorkloadLogErrorsHigh",
    "CloudWorkloadDiskWriteHigh",
    "CloudWorkloadNetworkInHigh",
    "CloudWorkloadHttpErrorsHigh",
    "CloudWorkloadHttpLatencyHigh",
    "DCWorkloadFatalEventsHigh",
    "DCWorkloadAnomaliesHigh",
}

EXPECTED_36_ALERT_RULES = EXPECTED_15_ALERT_RULES | EXPECTED_21_SIMULATION_ALERT_RULES


@pytest.mark.smoke
def test_prometheus_ready(prom_client: httpx.Client):
    """TC-INFRA-02: Kiểm tra Prometheus HTTP API sẵn sàng."""
    res = prom_client.get("/-/ready")
    assert res.status_code == 200, f"Prometheus chưa sẵn sàng: {res.text}"


@pytest.mark.smoke
def test_prometheus_active_targets_up_and_15s_interval(prom_client: httpx.Client):
    """TC-INFRA-02/03: Xác minh toàn bộ activeTargets đều UP và scrapeInterval = 15s."""
    res = prom_client.get("/api/v1/targets")
    assert res.status_code == 200

    payload = res.json()
    assert payload.get("status") == "success"
    active_targets = payload.get("data", {}).get("activeTargets", [])
    assert len(active_targets) > 0, "Không tìm thấy activeTargets nào trên Prometheus"

    down_targets = []
    wrong_interval_targets = []
    discovered_jobs = set()

    for target in active_targets:
        labels = target.get("labels", {})
        job = labels.get("job", "unknown")
        instance = labels.get("instance", "unknown")
        discovered_jobs.add(job)

        if target.get("health") != "up":
            down_targets.append(f"{job}@{instance} ({target.get('lastError')})")
        if target.get("scrapeInterval") != "15s":
            wrong_interval_targets.append(f"{job}@{instance}={target.get('scrapeInterval')}")

    assert not down_targets, f"Phát hiện target bị DOWN: {down_targets}"
    assert not wrong_interval_targets, f"Scrape interval không phải 15s: {wrong_interval_targets}"

    assert "prometheus" in discovered_jobs
    assert "cadvisor" in discovered_jobs
    assert ("node-exporter" in discovered_jobs) or ("node-exporter-local" in discovered_jobs)


@pytest.mark.smoke
def test_cadvisor_container_name_labels_present(prom_client: httpx.Client):
    """TC-INFRA-03: Kiểm tra cAdvisor xuất đầy đủ nhãn name (gồm infrawatch-postgres-1)."""
    res = prom_client.get(
        "/api/v1/query",
        params={"query": 'container_memory_working_set_bytes{name=~"/?infrawatch-.*"}'},
    )
    assert res.status_code == 200
    results = res.json().get("data", {}).get("result", [])
    assert len(results) >= 6, f"Số lượng container infrawatch-* phát hiện thấp bất thường: {len(results)}"

    raw_names = {item.get("metric", {}).get("name", "") for item in results}
    assert "" not in raw_names, "Phát hiện series cAdvisor bị rỗng nhãn name"

    normalized_names = {name.lstrip("/") for name in raw_names}
    assert POSTGRES_CONTAINER in normalized_names, (
        f"Thiếu container PostgreSQL 17 '{POSTGRES_CONTAINER}' trên cAdvisor: {sorted(normalized_names)}"
    )


@pytest.mark.smoke
def test_simulation_exporter_targets_when_enabled(prom_client: httpx.Client):
    """TC-ENV-01: Kiểm tra target job simulation-exporter (4 targets UP 15s) nếu simulation đang bật."""
    res = prom_client.get("/api/v1/targets")
    assert res.status_code == 200
    active_targets = res.json().get("data", {}).get("activeTargets", [])

    sim_targets = [
        t for t in active_targets if t.get("labels", {}).get("job") == "simulation-exporter"
    ]
    if not sim_targets:
        pytest.skip(
            "Blocked: 4 container simulation (docker-compose.simulation.yml) chưa bật trên VM lab."
        )

    sim_nodes = {t.get("labels", {}).get("node_id") for t in sim_targets}
    missing = sorted(set(SIMULATION_SERVICES) - sim_nodes)
    assert not missing, f"Thiếu target trong job simulation-exporter: {missing}"
    for target in sim_targets:
        labels = target.get("labels", {})
        assert target.get("health") == "up", (
            f"Target simulation-exporter {labels.get('node_id')} chưa UP: {target.get('lastError')}"
        )
        assert target.get("scrapeInterval") == "15s"


@pytest.mark.smoke
def test_alertmanager_ready(am_client: httpx.Client):
    """Kiểm tra Alertmanager sẵn sàng tiếp nhận cảnh báo."""
    res = am_client.get("/-/ready")
    assert res.status_code == 200, f"Alertmanager chưa sẵn sàng: {res.text}"


@pytest.mark.smoke
def test_backend_health_endpoint(backend_client: httpx.Client):
    """TC-API-01: Kiểm tra liveness endpoint GET /health của FastAPI Backend."""
    res = backend_client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body.get("status") == "healthy"
    assert "service" in body


@pytest.mark.smoke
@pytest.mark.api
def test_api_42_health_check_and_dependencies(backend_client: httpx.Client):
    """TC-API-01 / API-042 / FR-HLT-001..006 (PR #71): Kiểm tra GET /api/v1/health, X-Request-ID & dependencies."""
    custom_req_id = str(uuid.uuid4())
    res = backend_client.get("/api/v1/health", headers={"X-Request-ID": custom_req_id})
    if res.status_code in (404, 405, 501):
        pytest.skip("M05 chưa triển khai GET /api/v1/health (API-042, PR #71).")

    assert "Traceback" not in res.text, "Response không được để lộ Python stack trace"
    assert res.status_code in (200, 503), (
        f"GET /api/v1/health phải trả 200 hoặc 503, nhận {res.status_code}: {res.text}"
    )
    assert res.headers.get("X-Request-ID") == custom_req_id, (
        f"Header X-Request-ID ({res.headers.get('X-Request-ID')}) != {custom_req_id}"
    )

    body = res.json()
    assert body.get("meta", {}).get("request_id") == custom_req_id, (
        f"meta.request_id không khớp X-Request-ID: {body.get('meta')}"
    )
    data = body.get("data")
    assert isinstance(data, dict), f"GET /api/v1/health thiếu object 'data': {body}"

    assert data.get("status") in {"HEALTHY", "DEGRADED", "UNHEALTHY"}
    assert isinstance(data.get("version"), str) and data["version"].strip()
    uptime = data.get("uptime_seconds")
    assert isinstance(uptime, int) and not isinstance(uptime, bool) and uptime >= 0
    ts = data.get("timestamp")
    assert isinstance(ts, str) and ts.endswith("Z"), f"timestamp phải chuẩn UTC 'Z': {ts!r}"

    deps = data.get("dependencies")
    expected_deps = {"postgresql", "prometheus", "alertmanager"}
    assert isinstance(deps, dict) and set(deps.keys()) == expected_deps, (
        f"dependencies phải có đúng {sorted(expected_deps)}: {deps}"
    )
    for name, probe in deps.items():
        assert isinstance(probe, dict), f"dependency '{name}' phải là dict: {probe}"
        assert probe.get("status") in {"UP", "DOWN"}, (
            f"dependency '{name}' có status không hợp lệ: {probe.get('status')!r}"
        )
        latency = probe.get("latency_ms")
        assert latency is None or (
            isinstance(latency, int) and not isinstance(latency, bool) and latency >= 0
        ), f"dependency '{name}' có latency_ms không hợp lệ: {latency!r}"
        if probe["status"] == "UP":
            assert probe.get("error") is None, (
                f"dependency '{name}' đang UP không được có error: {probe}"
            )
        else:
            err = probe.get("error")
            assert isinstance(err, str) and err.strip(), (
                f"dependency '{name}' đang DOWN phải có thông báo lỗi: {probe}"
            )
            assert "Traceback" not in err

    # Kiểm chứng ma trận trạng thái tổng thể & HTTP status (FR-HLT-001..004)
    if deps["postgresql"]["status"] == "DOWN":
        expected_status, expected_http = "UNHEALTHY", 503
    elif (
        deps["prometheus"]["status"] == "UP"
        and deps["alertmanager"]["status"] == "UP"
    ):
        expected_status, expected_http = "HEALTHY", 200
    else:
        expected_status, expected_http = "DEGRADED", 200
    assert data["status"] == expected_status, (
        f"data.status={data['status']} không khớp dependencies={deps}"
    )
    assert res.status_code == expected_http, (
        f"HTTP status={res.status_code} không khớp data.status={data['status']}"
    )

    # Kiểm tra fallback sinh UUID mới khi client gửi X-Request-ID không hợp lệ
    res_fallback = backend_client.get(
        "/api/v1/health", headers={"X-Request-ID": "invalid-request-id"}
    )
    assert "Traceback" not in res_fallback.text
    assert res_fallback.status_code in (200, 503)
    generated_id = res_fallback.headers.get("X-Request-ID", "")
    assert generated_id != "invalid-request-id"
    uuid.UUID(generated_id)
    assert res_fallback.json().get("meta", {}).get("request_id") == generated_id

    # Method không hỗ trợ -> 405
    post_res = backend_client.post("/api/v1/health")
    assert "Traceback" not in post_res.text
    assert post_res.status_code == 405, (
        f"Kỳ vọng 405 cho POST /api/v1/health, nhận {post_res.status_code}: {post_res.text}"
    )


def _load_prometheus_alert_rule_names(prom_client: httpx.Client) -> set[str]:
    res = prom_client.get("/api/v1/rules")
    assert res.status_code == 200
    groups = res.json().get("data", {}).get("groups", [])
    return {
        rule.get("name")
        for group in groups
        for rule in group.get("rules", [])
        if rule.get("type") == "alerting" and rule.get("name")
    }


@pytest.mark.rules
def test_prometheus_15_alert_rules_loaded(prom_client: httpx.Client):
    """Kiểm tra 15 Alert Rules cốt lõi (PR #16) đã nạp đầy đủ lên Prometheus."""
    loaded_rules = _load_prometheus_alert_rule_names(prom_client)
    missing_rules = EXPECTED_15_ALERT_RULES - loaded_rules
    assert not missing_rules, f"Thiếu Alert Rules cốt lõi trên Prometheus: {sorted(missing_rules)}"


@pytest.mark.rules
def test_prometheus_36_alert_rules_loaded(prom_client: httpx.Client):
    """Kiểm tra đủ 36 Alerting Rules (15 cốt lõi + 21 simulation PR #42) trên Prometheus."""
    loaded_rules = _load_prometheus_alert_rule_names(prom_client)
    missing_rules = EXPECTED_36_ALERT_RULES - loaded_rules
    assert not missing_rules, (
        f"Thiếu Alert Rules (PR #42) trên Prometheus: {sorted(missing_rules)}"
    )
