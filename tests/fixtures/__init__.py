"""Standardized QA test fixtures and payload builders for InfraWatch (M06)."""

from tests.fixtures.alerts_incidents import (
    ALERT_RULES_15,
    ALERTMANAGER_WEBHOOK_VERSION,
    INHIBITION_RULES_4,
    build_alert_item,
    build_alertmanager_webhook_payload,
    build_incident_boundary_scenarios,
    build_incident_create_payload,
    build_incident_lifecycle_transitions,
    build_inhibition_pair_payloads,
)
from tests.fixtures.environments import (
    ALL_COMPOSE_CONTAINERS,
    CORE_CONTAINERS,
    FRONTEND_CONTAINER,
    FRONTEND_STATUS_NOTE,
    LOCAL_HOST_NAME,
    build_all_environments,
    build_cloud_environment,
    build_dc_environment,
    build_local_environment,
)

__all__ = [
    "ALERTMANAGER_WEBHOOK_VERSION",
    "ALERT_RULES_15",
    "ALL_COMPOSE_CONTAINERS",
    "CORE_CONTAINERS",
    "FRONTEND_CONTAINER",
    "FRONTEND_STATUS_NOTE",
    "INHIBITION_RULES_4",
    "LOCAL_HOST_NAME",
    "build_alert_item",
    "build_alertmanager_webhook_payload",
    "build_all_environments",
    "build_cloud_environment",
    "build_dc_environment",
    "build_incident_boundary_scenarios",
    "build_incident_create_payload",
    "build_incident_lifecycle_transitions",
    "build_inhibition_pair_payloads",
    "build_local_environment",
]
