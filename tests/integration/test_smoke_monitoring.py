import httpx
import pytest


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
    """TC-INFRA-03: Kiểm tra cAdvisor xuất đầy đủ nhãn name cho cụm container infrawatch-*."""
    res = prom_client.get(
        "/api/v1/query",
        params={"query": 'container_memory_working_set_bytes{name=~"infrawatch-.*"}'},
    )
    assert res.status_code == 200
    results = res.json().get("data", {}).get("result", [])
    assert len(results) >= 6, f"Số lượng container infrawatch-* phát hiện thấp bất thường: {len(results)}"

    container_names = {item.get("metric", {}).get("name", "") for item in results}
    assert "" not in container_names, "Phát hiện series cAdvisor bị rỗng nhãn name"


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


@pytest.mark.rules
def test_prometheus_15_alert_rules_loaded(prom_client: httpx.Client):
    """Kiểm tra 15 Alert Rules (PR #16) đã được M03 nạp đầy đủ lên Prometheus (:9090/api/v1/rules)."""
    res = prom_client.get("/api/v1/rules")
    assert res.status_code == 200
    groups = res.json().get("data", {}).get("groups", [])

    loaded_rules = set()
    for group in groups:
        for rule in group.get("rules", []):
            if rule.get("type") == "alerting":
                loaded_rules.add(rule.get("name"))

    missing_rules = EXPECTED_15_ALERT_RULES - loaded_rules
    assert not missing_rules, f"Thiếu Alert Rules trên Prometheus: {sorted(missing_rules)}"
