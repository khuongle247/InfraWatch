
#!/usr/bin/env bash
# ==============================================================================
# InfraWatch Restore Utility
# Restores source files to a private directory and verifies PostgreSQL
# recovery in an isolated temporary container.
# Never overwrites the running InfraWatch deployment.
# ==============================================================================

set -euo pipefail
umask 077

fail() {
    echo "[FAIL] $1" >&2
    exit 1
}

if [[ "$#" -ne 1 ]]; then
    echo "Usage: $0 <backup_directory>"
    exit 1
fi

BACKUP_DIR="$(cd "$1" && pwd -P)"
RESTORE_ROOT="${RESTORE_ROOT:-/var/backups/infrawatch-restore}"
POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:17}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"

TEST_ID=""

cleanup() {
    local rc=$?
    if [[ -n "$TEST_ID" ]]; then
        docker rm -fv "$TEST_ID" >/dev/null 2>&1 ||
            echo "[WARN] Temporary container cleanup failed" >&2
    fi
    exit "$rc"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "=========================================================="
echo " InfraWatch Safe Restore Utility"
echo " UTC: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "=========================================================="

# 1. Required tools and backup files
for tool in docker tar gzip sha256sum cmp mktemp install od tr; do
    command -v "$tool" >/dev/null 2>&1 ||
        fail "Required tool not found: $tool"
done

docker info >/dev/null 2>&1 ||
    fail "Docker unavailable or permission denied"

REQUIRED_FILES=(
    source.tar.gz
    postgres.dump
    runtime.env
    metadata.txt
    source-files.txt
    SHA256SUMS
)

for file in "${REQUIRED_FILES[@]}"; do
    [[ -f "$BACKUP_DIR/$file" && ! -L "$BACKUP_DIR/$file" ]] ||
        fail "Missing or invalid backup file: $file"
done

# 2. Verify backup integrity
(
    cd "$BACKUP_DIR"

    cmp -s SHA256SUMS <(
        sha256sum source.tar.gz postgres.dump runtime.env \
            metadata.txt source-files.txt
    ) || fail "Backup checksum mismatch"

    sha256sum -c SHA256SUMS
    gzip -t source.tar.gz
)

echo "[PASS] Backup integrity verified"

# 3. Restore files into a new private directory
mkdir -p "$RESTORE_ROOT"

RESTORE_DIR="$(mktemp -d \
    "$RESTORE_ROOT/restore_${TIMESTAMP}_XXXXXX")"

chmod 700 "$RESTORE_DIR"
mkdir -m 700 "$RESTORE_DIR/source"

tar --no-same-owner --no-same-permissions \
    -xzf "$BACKUP_DIR/source.tar.gz" \
    -C "$RESTORE_DIR/source"

install -m 600 "$BACKUP_DIR/runtime.env" \
    "$RESTORE_DIR/runtime.env"

install -m 600 "$BACKUP_DIR/postgres.dump" \
    "$RESTORE_DIR/postgres.dump"

install -m 600 "$BACKUP_DIR/metadata.txt" \
    "$RESTORE_DIR/metadata.txt"

for file in docker-compose.yml docker-compose.simulation.yml \
    datasets/cloud/cloud.csv datasets/dc/dc.csv; do
    [[ -f "$RESTORE_DIR/source/$file" ]] ||
        fail "Restored source file missing: $file"
done

echo "[PASS] Source and runtime configuration restored"
echo "Restore directory: $RESTORE_DIR"

# 4. Start an isolated PostgreSQL test container
docker image inspect "$POSTGRES_IMAGE" >/dev/null 2>&1 ||
    fail "Local PostgreSQL image not found"

TEMP_PASSWORD="$(od -An -N32 -tx1 /dev/urandom | tr -d '[:space:]')"

TEST_ID="$(
    POSTGRES_PASSWORD="$TEMP_PASSWORD" docker run -d \
        --pull never \
        --network none \
        --memory 512m \
        --cpus 0.5 \
        --label infrawatch.restore-test=true \
        -e POSTGRES_USER=restore_admin \
        -e POSTGRES_DB=infrawatch_restore \
        -e POSTGRES_PASSWORD \
        "$POSTGRES_IMAGE"
)"

unset TEMP_PASSWORD

echo "[PASS] Isolated PostgreSQL test container created"

READY=0

for attempt in {1..30}; do
    if docker exec "$TEST_ID" pg_isready \
        -h 127.0.0.1 \
        -U restore_admin \
        -d infrawatch_restore >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 2
done

[[ "$READY" -eq 1 ]] ||
    fail "Temporary PostgreSQL container not ready"

echo "[PASS] Temporary PostgreSQL is ready"

# 5. Restore database into the isolated container
docker exec -i "$TEST_ID" pg_restore \
    --exit-on-error \
    --single-transaction \
    --no-owner \
    --no-privileges \
    -U restore_admin \
    -d infrawatch_restore \
    < "$RESTORE_DIR/postgres.dump"

echo "[PASS] PostgreSQL data restored successfully"

# 6. Verify restored database
docker exec "$TEST_ID" psql \
    -X \
    -U restore_admin \
    -d infrawatch_restore \
    -v ON_ERROR_STOP=1 \
    -c "SELECT count(*) AS public_tables FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';" \
    -c "SELECT count(*) AS environments FROM environments;" \
    -c "SELECT count(*) AS nodes FROM nodes;" \
    -c "SELECT version_num FROM alembic_version;"

echo "[PASS] Restored database queries successful"

# 7. Remove only the temporary test container and its anonymous volume
docker rm -fv "$TEST_ID" >/dev/null
TEST_ID=""

echo "[PASS] Temporary PostgreSQL container removed"

echo "=========================================================="
echo "[PASS] RESTORE VALIDATION COMPLETED"
echo "Restore directory: $RESTORE_DIR"
echo "Running InfraWatch deployment was not replaced."
echo "=========================================================="