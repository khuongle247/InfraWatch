#!/usr/bin/env bash
# ==============================================================================
# Chaos Test: High CPU Stress Simulation (TC-CHAOS-01 & TC-CHAOS-04)
# Description: Generates bounded CPU load to verify Prometheus CPU alerts
#              (default 240s for Config-Aware sliding windows; pass 20s for
#              Short CPU Spike negative/boundary test).
# ==============================================================================

set -euo pipefail

DURATION=240
CORES="$(nproc 2>/dev/null || echo 4)"
LOG_FILE="/var/tmp/chaos_high_cpu.log"
CLEANED_UP=0
FAULT_STARTED=0
PIDS=()

usage() {
    cat <<'EOF'
Usage:
  ./scripts/chaos/high-cpu.sh [DURATION_SEC] [CORES]
  ./scripts/chaos/high-cpu.sh [--timeout SEC | --duration SEC] [--cores N]

Examples:
  ./scripts/chaos/high-cpu.sh             # Default: 240s on all cores ($(nproc), 4 on lab VM) (TC-CHAOS-01)
  ./scripts/chaos/high-cpu.sh 20          # Short spike: 20s on all cores (TC-CHAOS-04)
  ./scripts/chaos/high-cpu.sh --timeout 240s --cores 4
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --timeout|--duration)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho tham số $1" >&2
                exit 1
            fi
            DURATION="${2%s}"
            shift 2
            ;;
        --cores)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho tham số $1" >&2
                exit 1
            fi
            CORES="$2"
            shift 2
            ;;
        -*)
            echo "❌ Error: Tham số không hợp lệ: $1" >&2
            usage
            exit 1
            ;;
        *)
            if [[ "${POSITIONAL_IDX:-0}" -eq 0 ]]; then
                DURATION="${1%s}"
                POSITIONAL_IDX=1
            elif [[ "${POSITIONAL_IDX:-0}" -eq 1 ]]; then
                CORES="$1"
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

if ! [[ "$DURATION" =~ ^[1-9][0-9]*$ ]] || [ "$DURATION" -gt 600 ]; then
    echo "❌ Error: DURATION phải là số nguyên dương từ 1..600 giây (nhận: '$DURATION')." >&2
    exit 1
fi

if ! [[ "$CORES" =~ ^[1-9][0-9]*$ ]] || [ "$CORES" -gt 16 ]; then
    echo "❌ Error: CORES phải là số nguyên dương từ 1..16 (nhận: '$CORES')." >&2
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
    echo "🛑 Đang dọn dẹp và dừng các tiến trình gây tải CPU..."
    for pid in ${PIDS[@]+"${PIDS[@]}"}; do
        if kill -0 "$pid" 2>/dev/null; then
            pkill -P "$pid" 2>/dev/null || true
            kill -TERM "$pid" 2>/dev/null || true
            sleep 0.2
            kill -KILL "$pid" 2>/dev/null || true
        fi
    done

    if [ "$FAULT_STARTED" -eq 1 ]; then
        local t_stop
        t_stop="$(utc_now)"
        log_kpi "[KPI_TIMESTAMP] T_stop=${t_stop} script=high-cpu.sh duration=${DURATION}s cores=${CORES}"
    fi
    echo "✅ Hệ thống đã trở lại trạng thái bình thường."
}

trap cleanup EXIT INT TERM

echo "=================================================================="
echo "⚠️  CẢNH BÁO AN TOÀN (CHAOS SIMULATION: HIGH CPU LOAD)"
echo "Thời lượng : ${DURATION}s | Số luồng CPU: ${CORES}"
if [ "$DURATION" -le 30 ]; then
    echo "Chế độ     : Short CPU Spike (TC-CHAOS-04 Negative/Boundary Test)"
else
    echo "Chế độ     : Sustained High CPU (TC-CHAOS-01 Config-Aware Test)"
fi
echo "Log KPI    : ${LOG_FILE}"
echo "Bấm Ctrl+C bất cứ lúc nào để dừng ngay lập tức."
echo "=================================================================="

CONFIRM="n"
read -r -p "Xác nhận tiếp tục trên VM lab cô lập? (y/N): " CONFIRM || CONFIRM="n"
if [[ ! "$CONFIRM" =~ ^[Yy]$ ]]; then
    echo "Đã hủy kịch bản bởi người dùng."
    exit 0
fi

mkdir -p "$(dirname "$LOG_FILE")"
T0="$(utc_now)"
FAULT_STARTED=1
log_kpi "[KPI_TIMESTAMP] T0=${T0} script=high-cpu.sh duration=${DURATION}s cores=${CORES}"

if command -v stress-ng >/dev/null 2>&1; then
    echo "🚀 Kích hoạt tải CPU bằng stress-ng (${CORES} workers, ${DURATION}s)..."
    stress-ng --cpu "$CORES" --timeout "${DURATION}s" --metrics-brief &
    PIDS+=("$!")
    echo "Tiến trình chạy với PID: ${PIDS[*]}"
    wait "${PIDS[0]}" || true
else
    echo "🚀 Không tìm thấy stress-ng, kích hoạt vòng lặp tải CPU bash (${CORES} workers, ${DURATION}s)..."
    for ((i = 0; i < CORES; i++)); do
        ( while : ; do : ; done ) &
        PIDS+=("$!")
    done
    echo "Tiến trình chạy với PIDs: ${PIDS[*]}"
    echo "Đang đợi ${DURATION}s trước khi tự động giải phóng..."
    sleep "$DURATION"
fi

echo "⏳ Đã hết thời gian mô phỏng (${DURATION}s)."
