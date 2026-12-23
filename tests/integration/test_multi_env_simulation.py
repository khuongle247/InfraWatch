"""W07 Multi-Environment Simulation & Label-Metadata Mapping Tests (IF-018 / G3).

Covers:
- TC-ENV-01, TC-CLOUD-01, TC-DC-01: Independent Prometheus simulation targets,
  standard label contracts post PR #42 (`entity_type`, `region`/`zone`, `dc`/`rack`,
  `workload_mode`, job-specific `source`), `cAdvisor` container_label propagation,
  `infrawatch_simulation_up` / `infrawatch_simulation_entity_available` metrics,
  and Prometheus <-> Backend API `node_id`/`environment_id` mapping.
"""

from __future__ import annotations

from typing import Any
import httpx
import pytest

from tests.fixtures.environments import LOCAL_NODE_ID, SIMULATION_SERVICES

ENVIRONMENTS_PATH = "/api/v1/environments"
NODES_PATH = "/api/v1/nodes"


def _fetch_prom_active_targets(prom_client: httpx.Client) -> list[dict[str, Any]]:
    res = prom_client.get("/api/v1/targets")
    assert res.status_code == 200, f"GET /api/v1/targets thất bại ({res.status_code}): {res.text}"
    payload = res.json()
    assert payload.get("status") == "success"
    return payload.get("data", {}).get("activeTargets", [])


def _index_sim_targets_by_job(
    active_targets: list[dict[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Index active simulation targets by job (`simulation-exporter`, `blackbox-http`) and `node_id`."""
    by_job: dict[str, dict[str, dict[str, Any]]] = {
        "simulation-exporter": {},
        "blackbox-http": {},
    }
    for target in active_targets:
        labels = target.get("labels", {})
        job = labels.get("job")
        if job not in by_job or labels.get("environment") not in {"cloud", "dc"}:
            continue
        key = labels.get("node_id") or labels.get("service_name")
        if key in SIMULATION_SERVICES:
            by_job[job][key] = target
    return by_job


def _require_all_sim_targets(
    prom_client: httpx.Client,
) -> dict[str, dict[str, dict[str, Any]]]:
    active_targets = _fetch_prom_active_targets(prom_client)
    by_job = _index_sim_targets_by_job(active_targets)
    exp_targets = by_job["simulation-exporter"]
    missing = sorted(set(SIMULATION_SERVICES) - set(exp_targets))
    if not exp_targets and not by_job["blackbox-http"]:
        pytest.skip(
            "Blocked: 4 container mô phỏng (cloud-instance-01..02, dc-node-01..02) "
            "chưa chạy hoặc chưa nạp vào activeTargets trên Prometheus."
        )
    if missing:
        pytest.skip(
            f"Blocked: Thiếu target trong job simulation-exporter trên Prometheus: {missing}"
        )
    return by_job


def _backend_get_or_skip(
    backend_client: httpx.Client, path: str, *, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    try:
        res = backend_client.get(path, params=params)
    except httpx.HTTPError as exc:
        pytest.skip(f"Blocked: Backend API {path} chưa kết nối được trên lab ({exc}).")
    if res.status_code in (404, 405, 501, 503):
        pytest.skip(f"Blocked: Backend route {path} chưa sẵn sàng (HTTP {res.status_code}).")
    assert res.status_code == 200, f"GET {path} thất bại ({res.status_code}): {res.text}"
    return res.json()


def _assert_latest_gauge_value(
    prom_client: httpx.Client, metric_name: str, expected_value: float
) -> None:
    res = prom_client.get("/api/v1/query", params={"query": metric_name})
    assert res.status_code == 200, f"PromQL '{metric_name}' lỗi: {res.text}"
    series = res.json().get("data", {}).get("result", [])
    by_node = {
        item.get("metric", {}).get("node_id"): item
        for item in series
        if item.get("metric", {}).get("node_id") in SIMULATION_SERVICES
    }
    missing = sorted(set(SIMULATION_SERVICES) - set(by_node))
    assert not missing, f"Thiếu chuỗi '{metric_name}' cho node mô phỏng: {missing}"

    for node_id, spec in SIMULATION_SERVICES.items():
        labels = by_node[node_id].get("metric", {})
        value_pair = by_node[node_id].get("value", [])
        assert labels.get("environment") == spec["environment"]
        assert labels.get("entity_type") == spec["entity_type"]
        assert labels.get("simulation") == "true"
        assert len(value_pair) == 2 and float(value_pair[1]) == expected_value, (
            f"{metric_name} của {node_id} = {value_pair}, kỳ vọng {expected_value}"
        )


@pytest.mark.smoke
def test_simulation_targets_isolated_and_labeled_on_prometheus(prom_client: httpx.Client):
    """TC-ENV-01/CLOUD-01/DC-01: Xác minh 4 target mô phỏng, nhãn PR #42, metric & cAdvisor relabel."""
    by_job = _require_all_sim_targets(prom_client)
    exp_targets = by_job["simulation-exporter"]
    bb_targets = by_job["blackbox-http"]

    for node_id, spec in SIMULATION_SERVICES.items():
        # 1. Kiểm tra simulation-exporter target
        exp_target = exp_targets[node_id]
        exp_labels = exp_target.get("labels", {})
        assert exp_target.get("health") == "up", (
            f"Target simulation-exporter {node_id} chưa UP: {exp_target.get('lastError')}"
        )
        assert exp_target.get("scrapeInterval") == "15s"

        for label_key, expected_val in spec["prometheus_labels"].items():
            assert exp_labels.get(label_key) == expected_val, (
                f"Target {node_id} (simulation-exporter) lệch nhãn '{label_key}': "
                f"nhận '{exp_labels.get(label_key)}', kỳ vọng '{expected_val}'"
            )
        assert exp_labels.get("workload_mode") == spec["workload_mode"], exp_labels
        assert exp_labels.get("source") == spec["source_by_job"]["simulation-exporter"], exp_labels

        # 2. Kiểm tra blackbox-http target cho 4 simulation endpoints
        assert node_id in bb_targets, f"Thiếu target {node_id} trong job blackbox-http"
        bb_target = bb_targets[node_id]
        bb_labels = bb_target.get("labels", {})
        assert bb_target.get("health") == "up", (
            f"Target blackbox-http {node_id} chưa UP: {bb_target.get('lastError')}"
        )
        for label_key, expected_val in spec["prometheus_labels"].items():
            assert bb_labels.get(label_key) == expected_val, (
                f"Target {node_id} (blackbox-http) lệch nhãn '{label_key}': "
                f"nhận '{bb_labels.get(label_key)}', kỳ vọng '{expected_val}'"
            )
        assert bb_labels.get("source") == spec["source_by_job"]["blackbox-http"], bb_labels

    # 3. Kiểm tra metrics mới sau PR #42: infrawatch_simulation_up & infrawatch_simulation_entity_available
    _assert_latest_gauge_value(prom_client, "infrawatch_simulation_up", 1.0)
    _assert_latest_gauge_value(prom_client, "infrawatch_simulation_entity_available", 1.0)

    # 4. Kiểm tra nhãn relabel của cAdvisor (container_label_{region,zone,dc,rack} -> region/zone/dc/rack)
    cad_res = prom_client.get(
        "/api/v1/query",
        params={"query": 'container_memory_working_set_bytes{simulation="true"}'},
    )
    assert cad_res.status_code == 200
    cad_series = cad_res.json().get("data", {}).get("result", [])
    cad_by_node = {
        item.get("metric", {}).get("node_id"): item.get("metric", {})
        for item in cad_series
        if item.get("metric", {}).get("node_id") in SIMULATION_SERVICES
    }
    missing_cad = sorted(set(SIMULATION_SERVICES) - set(cad_by_node))
    assert not missing_cad, (
        f"cAdvisor thiếu series simulation='true' cho {missing_cad}; kiểm tra metric_relabel_configs."
    )
    for node_id, spec in SIMULATION_SERVICES.items():
        cad_labels = cad_by_node[node_id]
        # PR #59 bỏ relabel tĩnh source='docker-cadvisor' ở job cadvisor; chỉ kiểm tra nếu nhãn còn xuất hiện
        if "source" in cad_labels:
            assert cad_labels["source"] == spec["source_by_job"]["cadvisor"], cad_labels
        assert cad_labels.get("entity_type") == spec["entity_type"], cad_labels
        domain_keys = ("region", "zone") if spec["environment"] == "cloud" else ("dc", "rack")
        for key in domain_keys:
            assert cad_labels.get(key) == spec[key], (
                f"cAdvisor không xuất nhãn '{key}' cho {node_id} (nhận '{cad_labels.get(key)}', "
                f"kỳ vọng '{spec[key]}') — kiểm tra relabel container_label_{key} trên cAdvisor v0.61.1."
            )


@pytest.mark.api
def test_simulation_prometheus_to_backend_label_metadata_mapping(
    prom_client: httpx.Client, backend_client: httpx.Client
):
    """TC-ENV-01/CLOUD-01/DC-01: Đối chiếu mapping node_id & environment_id giữa Prometheus và Backend."""
    by_job = _require_all_sim_targets(prom_client)
    exp_targets = by_job["simulation-exporter"]

    envs_body = _backend_get_or_skip(
        backend_client, ENVIRONMENTS_PATH, params={"page_size": 100}
    )
    nodes_body = _backend_get_or_skip(
        backend_client, NODES_PATH, params={"page_size": 100}
    )

    envs_by_id = {str(e["id"]): e for e in envs_body.get("data", [])}
    nodes_by_node_id = {n["node_id"]: n for n in nodes_body.get("data", [])}

    missing_in_db = sorted(set(SIMULATION_SERVICES) - set(nodes_by_node_id))
    if missing_in_db:
        pytest.skip(
            f"Blocked: Backend/PostgreSQL chưa đồng bộ các node mô phỏng qua node_id: {missing_in_db}"
        )

    env_ids_by_prom_env: dict[str, set[str]] = {"local": set(), "cloud": set(), "dc": set()}

    for node_id, spec in SIMULATION_SERVICES.items():
        prom_labels = exp_targets[node_id].get("labels", {})
        db_node = nodes_by_node_id[node_id]
        env_id = str(db_node["environment_id"])

        assert env_id in envs_by_id, f"Node {node_id} trỏ environment_id không tồn tại: {env_id}"
        assert db_node.get("env_type") == spec["backend_env_type"], (
            f"Node {node_id} (Prom env={prom_labels.get('environment')}) có "
            f"env_type={db_node.get('env_type')}, kỳ vọng {spec['backend_env_type']}"
        )
        assert envs_by_id[env_id].get("type") == spec["backend_env_type"]
        env_ids_by_prom_env[spec["environment"]].add(env_id)

    if LOCAL_NODE_ID in nodes_by_node_id:
        local_node = nodes_by_node_id[LOCAL_NODE_ID]
        assert local_node.get("env_type") == "ON_PREM"
        env_ids_by_prom_env["local"].add(str(local_node["environment_id"]))
        assert env_ids_by_prom_env["local"].isdisjoint(env_ids_by_prom_env["dc"]), (
            "Vi phạm BR-015: local và dc cùng ON_PREM nhưng dùng chung environment_id"
        )

    assert len(env_ids_by_prom_env["cloud"]) == 1, (
        f"2 Cloud instances phải cùng 1 environment_id: {env_ids_by_prom_env['cloud']}"
    )
    assert len(env_ids_by_prom_env["dc"]) == 1, (
        f"2 DC nodes phải cùng 1 environment_id: {env_ids_by_prom_env['dc']}"
    )
    assert env_ids_by_prom_env["cloud"].isdisjoint(env_ids_by_prom_env["dc"]), (
        "Vi phạm BR-015: CLOUD và DC dùng chung environment_id"
    )


@pytest.mark.api
def test_simulation_environment_filtering_and_node_isolation(
    prom_client: httpx.Client, backend_client: httpx.Client
):
    """TC-CLOUD-01 & TC-DC-01: Lọc GET /api/v1/nodes?environment_id=... không trộn lẫn Cloud/DC."""
    _require_all_sim_targets(prom_client)
    nodes_body = _backend_get_or_skip(
        backend_client, NODES_PATH, params={"page_size": 100}
    )
    nodes_by_node_id = {n["node_id"]: n for n in nodes_body.get("data", [])}
    missing_in_db = sorted(set(SIMULATION_SERVICES) - set(nodes_by_node_id))
    if missing_in_db:
        pytest.skip(
            f"Blocked: Backend/PostgreSQL chưa đồng bộ các node mô phỏng: {missing_in_db}"
        )

    cloud_env_id = str(nodes_by_node_id["cloud-instance-01"]["environment_id"])
    dc_env_id = str(nodes_by_node_id["dc-node-01"]["environment_id"])

    cloud_filtered = _backend_get_or_skip(
        backend_client, NODES_PATH, params={"environment_id": cloud_env_id, "page_size": 100}
    )
    cloud_node_ids = {n["node_id"] for n in cloud_filtered.get("data", [])}
    assert {"cloud-instance-01", "cloud-instance-02"}.issubset(cloud_node_ids)
    assert cloud_node_ids.isdisjoint({"dc-node-01", "dc-node-02", LOCAL_NODE_ID})

    dc_filtered = _backend_get_or_skip(
        backend_client, NODES_PATH, params={"environment_id": dc_env_id, "page_size": 100}
    )
    dc_node_ids = {n["node_id"] for n in dc_filtered.get("data", [])}
    assert {"dc-node-01", "dc-node-02"}.issubset(dc_node_ids)
    assert dc_node_ids.isdisjoint({"cloud-instance-01", "cloud-instance-02", LOCAL_NODE_ID})
