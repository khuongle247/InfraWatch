
#!/usr/bin/env bash
# ==============================================================================
# InfraWatch Health Check Utility
# Checks the full W08 deployment, including Cloud/DC Simulation.
# ==============================================================================

set -uo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-infrawatch}"
PROM_URL="http://127.0.0.1:${PROMETHEUS_PORT:-9090}"
FRONTEND_URL="http://127.0.0.1:${FRONTEND_PORT:-3000}"
BACKEND_URL="http://127.0.0.1:${BACKEND_PORT:-8000}"

TOTAL=0
SUCCESS=0

record_result() {
    TOTAL=$((TOTAL + 1))
    if [[ "$2" == "1" ]]; then
        echo "[PASS] $1"
        SUCCESS=$((SUCCESS + 1))
    else
        echo "[FAIL] $1"
    fi
}

check_http() {
    local code
    if code=$(curl -sS --max-time 5 -o /dev/null \
        -w '%{http_code}' "$2") && [[ "$code" =~ ^2[0-9]{2}$ ]]; then
        record_result "$1 (HTTP $code)" 1
    else
        record_result "$1 (HTTP ${code:-unreachable})" 0
    fi
}

echo "=========================================================="
echo " InfraWatch Full Deployment Health Check"
echo " UTC: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo " Project: $PROJECT"
echo "=========================================================="

# 1. Required tools
for tool in docker curl jq; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "[FAIL] Required tool not found: $tool"
        exit 1
    fi
done

if ! docker info >/dev/null 2>&1; then
    echo "[FAIL] Docker Engine unavailable or permission denied"
    exit 1
fi

# 2. Container status and healthchecks
echo "--- Docker Containers ---"

CONTAINERS=(
    infrawatch-frontend
    infrawatch-backend
    infrawatch-postgres-1
    infrawatch-prometheus
    infrawatch-alertmanager
    infrawatch-grafana
    infrawatch-node-exporter
    infrawatch-blackbox-exporter
    infrawatch-cadvisor
    infrawatch-cloud-instance-01
    infrawatch-cloud-instance-02
    infrawatch-dc-node-01
    infrawatch-dc-node-02
)

for container in "${CONTAINERS[@]}"; do
    if ! info=$(docker inspect --type container --format \
        '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}|{{index .Config.Labels "com.docker.compose.project"}}' \
        "$container" 2>/dev/null); then
        record_result "$container (not found)" 0
        continue
    fi

    IFS='|' read -r state health project <<< "$info"

    required_health=0
    case "$container" in
        infrawatch-backend|infrawatch-postgres-1|infrawatch-cadvisor|infrawatch-cloud-instance-*|infrawatch-dc-node-*)
            required_health=1
            ;;
    esac

    if [[ "$state" == "running" && "$project" == "$PROJECT" ]] &&
       { [[ "$health" == "healthy" ]] ||
         [[ "$health" == "none" && "$required_health" == "0" ]]; }; then
        record_result "$container ($state, health=$health)" 1
    else
        record_result "$container ($state, health=$health, project=$project)" 0
    fi
done

# 3. HTTP endpoints
echo "--- HTTP Endpoints ---"

check_http "Prometheus" "$PROM_URL/-/ready"
check_http "Alertmanager" "http://127.0.0.1:${ALERTMANAGER_PORT:-9093}/-/ready"
check_http "Node Exporter" "http://127.0.0.1:${NODE_EXPORTER_PORT:-9100}/"
check_http "cAdvisor" "http://127.0.0.1:${CADVISOR_PORT:-8080}/healthz"
check_http "Grafana" "http://127.0.0.1:${GRAFANA_PORT:-3001}/api/health"
check_http "Backend API" "$BACKEND_URL/health"
check_http "Frontend Web" "$FRONTEND_URL/"
check_http "Blackbox Exporter" "http://127.0.0.1:${BLACKBOX_PORT:-9115}/"

# 4. PostgreSQL read-only connectivity check
echo "--- PostgreSQL ---"

if docker exec infrawatch-postgres-1 sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -Atqc "SELECT 1"' \
    2>/dev/null | grep -qx '1'; then
    record_result "PostgreSQL SELECT 1" 1
else
    record_result "PostgreSQL connectivity" 0
fi

# 5. Frontend reverse proxy
echo "--- Reverse Proxy ---"

if curl -fsS --max-time 5 "$FRONTEND_URL/api/v1/status" |
    jq -e '.status == "operational" and .version == "v1"' >/dev/null; then
    record_result "Frontend proxy API status" 1
else
    record_result "Frontend proxy API status" 0
fi

if curl -fsS --max-time 5 "$FRONTEND_URL/api/v1/environments" |
    jq -e 'type == "object" and has("data")' >/dev/null; then
    record_result "Frontend proxy Environments API" 1
else
    record_result "Frontend proxy Environments API" 0
fi

# 6. Prometheus scrape targets
echo "--- Prometheus Targets ---"

REQUIRED_JOBS=(
    prometheus:1
    node-exporter-local:1
    cadvisor:1
    alertmanager:1
    blackbox-exporter:1
    blackbox-http:8
    blackbox-tcp:4
    simulation-exporter:4
)

if TARGETS_JSON=$(curl -fsS --max-time 5 "$PROM_URL/api/v1/targets") &&
    jq -e '.status == "success" and (.data.activeTargets | type == "array")' \
        <<< "$TARGETS_JSON" >/dev/null; then

    for item in "${REQUIRED_JOBS[@]}"; do
        job="${item%%:*}"
        expected="${item#*:}"

        count=$(jq -r --arg job "$job" \
            '[.data.activeTargets[] | select(.labels.job == $job)] | length' \
            <<< "$TARGETS_JSON")

        up=$(jq -r --arg job "$job" \
            '[.data.activeTargets[] | select(.labels.job == $job and .health == "up")] | length' \
            <<< "$TARGETS_JSON")

        if [[ "$count" -ge "$expected" && "$count" -eq "$up" ]]; then
            record_result "$job ($up/$count UP)" 1
        else
            record_result "$job ($up/$count UP; expected at least $expected)" 0
        fi
    done

    for node in cloud-instance-01 cloud-instance-02 dc-node-01 dc-node-02; do
        if jq -e --arg instance "$node:8001" \
            'any(.data.activeTargets[]; .labels.job == "simulation-exporter" and .labels.instance == $instance and .health == "up")' \
            <<< "$TARGETS_JSON" >/dev/null; then
            record_result "Simulation target $node" 1
        else
            record_result "Simulation target $node" 0
        fi
    done
else
    record_result "Prometheus targets API" 0
fi

# 7. Alert rules
echo "--- Alert Rules ---"

if RULES_JSON=$(curl -fsS --max-time 5 "$PROM_URL/api/v1/rules?type=alert") &&
    jq -e '.status == "success"' <<< "$RULES_JSON" >/dev/null; then

    count=$(jq -r '[.data.groups[]?.rules[]? | select(.type == "alerting")] | length' \
        <<< "$RULES_JSON")

    if [[ "$count" -ge 36 ]] &&
        jq -e 'all(.data.groups[]?.rules[]?; .health == "ok")' \
            <<< "$RULES_JSON" >/dev/null; then
        record_result "Alert rules loaded and healthy ($count)" 1
    else
        record_result "Alert rules loaded or evaluation health ($count)" 0
    fi
else
    record_result "Prometheus rules API" 0
fi

# 8. Blackbox probe results
echo "--- Blackbox Probes ---"

if PROBES_JSON=$(curl -fsSG --max-time 5 \
    --data-urlencode 'query=probe_success{job=~"blackbox-http|blackbox-tcp"}' \
    "$PROM_URL/api/v1/query") &&
    jq -e '.status == "success"' <<< "$PROBES_JSON" >/dev/null; then

    count=$(jq -r '.data.result | length' <<< "$PROBES_JSON")

    if jq -e '
        ([.data.result[] | select(.metric.job == "blackbox-http")] | length) >= 8
        and
        ([.data.result[] | select(.metric.job == "blackbox-tcp")] | length) >= 4
        and
        all(.data.result[]; .value[1] == "1")
    ' <<< "$PROBES_JSON" >/dev/null; then
        record_result "Blackbox probes ($count successful)" 1
    else
        record_result "Blackbox probes (missing or failed probes)" 0
    fi
else
    record_result "Prometheus probe query" 0
fi

# 9. Final result
echo "=========================================================="
echo "Result: $SUCCESS/$TOTAL checks passed."

if [[ "$SUCCESS" -eq "$TOTAL" ]]; then
    echo "[PASS] InfraWatch is operational."
    exit 0
else
    echo "[FAIL] Inspect failed checks before deployment."
    exit 1
fi