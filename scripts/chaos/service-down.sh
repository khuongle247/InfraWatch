#!/usr/bin/env bash
# ==============================================================================
# Chaos Test: Container Service Outage Simulation (TC-CHAOS-03 & TC-CHAOS-05)
# Description: Stops a whitelisted Docker container for bounded downtime
#              (default 75s) to evaluate ContainerDown / ServiceEndpointDown
#              alerts and automatic recovery (RESOLVED).
# ==============================================================================

set -euo pipefail

CONTAINER_NAME="infrawatch-backend"
DOWNTIME=75
LOG_FILE="/var/tmp/chaos_service_down.log"
CLEANED_UP=0
FAULT_STARTED=0

ALLOWED_CONTAINERS=(
    "infrawatch-backend"
    "infrawatch-grafana"
    "infrawatch-node-exporter"
    "infrawatch-cloud-instance-01"
    "infrawatch-cloud-instance-02"
    "infrawatch-dc-node-01"
    "infrawatch-dc-node-02"
)

usage() {
    cat <<'EOF'
Usage:
  ./scripts/chaos/service-down.sh [CONTAINER_NAME] [DOWNTIME_SEC]
  ./scripts/chaos/service-down.sh [--container NAME] [--timeout SEC]

Whitelisted containers only:
  - infrawatch-backend
  - infrawatch-grafana
  - infrawatch-node-exporter
  - infrawatch-cloud-instance-01
  - infrawatch-cloud-instance-02
  - infrawatch-dc-node-01
  - infrawatch-dc-node-02
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --container)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho $1" >&2
                exit 1
            fi
            CONTAINER_NAME="$2"
            shift 2
            ;;
        --timeout|--downtime)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho $1" >&2
                exit 1
            fi
            DOWNTIME="${2%s}"
            shift 2
            ;;
        -*)
            echo "❌ Error: Tham số không hợp lệ: $1" >&2
            usage
            exit 1
            ;;
        *)
            if [[ "${POSITIONAL_IDX:-0}" -eq 0 ]]; then
                CONTAINER_NAME="$1"
                POSITIONAL_IDX=1
            elif [[ "${POSITIONAL_IDX:-0}" -eq 1 ]]; then
                DOWNTIME="${1%s}"
                POSITIONAL_IDX=2
            else
                echo "❌ Error: Dư tham số vị trí: $1" >&2
                usage
                exit 1
            fi
            shift
            ;;
    esac
done

IS_ALLOWED=0
for allowed in "${ALLOWED_CONTAINERS[@]}"; do
    if [ "$CONTAINER_NAME" = "$allowed" ]; then
        IS_ALLOWED=1
        break
    fi
done

if [ "$IS_ALLOWED" -ne 1 ]; then
    echo "❌ Error: Container '$CONTAINER_NAME' không nằm trong whitelist cho phép dừng!" >&2
    echo "   Chỉ cho phép: ${ALLOWED_CONTAINERS[*]}" >&2
    exit 1
fi

if ! [[ "$DOWNTIME" =~ ^[1-9][0-9]*$ ]] || [ "$DOWNTIME" -gt 300 ]; then
    echo "❌ Error: DOWNTIME phải là số nguyên dương từ 1..300 giây (nhận: '$DOWNTIME')." >&2
    exit 1
fi

if ! docker ps --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
    echo "❌ Error: Container '$CONTAINER_NAME' không tồn tại hoặc hiện không ở trạng thái running." >&2
    exit 1
fi

utc_now() {
    date -u +"%Y-%m-%dT%H:%M:%SZ"
}

log_kpi() {
    local msg="$1"
    echo "$msg" | tee -a "$LOG_FILE"
}

cleanup() {
    if [ "$CLEANED_UP" -eq 1 ]; then
        return 0
    fi
    CLEANED_UP=1

    echo ""
    if [ "$FAULT_STARTED" -eq 1 ]; then
        echo "🔄 Đang khởi động lại container [$CONTAINER_NAME]..."
        docker start "$CONTAINER_NAME" >/dev/null || true
        local t_stop
        t_stop="$(utc_now)"
        log_kpi "[KPI_TIMESTAMP] T_stop=${t_stop} script=service-down.sh container=${CONTAINER_NAME} downtime=${DOWNTIME}s"
        echo "✅ Container [$CONTAINER_NAME] đã được kích hoạt khởi động lại."
    fi
}

trap cleanup EXIT INT TERM

echo "=================================================================="
echo "⚠️  CẢNH BÁO AN TOÀN (CHAOS SIMULATION: SERVICE OUTAGE)"
echo "Container mục tiêu : [${CONTAINER_NAME}] (đã qua kiểm tra whitelist)"
echo "Thời gian dừng     : ${DOWNTIME}s | Log KPI: ${LOG_FILE}"
echo "Mục đích           : Kiểm chứng ContainerDown / ServiceEndpointDown / NodeDown."
echo "Container sẽ tự động được khởi động lại khi hết giờ hoặc bấm Ctrl+C."
echo "=================================================================="

CONFIRM="n"
read -r -p "Xác nhận dừng container trên VM lab cô lập? (y/N): " CONFIRM || CONFIRM="n"
if [[ ! "$CONFIRM" =~ ^[Yy]$ ]]; then
    echo "Đã hủy kịch bản bởi người dùng."
    exit 0
fi

mkdir -p "$(dirname "$LOG_FILE")"
echo "🛑 Đang dừng container [${CONTAINER_NAME}]..."
docker stop "$CONTAINER_NAME" >/dev/null

T0="$(utc_now)"
FAULT_STARTED=1
log_kpi "[KPI_TIMESTAMP] T0=${T0} script=service-down.sh container=${CONTAINER_NAME} downtime=${DOWNTIME}s"

echo "⏳ Container đang dừng. Đợi ${DOWNTIME}s (theo dõi Prometheus/Alertmanager/Telegram)..."
sleep "$DOWNTIME"

echo "Hết thời gian thử nghiệm (${DOWNTIME}s), chuẩn bị khôi phục dịch vụ..."
