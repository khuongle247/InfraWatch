"""Alertmanager v4 webhook & Incident lifecycle fixtures for InfraWatch QA.

Aligned with:
- infrastructure/prometheus/rules/{host,container,blackbox}_alerts.yml (15 rules)
- infrastructure/alertmanager/alertmanager.yml.example (INH-01..04)
- backend/app/models/enums.py (SeverityEnum, AlertStateEnum, IncidentStatusEnum)
- backend/app/schemas/incident.py (IncidentCreate, IncidentUpdate, resolution_note)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

ALERTMANAGER_WEBHOOK_VERSION = "4"

# 15 Prometheus Alert Rules (13 Core + 2 Monitoring Health from PR #16)
ALERT_RULES_15: dict[str, dict[str, Any]] = {
    "NodeDown": {"severity": "critical", "alert_class": "availability", "alert_group": None, "for": "30s"},
    "HostHighCpuUsageWarning": {"severity": "warning", "alert_class": "resource", "alert_group": "cpu", "for": "60s"},
    "HostHighCpuUsageCritical": {"severity": "critical", "alert_class": "resource", "alert_group": "cpu", "for": "30s"},
    "HostHighMemoryUsageWarning": {"severity": "warning", "alert_class": "resource", "alert_group": "memory", "for": "60s"},
    "HostHighMemoryUsageCritical": {"severity": "critical", "alert_class": "resource", "alert_group": "memory", "for": "30s"},
    "HostDiskSpaceFillingWarning": {"severity": "warning", "alert_class": "resource", "alert_group": "disk", "for": "60s"},
    "HostDiskSpaceFillingCritical": {"severity": "critical", "alert_class": "resource", "alert_group": "disk", "for": "30s"},
    "HostHighNetworkUsage": {"severity": "warning", "alert_class": "resource", "alert_group": "network", "for": "120s"},
    "ContainerHighCpuUsage": {"severity": "warning", "alert_class": "resource", "alert_group": "cpu", "for": "60s"},
    "ContainerHighMemoryUsage": {"severity": "warning", "alert_class": "resource", "alert_group": "memory", "for": "60s"},
    "ContainerDown": {"severity": "critical", "alert_class": "availability", "alert_group": None, "for": "30s"},
    "ServiceEndpointDown": {"severity": "critical", "alert_class": "availability", "alert_group": None, "for": "30s"},
    "BlackboxHighLatency": {"severity": "warning", "alert_class": "performance", "alert_group": None, "for": "60s"},
    "ScrapeTargetDown": {"severity": "critical", "alert_class": "monitoring_health", "alert_group": None, "for": "30s"},
    "HostMetricsStale": {"severity": "warning", "alert_class": "monitoring_health", "alert_group": None, "for": "0s"},
}

INHIBITION_RULES_4: dict[str, dict[str, Any]] = {
    "INH-01": {
        "source": "NodeDown",
        "targets": (
            "ScrapeTargetDown",
            "ServiceEndpointDown",
            "BlackboxHighLatency",
            "ContainerDown",
            "HostHighCpuUsageWarning",
            "HostHighCpuUsageCritical",
            "HostHighMemoryUsageWarning",
            "HostHighMemoryUsageCritical",
            "HostDiskSpaceFillingWarning",
            "HostDiskSpaceFillingCritical",
            "HostHighNetworkUsage",
        ),
        "equal": ("environment", "node_id"),
    },
    "INH-02": {
        "source_severity": "critical",
        "target_severity": "warning",
        "alert_class": "resource",
        "equal": ("environment", "node_id", "alert_group"),
    },
    "INH-03": {
        "source": "ContainerDown",
        "targets": ("ServiceEndpointDown", "BlackboxHighLatency"),
        "equal": ("environment", "cluster", "service_name"),
    },
    "INH-04": {
        "source": "ScrapeTargetDown",
        "source_job": "cadvisor",
        "targets": ("ContainerDown",),
        "equal": ("environment", "node_id"),
    },
}


def _utc_iso(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_alert_item(
    alertname: str = "HostHighCpuUsageCritical",
    status: str = "firing",
    *,
    severity: str | None = None,
    environment: str = "local",
    site: str = "hcm-lab",
    cluster: str = "infrawatch-local",
    node_id: str = "infrawatch-server",
    instance: str = "node-exporter:9100",
    service_name: str = "infrawatch-backend",
    alert_group: str | None = None,
    alert_class: str | None = None,
    fingerprint: str | None = None,
    extra_labels: dict[str, str] | None = None,
    starts_at: str | None = None,
    ends_at: str | None = None,
) -> dict[str, Any]:
    """Build a single Alertmanager v4 alert item matching M03 rule labels."""
    rule_meta = ALERT_RULES_15.get(alertname, {})
    resolved_severity = (severity or rule_meta.get("severity") or "warning").lower()
    resolved_class = alert_class or rule_meta.get("alert_class") or "resource"
    resolved_group = alert_group if alert_group is not None else rule_meta.get("alert_group")
    fp = fingerprint or f"qa-test-{uuid4().hex[:12]}"
    if not fp.startswith("qa-test-"):
        fp = f"qa-test-{fp}"

    labels: dict[str, str] = {
        "alertname": alertname,
        "severity": resolved_severity,
        "environment": environment,
        "site": site,
        "cluster": cluster,
        "node_id": node_id,
        "instance": instance,
        "service_name": service_name,
        "alert_class": resolved_class,
    }
    if resolved_group:
        labels["alert_group"] = resolved_group
    if extra_labels:
        labels.update(extra_labels)

    start_iso = starts_at or _utc_iso()
    end_iso = (
        ends_at
        if ends_at is not None
        else (_utc_iso() if status == "resolved" else "0001-01-01T00:00:00Z")
    )

    return {
        "status": status,
        "labels": labels,
        "annotations": {
            "summary": f"[QA Test] {alertname} on {node_id} [{environment}]",
            "description": f"Synthetic QA alert payload for {alertname} ({status}).",
        },
        "startsAt": start_iso,
        "endsAt": end_iso,
        "generatorURL": "http://prometheus:9090/graph",
        "fingerprint": fp,
    }


def build_alertmanager_webhook_payload(
    alerts: list[dict[str, Any]] | None = None,
    *,
    status: str = "firing",
    receiver: str = "telegram-notifications",
) -> dict[str, Any]:
    """Build a complete Alertmanager v4 webhook payload."""
    alert_list = alerts if alerts is not None else [build_alert_item(status=status)]
    first_labels = alert_list[0]["labels"] if alert_list else {}
    return {
        "version": ALERTMANAGER_WEBHOOK_VERSION,
        "groupKey": f"{{}}:{uuid4().hex[:8]}",
        "truncatedAlerts": 0,
        "status": status,
        "receiver": receiver,
        "groupLabels": {
            "alertname": first_labels.get("alertname", "HostHighCpuUsageCritical"),
            "environment": first_labels.get("environment", "local"),
            "site": first_labels.get("site", "hcm-lab"),
            "node_id": first_labels.get("node_id", "infrawatch-server"),
            "service_name": first_labels.get("service_name", "infrawatch-backend"),
        },
        "commonLabels": dict(first_labels),
        "commonAnnotations": (
            dict(alert_list[0]["annotations"]) if alert_list else {}
        ),
        "externalURL": "http://alertmanager:9093",
        "alerts": alert_list,
    }


def build_inhibition_pair_payloads(rule_id: str) -> dict[str, dict[str, Any]]:
    """Return source and target Alertmanager alerts for INH-01..04 testing."""
    if rule_id == "INH-01":
        source = build_alert_item("NodeDown", "firing", service_name="node-exporter")
        target = build_alert_item("HostHighCpuUsageCritical", "firing", service_name="node-exporter")
    elif rule_id == "INH-02":
        source = build_alert_item("HostHighCpuUsageCritical", "firing", alert_group="cpu", alert_class="resource")
        target = build_alert_item("HostHighCpuUsageWarning", "firing", alert_group="cpu", alert_class="resource")
    elif rule_id == "INH-03":
        source = build_alert_item("ContainerDown", "firing", service_name="infrawatch-backend")
        target = build_alert_item("ServiceEndpointDown", "firing", service_name="infrawatch-backend")
    elif rule_id == "INH-04":
        source = build_alert_item(
            "ScrapeTargetDown",
            "firing",
            service_name="infrawatch-cadvisor",
            extra_labels={"job": "cadvisor"},
        )
        target = build_alert_item("ContainerDown", "firing", service_name="infrawatch-backend")
    else:
        raise ValueError(f"Unsupported inhibition rule_id: {rule_id}")
    return {"source": source, "target": target}


def build_incident_create_payload(
    environment_id: str,
    *,
    alert_fingerprint: str | None = None,
    alert_name: str = "HostHighCpuUsageCritical",
    severity: str = "CRITICAL",
    suffix: str = "",
) -> dict[str, Any]:
    """Build a valid IncidentCreate payload aligned with backend/app/schemas/incident.py."""
    fp = alert_fingerprint or f"qa-test-{uuid4().hex[:12]}"
    title_suffix = f" [{suffix}]" if suffix else ""
    return {
        "title": f"[QA] {alert_name} on infrawatch-server{title_suffix}",
        "description": "Synthetic QA incident for lifecycle & BR-009..011 verification.",
        "severity": severity,
        "started_at": _utc_iso(),
        "environment_id": environment_id,
        "alerts": [
            {
                "alert_fingerprint": fp,
                "alert_name": alert_name,
                "labels_snapshot": {
                    "alertname": alert_name,
                    "severity": severity.lower(),
                    "environment": "local",
                    "site": "hcm-lab",
                    "cluster": "infrawatch-local",
                    "node_id": "infrawatch-server",
                    "service_name": "infrawatch-backend",
                    "alert_class": ALERT_RULES_15.get(alert_name, {}).get("alert_class", "resource"),
                },
            }
        ],
    }


def build_incident_lifecycle_transitions() -> list[dict[str, Any]]:
    """Return ordered PATCH payloads for DETECTED -> ACKNOWLEDGED -> INVESTIGATING -> RESOLVED -> CLOSED."""
    return [
        {"status": "ACKNOWLEDGED"},
        {"status": "INVESTIGATING"},
        {
            "status": "RESOLVED",
            "resolution_note": "Root cause mitigated and service metrics returned to baseline.",
        },
        {"status": "CLOSED"},
    ]


def build_incident_boundary_scenarios(environment_id: str) -> dict[str, Any]:
    """Return boundary payloads for resolution_note validation, BR-009/010, and BR-011."""
    shared_fp = f"qa-test-dup-{uuid4().hex[:8]}"
    return {
        "missing_resolution_note": {
            "status": "RESOLVED",
            "resolution_note": "   ",
        },
        "duplicate_fingerprint_incident": build_incident_create_payload(
            environment_id,
            alert_fingerprint=shared_fp,
            alert_name="ContainerDown",
            severity="CRITICAL",
            suffix="dup-check",
        ),
        "duplicate_alert_link": {
            "alert_fingerprint": shared_fp,
            "alert_name": "ContainerDown",
            "labels_snapshot": {
                "alertname": "ContainerDown",
                "environment": "local",
                "node_id": "infrawatch-server",
                "service_name": "infrawatch-backend",
            },
        },
        "br011_resolved_webhook": build_alertmanager_webhook_payload(
            alerts=[
                build_alert_item(
                    "ContainerDown",
                    status="resolved",
                    service_name="infrawatch-backend",
                    fingerprint=shared_fp,
                )
            ],
            status="resolved",
        ),
    }
