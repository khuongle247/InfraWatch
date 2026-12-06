#!/usr/bin/env bash
# ==============================================================================
# Chaos Test: Disk Space Pressure Simulation (TC-CHAOS-02)
# Description: Creates a temporary file in /var/tmp (root '/' partition, NOT
#              /tmp tmpfs) calculated from (Used + Avail) of `df -BM /var/tmp`
#              while always reserving at least 1500 MB free space.
# ==============================================================================

set -euo pipefail

SIZE_MB=${1:-1024} # Dung lượng file mẫu mặc định: 1024 MB (1GB)
TEMP_FILE="/var/tmp/infrawatch_chaos_disk_fill.tmp"
TEMP_FILE="/var/tmp/infrawatch_chaos_disk_fill.tmp"
LOG_FILE="/var/tmp/chaos_disk_usage.log"
MIN_FREE_MB=1500
DEFAULT_TARGET_PCT=87
HOLD_SECONDS=120
SIZE_ARG="auto"
CLEANED_UP=0
FAULT_STARTED=0

usage() {
    cat <<'EOF'
Usage:
  ./scripts/chaos/disk-usage.sh [SIZE_MB | auto] [HOLD_SECONDS]
  ./scripts/chaos/disk-usage.sh [--size-mb MB] [--timeout SEC] [--target-pct PCT]

Notes:
  - Always writes to /var/tmp/infrawatch_chaos_disk_fill.tmp (never /tmp tmpfs).
  - Always calculates capacity from (Used + Avail) of `df -BM /var/tmp`.
  - Always preserves at least 1500 MB free space on the partition.
EOF
}

TARGET_PCT="$DEFAULT_TARGET_PCT"

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --size-mb)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho $1" >&2
                exit 1
            fi
            SIZE_ARG="$2"
            shift 2
            ;;
        --timeout|--hold)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho $1" >&2
                exit 1
            fi
            HOLD_SECONDS="${2%s}"
            shift 2
            ;;
        --target-pct)
            if [[ $# -lt 2 ]]; then
                echo "❌ Error: Thiếu giá trị cho $1" >&2
                exit 1
            fi
            TARGET_PCT="$2"
            shift 2
            ;;
        -*)
            echo "❌ Error: Tham số không hợp lệ: $1" >&2
            usage
            exit 1
            ;;
        *)
            if [[ "${POSITIONAL_IDX:-0}" -eq 0 ]]; then
                SIZE_ARG="$1"
                POSITIONAL_IDX=1
            elif [[ "${POSITIONAL_IDX:-0}" -eq 1 ]]; then
                HOLD_SECONDS="${1%s}"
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

if ! [[ "$HOLD_SECONDS" =~ ^[1-9][0-9]*$ ]] || [ "$HOLD_SECONDS" -gt 600 ]; then
    echo "❌ Error: HOLD_SECONDS phải là số nguyên dương từ 1..600 giây (nhận: '$HOLD_SECONDS')." >&2
    exit 1
fi

if ! [[ "$TARGET_PCT" =~ ^[1-9][0-9]*$ ]] || [ "$TARGET_PCT" -lt 50 ] || [ "$TARGET_PCT" -gt 95 ]; then
    echo "❌ Error: TARGET_PCT phải trong khoảng 50..95 (nhận: '$TARGET_PCT')." >&2
    exit 1
fi

if [ -e "$TEMP_FILE" ]; then
    echo "❌ Error: Tệp tạm '$TEMP_FILE' đã tồn tại. Vui lòng kiểm tra và dọn dẹp trước khi chạy lại." >&2
    exit 1
fi

DF_RAW=$(df -BM -P /var/tmp | awk 'NR==2 {print $3, $4}')
RAW_USED=${DF_RAW%% *}
RAW_AVAIL=${DF_RAW##* }
USED_MB="${RAW_USED%M}"
AVAIL_MB="${RAW_AVAIL%M}"

if ! [[ "$USED_MB" =~ ^[0-9]+$ ]] || ! [[ "$AVAIL_MB" =~ ^[0-9]+$ ]]; then
    echo "❌ Error: Không đọc được thông số df -BM /var/tmp ('$DF_RAW')." >&2
    exit 1
fi

TOTAL_MB=$((USED_MB + AVAIL_MB))
if [ "$TOTAL_MB" -le 0 ]; then
    echo "❌ Error: Tổng dung lượng tính từ Used + Avail không hợp lệ ($TOTAL_MB MB)." >&2
    exit 1
fi

if [ "$AVAIL_MB" -le "$MIN_FREE_MB" ]; then
    echo "❌ Error: Dung lượng trống /var/tmp (${AVAIL_MB} MB) <= ngưỡng an toàn tối thiểu (${MIN_FREE_MB} MB). Hủy thao tác!" >&2
    exit 1
fi

MAX_SAFE_MB=$((AVAIL_MB - MIN_FREE_MB))

if [ "$SIZE_ARG" = "auto" ]; then
    TARGET_USED_MB=$(( (TOTAL_MB * TARGET_PCT + 99) / 100 ))
    SIZE_MB=$((TARGET_USED_MB - USED_MB))
    if [ "$SIZE_MB" -le 0 ]; then
        echo "ℹ️  Mức sử dụng hiện tại đã đạt >= ${TARGET_PCT}% (${USED_MB}/${TOTAL_MB} MB). Không cần tạo thêm file."
        exit 0
    fi
    if [ "$SIZE_MB" -gt "$MAX_SAFE_MB" ]; then
        echo "⚠️  Dung lượng tính toán (${SIZE_MB} MB) vượt trần an toàn (${MAX_SAFE_MB} MB). Giới hạn về ${MAX_SAFE_MB} MB để chừa >= ${MIN_FREE_MB} MB trống."
        SIZE_MB="$MAX_SAFE_MB"
    fi
else
    if ! [[ "$SIZE_ARG" =~ ^[1-9][0-9]*$ ]]; then
        echo "❌ Error: SIZE_MB phải là số nguyên dương hoặc 'auto' (nhận: '$SIZE_ARG')." >&2
        exit 1
    fi
    SIZE_MB="$SIZE_ARG"
    if [ "$SIZE_MB" -gt "$MAX_SAFE_MB" ]; then
        echo "❌ Error: Yêu cầu ${SIZE_MB} MB sẽ làm trống ít hơn ${MIN_FREE_MB} MB (Avail=${AVAIL_MB} MB, Max an toàn=${MAX_SAFE_MB} MB)." >&2
        exit 1
    fi
fi

PROJECTED_FREE_MB=$((AVAIL_MB - SIZE_MB))
PROJECTED_PCT=$(( ((USED_MB + SIZE_MB) * 100) / TOTAL_MB ))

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
    echo "🛑 Đang dọn dẹp file tạm $TEMP_FILE..."
    if [ -f "$TEMP_FILE" ]; then
        rm -f "$TEMP_FILE"
    fi

    if [ "$FAULT_STARTED" -eq 1 ]; then
        local t_stop
        t_stop="$(utc_now)"
        log_kpi "[KPI_TIMESTAMP] T_stop=${t_stop} script=disk-usage.sh size_mb=${SIZE_MB} hold=${HOLD_SECONDS}s"
    fi
    echo "✅ Dung lượng ổ cứng tại /var/tmp đã được giải phóng."
}

trap cleanup EXIT INT TERM

echo "=================================================================="
echo "⚠️  CẢNH BÁO AN TOÀN (CHAOS SIMULATION: DISK PRESSURE)"
echo "Phân vùng /var/tmp : Used=${USED_MB} MB | Avail=${AVAIL_MB} MB | Total(Used+Avail)=${TOTAL_MB} MB"
echo "Tệp tạm đích       : ${TEMP_FILE}"
echo "Dung lượng tạo     : ${SIZE_MB} MB (dự kiến dùng ~${PROJECTED_PCT}%, còn trống ${PROJECTED_FREE_MB} MB >= ${MIN_FREE_MB} MB)"
echo "Thời gian giữ      : ${HOLD_SECONDS}s | Log KPI: ${LOG_FILE}"
echo "Tệp sẽ tự động được xóa khi kết thúc hoặc khi bấm Ctrl+C."
echo "=================================================================="

CONFIRM="n"
read -r -p "Xác nhận tiếp tục trên VM lab cô lập? (y/N): " CONFIRM || CONFIRM="n"
if [[ ! "$CONFIRM" =~ ^[Yy]$ ]]; then
    echo "Đã hủy kịch bản bởi người dùng."
    exit 0
fi

mkdir -p "$(dirname "$LOG_FILE")"
FAULT_STARTED=1

echo "🚀 Đang tạo tệp ${SIZE_MB} MB tại ${TEMP_FILE}..."
if command -v fallocate >/dev/null 2>&1; then
    fallocate -l "${SIZE_MB}M" "$TEMP_FILE"
else
    dd if=/dev/zero of="$TEMP_FILE" bs=1M count="$SIZE_MB" status=progress
fi

echo "✅ Tệp đã tạo thành công. Kiểm tra dung lượng hiện tại:"
df -h /
T0="$(utc_now)"
log_kpi "[KPI_TIMESTAMP] T0=${T0} script=disk-usage.sh size_mb=${SIZE_MB} projected_pct=${PROJECTED_PCT}% free_mb=${PROJECTED_FREE_MB}"

echo "✅ Tệp đã tạo thành công. Kiểm tra dung lượng hiện tại:"
df -h /var/tmp

echo "Giữ trạng thái áp lực đĩa trong ${HOLD_SECONDS}s để Prometheus đánh giá cảnh báo..."
sleep "$HOLD_SECONDS"

echo "⏳ Đã hết thời gian mô phỏng (${HOLD_SECONDS}s)."
