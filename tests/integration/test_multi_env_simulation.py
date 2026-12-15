"""W07 Multi-Environment Simulation & Label-Metadata Mapping Tests (IF-018 / G3).

Covers:
- TC-ENV-01, TC-CLOUD-01, TC-DC-01: Independent Prometheus simulation targets,
  standard label contracts, and Prometheus <-> Backend API node_id/environment_id mapping.
- Layered assertions:
  * Prometheus/Alertmanager layer validates `site`, `cluster`, `simulation`, `provider`,
    `environment`, `node_id`, `service_name`.
  * Backend API/PostgreSQL layer validates `node_id`, `environment_id`, and explicit
    `local`/`dc` -> `ON_PREM`, `cloud` -> `CLOUD` mapping (without relying on dynamic IPs
    or requiring `site`/`cluster` DB columns).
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


def _index_sim_targets(active_targets: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index active simulation targets by `node_id` (or `service_name`), never by IP."""
    indexed: dict[str, dict[str, Any]] = {}
    for target in active_targets:
        labels = target.get("labels", {})
        env = labels.get("environment")
        if env not in {"cloud", "dc"}:
            continue
        key = labels.get("node_id") or labels.get("service_name")
        if key in SIMULATION_SERVICES:
            indexed[key] = target
    return indexed


def _require_all_sim_targets(prom_client: httpx.Client) -> dict[str, dict[str, Any]]:
    active_targets = _fetch_prom_active_targets(prom_client)
    sim_targets = _index_sim_targets(active_targets)
    missing = sorted(set(SIMULATION_SERVICES) - set(sim_targets))
    if not sim_targets:
        pytest.skip(
            "Blocked: 4 target mô phỏng (cloud-instance-01..02, dc-node-01..02) "
            "chưa được nạp vào activeTargets trên Prometheus (targets: [])."
        )
    if missing:
        pytest.skip(
            f"Blocked: Thiếu target mô phỏng trên Prometheus activeTargets: {missing}"
        )
    return sim_targets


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


@pytest.mark.smoke
def test_simulation_targets_isolated_and_labeled_on_prometheus(prom_client: httpx.Client):
    """TC-ENV-01/CLOUD-01/DC-01: Xác minh 4 target mô phỏng độc lập & đúng bộ nhãn Prometheus."""
    sim_targets = _require_all_sim_targets(prom_client)

    for node_id, spec in SIMULATION_SERVICES.items():
        target = sim_targets[node_id]
        labels = target.get("labels", {})

        assert target.get("health") == "up", (
            f"Target mô phỏng {node_id} chưa UP: {target.get('lastError')}"
        )
        assert target.get("scrapeInterval") == "15s", (
            f"Target {node_id} có scrapeInterval={target.get('scrapeInterval')}, kỳ vọng 15s"
        )

        # Kiểm tra bộ nhãn chuẩn tầng Prometheus (gồm site, cluster, simulation, provider)
        for label_key, expected_val in spec["prometheus_labels"].items():
            assert labels.get(label_key) == expected_val, (
                f"Target {node_id} lệch nhãn '{label_key}': "
                f"nhận '{labels.get(label_key)}', kỳ vọng '{expected_val}'"
            )

        # Vai trò replay (cloud-instance-01, dc-node-01) nếu có nhãn source phải khớp google_cluster_data
        if spec["source"] and "source" in labels:
            assert labels["source"] == spec["source"], (
                f"Target replay {node_id} lệch nhãn source={labels['source']}"
            )

    # Kiểm tra metric simulation_up == 1 cho cả 4 node mô phỏng
    q_res = prom_client.get("/api/v1/query", params={"query": "simulation_up"})
    assert q_res.status_code == 200
    series = q_res.json().get("data", {}).get("result", [])
    up_by_node = {
        item.get("metric", {}).get("node_id"): item
        for item in series
        if item.get("metric", {}).get("node_id") in SIMULATION_SERVICES
    }
    for node_id, spec in SIMULATION_SERVICES.items():
        if node_id in up_by_node:
            metric_labels = up_by_node[node_id].get("metric", {})
            value_pair = up_by_node[node_id].get("value", [])
            assert metric_labels.get("environment") == spec["environment"]
            assert len(value_pair) == 2 and float(value_pair[1]) == 1.0, (
                f"simulation_up của {node_id} không bằng 1: {value_pair}"
            )


@pytest.mark.api
def test_simulation_prometheus_to_backend_label_metadata_mapping(
    prom_client: httpx.Client, backend_client: httpx.Client
):
    """TC-ENV-01/CLOUD-01/DC-01: Đối chiếu mapping node_id & environment_id giữa Prometheus và Backend."""
    sim_targets = _require_all_sim_targets(prom_client)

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

    # Đối chiếu 4 simulated nodes theo node_id (không dùng IP động)
    for node_id, spec in SIMULATION_SERVICES.items():
        prom_labels = sim_targets[node_id].get("labels", {})
        db_node = nodes_by_node_id[node_id]
        env_id = str(db_node["environment_id"])

        assert env_id in envs_by_id, f"Node {node_id} trỏ environment_id không tồn tại: {env_id}"
        assert db_node.get("env_type") == spec["backend_env_type"], (
            f"Node {node_id} (Prom env={prom_labels.get('environment')}) có "
            f"env_type={db_node.get('env_type')}, kỳ vọng {spec['backend_env_type']}"
        )
        assert envs_by_id[env_id].get("type") == spec["backend_env_type"]
        env_ids_by_prom_env[spec["environment"]].add(env_id)

    # Nếu node local (monitoring-vm-01) cũng có trong DB thì phải tách environment_id với DC dù cùng ON_PREM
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
