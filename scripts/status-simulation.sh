#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

MODE="${1:-}"
ACTION="status"

case "$MODE" in
    local)
        COMPOSE=(docker compose -p infrawatch-w07-local -f docker-compose.simulation.yml)
        ;;
    vm)
        COMPOSE=(sudo docker compose -p infrawatch -f docker-compose.yml -f docker-compose.simulation.yml)
        ;;
    *)
        echo "Usage: $0 {local|vm} [service...]"
        exit 1
        ;;
esac

shift

if [ "$#" -eq 0 ]; then
    set -- cloud-instance-01 cloud-instance-02 dc-node-01 dc-node-02
fi

for service in "$@"; do
    case "$service" in
        cloud-instance-01|cloud-instance-02|dc-node-01|dc-node-02)
            ;;
        *)
            echo "Invalid simulation service: $service"
            exit 1
            ;;
    esac
done

# M02: UTC operation timestamps for testing
printf '[%s] action=%s mode=%s services=%s\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$ACTION" "$MODE" "$*"

trap 'rc=$?; printf "[%s] action=%s exit=%s\n" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$ACTION" "$rc"' EXIT

case "$ACTION" in
    start)
        "${COMPOSE[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 120 "$@"
        ;;
    stop)
        "${COMPOSE[@]}" stop "$@"
        ;;
    status)
        "${COMPOSE[@]}" ps -a "$@"
        ;;
esac
