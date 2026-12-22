"""Standardized environment, host, and container fixtures for InfraWatch QA.

Aligned with:
- docker-compose.yml (7 original core containers + infrawatch-postgres-1 PR #41 + infrawatch-frontend)
- docker-compose.simulation.yml (PR #31 + PR #42: 4 W07 simulation services on port 8001)
- infrastructure/prometheus/prometheus.yml (active local labels & simulation contract post PR #42)
- backend/app/models/enums.py (EnvironmentTypeEnum: ON_PREM / CLOUD)
- backend/app/schemas/environment.py
"""

from __future__ import annotations

from typing import Any

LOCAL_HOST_NAME = "InfraWatch-server"
LOCAL_NODE_ID = "monitoring-vm-01"
LAB_SITE = "lab-site-01"
LAB_CLUSTER = "infrawatch-lab"

# 8 core containers verified in lab baseline (docker-compose.yml: 7 monitoring/backend + postgres-1 from PR #41)
POSTGRES_CONTAINER = "infrawatch-postgres-1"
CORE_CONTAINERS: tuple[str, ...] = (
    "infrawatch-prometheus",
    "infrawatch-alertmanager",
    "infrawatch-node-exporter",
    "infrawatch-cadvisor",
    "infrawatch-blackbox-exporter",
    "infrawatch-backend",
    "infrawatch-grafana",
    POSTGRES_CONTAINER,
)

# 9th service defined in docker-compose.yml (`frontend`); IF-010 React structure restored in PR #28/PR #47
FRONTEND_CONTAINER = "infrawatch-frontend"
FRONTEND_STATUS_NOTE = (
    "Defined in docker-compose.yml (`frontend`); W07 React topology merged in PR #45-#47, "
    "runtime availability depends on M04 container build/deployment."
)

ALL_COMPOSE_CONTAINERS: tuple[str, ...] = CORE_CONTAINERS + (FRONTEND_CONTAINER,)

# W07 simulation specification aligned with M03 & M02 (docker-compose.simulation.yml + prometheus.yml PR #42)
SIMULATION_PORT = 8001
SIMULATION_ENDPOINTS: tuple[str, ...] = ("/metrics", "/health")

SIMULATION_SERVICES: dict[str, dict[str, Any]] = {
    "cloud-instance-01": {
        "environment": "cloud",
        "backend_env_type": "CLOUD",
        "entity_type": "cloud_instance",
        "node_id": "cloud-instance-01",
        "service_name": "cloud-instance-01",
        "container_name": "infrawatch-cloud-instance-01",
        "port": SIMULATION_PORT,
        "endpoints": SIMULATION_ENDPOINTS,
        "role": "replay",
        "workload_mode": "replay",
        "source": "google-cluster-2019-nab-loghub",
        "source_by_job": {
            "simulation-exporter": "google-cluster-2019-nab-loghub",
            "blackbox-http": "simulation-health",
            "cadvisor": "docker-cadvisor",
        },
        "region": "lab-region-01",
        "zone": "lab-zone-01",
        "prometheus_labels": {
            "environment": "cloud",
            "entity_type": "cloud_instance",
            "node_id": "cloud-instance-01",
            "service_name": "cloud-instance-01",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "simulation": "true",
            "provider": "vmware-lab",
            "region": "lab-region-01",
            "zone": "lab-zone-01",
        },
    },
    "cloud-instance-02": {
        "environment": "cloud",
        "backend_env_type": "CLOUD",
        "entity_type": "cloud_instance",
        "node_id": "cloud-instance-02",
        "service_name": "cloud-instance-02",
        "container_name": "infrawatch-cloud-instance-02",
        "port": SIMULATION_PORT,
        "endpoints": SIMULATION_ENDPOINTS,
        "role": "baseline",
        "workload_mode": "baseline",
        "source": "normal-baseline",
        "source_by_job": {
            "simulation-exporter": "normal-baseline",
            "blackbox-http": "normal-baseline",
            "cadvisor": "docker-cadvisor",
        },
        "region": "lab-region-01",
        "zone": "lab-zone-02",
        "prometheus_labels": {
            "environment": "cloud",
            "entity_type": "cloud_instance",
            "node_id": "cloud-instance-02",
            "service_name": "cloud-instance-02",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "simulation": "true",
            "provider": "vmware-lab",
            "region": "lab-region-01",
            "zone": "lab-zone-02",
        },
    },
    "dc-node-01": {
        "environment": "dc",
        "backend_env_type": "ON_PREM",
        "entity_type": "dc_node",
        "node_id": "dc-node-01",
        "service_name": "dc-node-01",
        "container_name": "infrawatch-dc-node-01",
        "port": SIMULATION_PORT,
        "endpoints": SIMULATION_ENDPOINTS,
        "role": "replay",
        "workload_mode": "replay",
        "source": "google-cluster-2019-nab-loghub",
        "source_by_job": {
            "simulation-exporter": "google-cluster-2019-nab-loghub",
            "blackbox-http": "simulation-health",
            "cadvisor": "docker-cadvisor",
        },
        "dc": "lab-dc-01",
        "rack": "lab-rack-01",
        "prometheus_labels": {
            "environment": "dc",
            "entity_type": "dc_node",
            "node_id": "dc-node-01",
            "service_name": "dc-node-01",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "simulation": "true",
            "provider": "vmware-lab",
            "dc": "lab-dc-01",
            "rack": "lab-rack-01",
        },
    },
    "dc-node-02": {
        "environment": "dc",
        "backend_env_type": "ON_PREM",
        "entity_type": "dc_node",
        "node_id": "dc-node-02",
        "service_name": "dc-node-02",
        "container_name": "infrawatch-dc-node-02",
        "port": SIMULATION_PORT,
        "endpoints": SIMULATION_ENDPOINTS,
        "role": "baseline",
        "workload_mode": "baseline",
        "source": "normal-baseline",
        "source_by_job": {
            "simulation-exporter": "normal-baseline",
            "blackbox-http": "normal-baseline",
            "cadvisor": "docker-cadvisor",
        },
        "dc": "lab-dc-01",
        "rack": "lab-rack-02",
        "prometheus_labels": {
            "environment": "dc",
            "entity_type": "dc_node",
            "node_id": "dc-node-02",
            "service_name": "dc-node-02",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "simulation": "true",
            "provider": "vmware-lab",
            "dc": "lab-dc-01",
            "rack": "lab-rack-02",
        },
    },
}

SIMULATION_CONTAINERS: tuple[str, ...] = tuple(
    svc["container_name"] for svc in SIMULATION_SERVICES.values()
)


def _with_suffix(base: str, suffix: str) -> str:
    cleaned = suffix.strip().lstrip("-_")
    return f"{base}-{cleaned}" if cleaned else base


def build_local_environment(suffix: str = "") -> dict[str, Any]:
    """Build standardized ENV-LOCAL (ON_PREM) fixture aligned with prometheus.yml."""
    node_id = _with_suffix(LOCAL_NODE_ID, suffix)
    return {
        "name": _with_suffix("ENV-LOCAL", suffix),
        "type": "ON_PREM",
        "description": "Local lab host environment (monitoring-vm-01 / InfraWatch-server)",
        "metadata": {
            "environment": "local",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "provider": "local-virtualization",
            "is_simulated": False,
            "frontend_status_note": FRONTEND_STATUS_NOTE,
        },
        "nodes": [
            {
                "node_id": node_id,
                "hostname": _with_suffix(LOCAL_HOST_NAME, suffix),
                "environment": "local",
                "site": LAB_SITE,
                "cluster": LAB_CLUSTER,
                "provider": "local-virtualization",
                "is_simulated": False,
            }
        ],
        "containers": list(CORE_CONTAINERS),
        "all_compose_containers": list(ALL_COMPOSE_CONTAINERS),
    }


def _build_simulation_node(service_key: str, suffix: str = "") -> dict[str, Any]:
    spec = SIMULATION_SERVICES[service_key]
    node_id = _with_suffix(spec["node_id"], suffix)
    prom_labels = {
        **spec["prometheus_labels"],
        "node_id": node_id,
        "service_name": node_id,
    }
    node_meta: dict[str, Any] = {
        "provider": "vmware-lab",
        "entity_type": spec["entity_type"],
        "simulation": "true",
        "role": spec["role"],
        "workload_mode": spec["workload_mode"],
        "source": spec["source"],
        "port": spec["port"],
        "endpoints": list(spec["endpoints"]),
    }
    for domain_key in ("region", "zone", "dc", "rack"):
        if domain_key in spec:
            node_meta[domain_key] = spec[domain_key]
    return {
        "node_id": node_id,
        "hostname": node_id,
        "service_name": node_id,
        "container_name": _with_suffix(spec["container_name"], suffix),
        "environment": spec["environment"],
        "entity_type": spec["entity_type"],
        "site": LAB_SITE,
        "cluster": LAB_CLUSTER,
        "port": spec["port"],
        "endpoints": list(spec["endpoints"]),
        "role": spec["role"],
        "workload_mode": spec["workload_mode"],
        "source": spec["source"],
        "source_by_job": dict(spec["source_by_job"]),
        "is_simulated": True,
        "prometheus_labels": prom_labels,
        "metadata": node_meta,
    }


def build_cloud_environment(suffix: str = "") -> dict[str, Any]:
    """Build standardized ENV-CLOUD (CLOUD, 2 simulated instances) fixture."""
    return {
        "name": _with_suffix("ENV-CLOUD", suffix),
        "type": "CLOUD",
        "description": "Simulated Cloud environment (cloud-instance-01 replay, cloud-instance-02 baseline)",
        "metadata": {
            "environment": "cloud",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "provider": "vmware-lab",
            "region": "lab-region-01",
            "is_simulated": True,
            "simulation": "true",
        },
        "nodes": [
            _build_simulation_node("cloud-instance-01", suffix=suffix),
            _build_simulation_node("cloud-instance-02", suffix=suffix),
        ],
    }


def build_dc_environment(suffix: str = "") -> dict[str, Any]:
    """Build standardized ENV-DC (ON_PREM, 2 simulated DC nodes) fixture."""
    return {
        "name": _with_suffix("ENV-DC", suffix),
        "type": "ON_PREM",
        "description": "Simulated Data Center environment (dc-node-01 replay, dc-node-02 baseline)",
        "metadata": {
            "environment": "dc",
            "site": LAB_SITE,
            "cluster": LAB_CLUSTER,
            "provider": "vmware-lab",
            "dc": "lab-dc-01",
            "is_simulated": True,
            "simulation": "true",
        },
        "nodes": [
            _build_simulation_node("dc-node-01", suffix=suffix),
            _build_simulation_node("dc-node-02", suffix=suffix),
        ],
    }


def build_all_environments(suffix: str = "") -> dict[str, dict[str, Any]]:
    """Return a dictionary of all 3 standardized environments (local, cloud, dc)."""
    return {
        "local": build_local_environment(suffix=suffix),
        "cloud": build_cloud_environment(suffix=suffix),
        "dc": build_dc_environment(suffix=suffix),
    }
