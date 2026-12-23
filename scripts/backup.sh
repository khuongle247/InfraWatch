
#!/usr/bin/env bash
# ==============================================================================
# InfraWatch Backup Utility
# Backup committed source, runtime configuration and PostgreSQL data.
# Does not copy live Docker volumes or stop running services.
# ==============================================================================

set -euo pipefail
umask 077

DEFAULT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ROOT="$(cd "${1:-$DEFAULT_ROOT}" && pwd -P)"
PROJECT="${COMPOSE_PROJECT_NAME:-infrawatch}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/infrawatch}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"

fail() {
    echo "[FAIL] $1" >&2
    exit 1
}

echo "=========================================================="
echo " InfraWatch Backup Utility"
echo " UTC: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo " Project: $PROJECT"
echo "=========================================================="

# 1. Required tools
for tool in docker git tar gzip sha256sum mktemp install; do
    command -v "$tool" >/dev/null 2>&1 ||
        fail "Required tool not found: $tool"
done

docker info >/dev/null 2>&1 ||
    fail "Docker unavailable or permission denied"

GIT=(git -c "safe.directory=$ROOT" -C "$ROOT")

"${GIT[@]}" rev-parse --is-inside-work-tree >/dev/null ||
    fail "Project is not a Git repository"

[[ -f "$ROOT/.env" ]] ||
    fail "Runtime .env file not found"

# Back up the committed deployment, not an unfinished source tree.
CHANGES="$("${GIT[@]}" status --porcelain --untracked-files=no)"

[[ -z "$CHANGES" ]] ||
    fail "Tracked files have uncommitted changes"

COMMIT="$("${GIT[@]}" rev-parse HEAD)"

# 2. Identify the running PostgreSQL container
PG_CONTAINER="$(docker ps \
    --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=postgres" \
    --format '{{.ID}}')"

[[ -n "$PG_CONTAINER" && "$PG_CONTAINER" != *$'\n'* ]] ||
    fail "Expected exactly one running PostgreSQL container"

PG_HEALTH="$(docker inspect --format \
    '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
    "$PG_CONTAINER")"

[[ "$PG_HEALTH" == "healthy" ]] ||
    fail "PostgreSQL is not healthy"

# 3. Prepare a private backup directory
mkdir -p "$BACKUP_ROOT"

STAGING="$(mktemp -d \
    "$BACKUP_ROOT/.incomplete_${TIMESTAMP}_XXXXXX")"

trap 'rc=$?; if [[ "$rc" -ne 0 ]]; then echo "[FAIL] Incomplete backup: $STAGING" >&2; fi' EXIT

echo "Backup directory: $STAGING"

# 4. Archive committed project files
"${GIT[@]}" archive \
    --format=tar.gz \
    --output="$STAGING/source.tar.gz" \
    "$COMMIT"

gzip -t "$STAGING/source.tar.gz"

tar -tzf "$STAGING/source.tar.gz" \
    > "$STAGING/source-files.txt"

REQUIRED_FILES=(
    docker-compose.yml
    docker-compose.simulation.yml
    .env.example
    datasets/cloud/cloud.csv
    datasets/dc/dc.csv
    frontend/package.json
    backend/Dockerfile
    scripts/health-check.sh
)

for file in "${REQUIRED_FILES[@]}"; do
    grep -Fxq "$file" "$STAGING/source-files.txt" ||
        fail "Required source file missing: $file"
done

echo "[PASS] Source archive created and checked"

# 5. Back up runtime configuration separately
install -m 600 "$ROOT/.env" "$STAGING/runtime.env"

echo "[PASS] Runtime configuration backed up"

# 6. PostgreSQL logical backup
docker exec "$PG_CONTAINER" sh -ec \
    'export PGPASSWORD="$POSTGRES_PASSWORD";
     exec pg_dump -h 127.0.0.1 \
         -U "$POSTGRES_USER" \
         -d "$POSTGRES_DB" \
         -Fc' \
    > "$STAGING/postgres.dump"

[[ -s "$STAGING/postgres.dump" ]] ||
    fail "PostgreSQL dump is empty"

docker exec -i "$PG_CONTAINER" pg_restore --list \
    < "$STAGING/postgres.dump" > /dev/null

echo "[PASS] PostgreSQL dump created and catalog checked"

# 7. Record deployment metadata
{
    echo "backup_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "project=$PROJECT"
    echo "git_commit=$COMMIT"
    echo "postgres_container=$PG_CONTAINER"
    echo "backup_scope=committed_source,runtime_env,postgresql_logical"
    echo "docker_volumes_included=no"
    echo "docker_images_included=no"
} > "$STAGING/metadata.txt"

# 8. Generate and verify checksums
(
    cd "$STAGING"
    sha256sum source.tar.gz postgres.dump runtime.env \
        metadata.txt source-files.txt > SHA256SUMS

    sha256sum -c SHA256SUMS
)

# 9. Publish the completed backup
chmod 700 "$STAGING"
chmod 600 "$STAGING"/*

FINAL="$BACKUP_ROOT/infrawatch_${STAGING##*/.incomplete_}"
mv -T -- "$STAGING" "$FINAL"

echo "=========================================================="
echo "[PASS] BACKUP VALIDATION COMPLETED"
echo "Backup directory: $FINAL"
du -sh "$FINAL"
echo "=========================================================="
