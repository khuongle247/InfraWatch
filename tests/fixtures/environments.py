"""Standardized environment, host, and container fixtures for InfraWatch QA.

Aligned with:
- docker-compose.yml (7 core containers + infrawatch-frontend)
- backend/app/models/enums.py (EnvironmentTypeEnum: ON_PREM / CLOUD)
- backend/app/schemas/environment.py
"""

from __future__ import annotations

from typing import Any

LOCAL_HOST_NAME = "infrawatch-server"

# 7 core containers verified in lab baseline (docker-compose.yml)
CORE_CONTAINERS: tuple[str, ...] = (
    "infrawatch-prometheus",
    "infrawatch-alertmanager",
    "infrawatch-node-exporter",
    "infrawatch-cadvisor",
    "infrawatch-blackbox-exporter",
    "infrawatch-backend",
    "infrawatch-grafana",
)

# 8th service defined in docker-compose.yml (`frontend`); W06 React foundation was
# reverted in PR #21, so runtime presence depends on frontend build/deployment.
FRONTEND_CONTAINER = "infrawatch-frontend"
FRONTEND_STATUS_NOTE = (
    "Defined in docker-compose.yml (`frontend`); runtime availability depends on "
    "M04 frontend deployment after PR #21 revert."
)

ALL_COMPOSE_CONTAINERS: tuple[str, ...] = CORE_CONTAINERS + (FRONTEND_CONTAINER,)


def _with_suffix(base: str, suffix: str) -> str:
    cleaned = suffix.strip().lstrip("-_")
    return f"{base}-{cleaned}" if cleaned else base


def build_local_environment(suffix: str = "") -> dict[str, Any]:
    """Build standardized ENV-LOCAL (ON_PREM) fixture with optional unique suffix."""
    return {
        "name": _with_suffix("ENV-LOCAL", suffix),
        "type": "ON_PREM",
        "description": "Local lab host environment (infrawatch-server)",
        "metadata": {
            "environment": "local",
            "site": "hcm-lab",
            "cluster": "infrawatch-local",
            "is_simulated": False,
            "frontend_status_note": FRONTEND_STATUS_NOTE,
        },
        "nodes": [
            {
                "node_id": _with_suffix(LOCAL_HOST_NAME, suffix),
                "hostname": _with_suffix(LOCAL_HOST_NAME, suffix),
                "environment": "local",
                "site": "hcm-lab",
                "cluster": "infrawatch-local",
                "is_simulated": False,
            }
        ],
        "containers": list(CORE_CONTAINERS),
        "all_compose_containers": list(ALL_COMPOSE_CONTAINERS),
    }


def build_cloud_environment(suffix: str = "") -> dict[str, Any]:
    """Build standardized ENV-CLOUD (CLOUD, 2 simulated instances) fixture."""
    return {
        "name": _with_suffix("ENV-CLOUD", suffix),
        "type": "CLOUD",
        "description": "Simulated Cloud environment with 2 VM instances",
        "metadata": {
            "environment": "cloud",
            "site": "aws-ap-southeast-1",
            "cluster": "cloud-prod-01",
            "is_simulated": True,
            "simulation": "true",
        },
        "nodes": [
            {
                "node_id": _with_suffix("cloud-vm-01", suffix),
                "hostname": _with_suffix("cloud-vm-01", suffix),
                "environment": "cloud",
                "site": "aws-ap-southeast-1",
                "cluster": "cloud-prod-01",
                "is_simulated": True,
                "metadata": {
                    "provider": "aws",
                    "region": "ap-southeast-1",
                    "instance_type": "t3.medium",
                    "simulation": "true",
                },
            },
            {
                "node_id": _with_suffix("cloud-vm-02", suffix),
                "hostname": _with_suffix("cloud-vm-02", suffix),
                "environment": "cloud",
                "site": "aws-ap-southeast-1",
                "cluster": "cloud-prod-01",
                "is_simulated": True,
                "metadata": {
                    "provider": "aws",
                    "region": "ap-southeast-1",
                    "instance_type": "t3.large",
                    "simulation": "true",
                },
            },
        ],
    }


def build_dc_environment(suffix: str = "") -> dict[str, Any]:
    """Build standardized ENV-DC (ON_PREM, 2 simulated DC nodes) fixture."""
    return {
        "name": _with_suffix("ENV-DC", suffix),
        "type": "ON_PREM",
        "description": "Simulated Data Center environment with 2 rack nodes",
        "metadata": {
            "environment": "dc",
            "site": "dc-hcm-01",
            "cluster": "dc-rack-01",
            "is_simulated": True,
            "simulation": "true",
        },
        "nodes": [
            {
                "node_id": _with_suffix("dc-node-01", suffix),
                "hostname": _with_suffix("dc-node-01", suffix),
                "environment": "dc",
                "site": "dc-hcm-01",
                "cluster": "dc-rack-01",
                "is_simulated": True,
                "metadata": {
                    "dc_id": "dc-hcm-01",
                    "rack_id": "rack-a01",
                    "simulation": "true",
                },
            },
            {
                "node_id": _with_suffix("dc-node-02", suffix),
                "hostname": _with_suffix("dc-node-02", suffix),
                "environment": "dc",
                "site": "dc-hcm-01",
                "cluster": "dc-rack-01",
                "is_simulated": True,
                "metadata": {
                    "dc_id": "dc-hcm-01",
                    "rack_id": "rack-a02",
                    "simulation": "true",
                },
            },
        ],
    }


def build_all_environments(suffix: str = "") -> dict[str, dict[str, Any]]:
    """Return a dictionary of all 3 standardized environments (local, cloud, dc)."""
    return {
        "local": build_local_environment(suffix=suffix),
        "cloud": build_cloud_environment(suffix=suffix),
        "dc": build_dc_environment(suffix=suffix),
    }
