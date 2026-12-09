#!/usr/bin/env bash
# ==============================================================================
# InfraWatch Health Check Utility
# Description: Verifies connectivity and status of all core monitoring services.
# ==============================================================================

set -uo pipefail

echo "=========================================================="
echo "          InfraWatch Services Health Inspection           "
echo "=========================================================="

SERVICES=(
    "Prometheus:http://localhost:9090/-/healthy"
    "Alertmanager:http://localhost:9093/-/healthy"
    "Node-Exporter:http://localhost:9100"
    "cAdvisor:http://localhost:8080/healthz"
    "Grafana:http://localhost:3001/api/health"
    "Blackbox-Exporter:http://localhost:9115"
)

EXPECTED_ALERTS=(
    NodeDown
    ScrapeTargetDown
    HostMetricsStale
    HostHighCpuUsageWarning
    HostHighCpuUsageCritical
    HostHighMemoryUsageWarning
    HostHighMemoryUsageCritical
    HostDiskSpaceFillingWarning
    HostDiskSpaceFillingCritical
    HostHighNetworkUsage
    ContainerHighCpuUsage
    ContainerHighMemoryUsage
    ContainerDown
    ServiceEndpointDown
    BlackboxHighLatency
)

TOTAL=0
SUCCESS=0

record_result() {
    local name="$1"
    local healthy="$2"
    TOTAL=$((TOTAL + 1))
    if [ "$healthy" -eq 1 ]; then
        echo "✅ $name"
        SUCCESS=$((SUCCESS + 1))
    else
        echo "❌ $name"
    fi
}

for item in "${SERVICES[@]}"; do
    NAME="${item%%:*}"
    URL="${item#*:}"

    echo -n "Checking [$NAME] at $URL ... "
    
    if curl -s --max-time 3 -o /dev/null -w "%{http_code}" "$URL" | grep -qE "200|302|401"; then
        record_result "$NAME" 1
    else
        record_result "$NAME (unreachable or non-healthy response)" 0
    fi
done

if ! command -v jq >/dev/null 2>&1; then
    record_result "Prometheus API checks require jq" 0
else
    TARGETS_JSON="$(curl -fsS --max-time 5 http://localhost:9090/api/v1/targets 2>/dev/null)"
    if [ -z "$TARGETS_JSON" ]; then
        record_result "Prometheus targets API unavailable" 0
    else
        REQUIRED_JOBS=(prometheus node-exporter-local cadvisor alertmanager blackbox-exporter blackbox-http blackbox-tcp)
        for job in "${REQUIRED_JOBS[@]}"; do
            TARGET_COUNT="$(jq -r --arg job "$job" '[.data.activeTargets[]? | select(.labels.job == $job)] | length' <<<"$TARGETS_JSON")"
            UP_COUNT="$(jq -r --arg job "$job" '[.data.activeTargets[]? | select(.labels.job == $job and .health == "up")] | length' <<<"$TARGETS_JSON")"
            if [ "$TARGET_COUNT" -gt 0 ] && [ "$TARGET_COUNT" -eq "$UP_COUNT" ]; then
                record_result "Prometheus target job $job ($UP_COUNT/$TARGET_COUNT UP)" 1
            else
                echo "   Targets in $job:"
                jq -r --arg job "$job" '.data.activeTargets[]? | select(.labels.job == $job) | "   - \(.labels.instance): \(.health) \(.lastError)"' <<<"$TARGETS_JSON"
                record_result "Prometheus target job $job ($UP_COUNT/$TARGET_COUNT UP)" 0
            fi
        done

        MISSING_IDENTITY_LABELS="$(jq -r '
            .data.activeTargets[]?
            | select(
                (.labels.environment // "") == "" or
                (.labels.site // "") == "" or
                (.labels.cluster // "") == "" or
                (.labels.node_id // "") == ""
              )
            | "\(.labels.job // "unknown")@\(.labels.instance // "unknown")"
        ' <<<"$TARGETS_JSON")"
        if [ -z "$MISSING_IDENTITY_LABELS" ]; then
            record_result "Prometheus target identity labels" 1
        else
            echo "$MISSING_IDENTITY_LABELS" | sed 's/^/   - /'
            record_result "Prometheus target identity labels" 0
        fi

        MISSING_SERVICE_LABELS="$(jq -r '
            .data.activeTargets[]?
            | select(
                (.labels.job == "blackbox-http" or .labels.job == "blackbox-tcp") and
                (.labels.service_name // "") == ""
              )
            | "\(.labels.job)@\(.labels.instance // "unknown")"
        ' <<<"$TARGETS_JSON")"
        if [ -z "$MISSING_SERVICE_LABELS" ]; then
            record_result "Blackbox target service_name labels" 1
        else
            echo "$MISSING_SERVICE_LABELS" | sed 's/^/   - /'
            record_result "Blackbox target service_name labels" 0
        fi

        RULES_JSON="$(curl -fsS --max-time 5 'http://localhost:9090/api/v1/rules?type=alert' 2>/dev/null)"
        if [ -z "$RULES_JSON" ]; then
            record_result "Prometheus rules API unavailable" 0
        else
            RULE_COUNT="$(jq -r '[.data.groups[]?.rules[]? | select(.type == "alerting")] | length' <<<"$RULES_JSON")"
            MISSING_ALERTS=()
            for alert in "${EXPECTED_ALERTS[@]}"; do
                if ! jq -e --arg alert "$alert" '
                    [.data.groups[]?.rules[]? | select(.type == "alerting") | .name]
                    | index($alert) != null
                ' <<<"$RULES_JSON" >/dev/null; then
                    MISSING_ALERTS+=("$alert")
                fi
            done

            if [ "${#MISSING_ALERTS[@]}" -eq 0 ]; then
                record_result "Prometheus alert catalogue loaded ($RULE_COUNT rules)" 1
            else
                echo "   Missing alerts: ${MISSING_ALERTS[*]}"
                record_result "Prometheus alert catalogue incomplete ($RULE_COUNT rules)" 0
            fi
        fi

        PROBES_JSON="$(curl -fsSG --max-time 5 --data-urlencode 'query=probe_success{job=~"blackbox-http|blackbox-tcp"}' 'http://localhost:9090/api/v1/query' 2>/dev/null)"
        if [ -z "$PROBES_JSON" ]; then
            record_result "Prometheus Blackbox probe query unavailable" 0
        else
            PROBE_COUNT="$(jq -r '.data.result | length' <<<"$PROBES_JSON")"
            FAILED_PROBES="$(jq -r '[.data.result[]? | select(.value[1] == "0")] | length' <<<"$PROBES_JSON")"
            if [ "$PROBE_COUNT" -gt 0 ] && [ "$FAILED_PROBES" -eq 0 ]; then
                record_result "Blackbox probe results ($PROBE_COUNT probes UP)" 1
            else
                jq -r '.data.result[]? | select(.value[1] == "0") | "   - \(.metric.service_name // .metric.instance): probe failed"' <<<"$PROBES_JSON"
                record_result "Blackbox probe results ($FAILED_PROBES/$PROBE_COUNT failed)" 0
            fi
        fi
    fi
fi

echo "----------------------------------------------------------"
echo "Result: $SUCCESS/$TOTAL services reachable."
if [ "$SUCCESS" -eq "$TOTAL" ]; then
    echo "🎉 All InfraWatch services are operational!"
    exit 0
else
    echo "⚠️  Some services are down or initializing. Inspect logs using: docker compose logs"
    exit 1
fi

