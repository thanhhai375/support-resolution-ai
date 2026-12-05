#!/usr/bin/env bash
# ==============================================================
# scripts/backup_db.sh — SongNhat Copilot Database Backup
# CRM-63 / CRM-80 / OPS-04: RPO < 24h (run daily via cron)
#
# Usage:
#   ./scripts/backup_db.sh
#
# Environment variables (with defaults):
#   POSTGRES_CONTAINER=songnhat-db
#   POSTGRES_USER=songnhat
#   POSTGRES_DB=songnhat_copilot
#   BACKUP_DIR=./backups
#   RETENTION_DAYS=7
#   EXPORT_LEDGER_SNAPSHOT=true
#   DATABASE_URL=""    (set to use direct pg_dump instead of docker exec)
# ==============================================================
set -euo pipefail

# --------------- Configuration ---------------
POSTGRES_CONTAINER_EXPLICIT="${POSTGRES_CONTAINER:-}"
POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-songnhat-db}"
POSTGRES_USER="${POSTGRES_USER:-songnhat}"
POSTGRES_DB="${POSTGRES_DB:-songnhat_copilot}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
EXPORT_LEDGER_SNAPSHOT="${EXPORT_LEDGER_SNAPSHOT:-true}"

TIMESTAMP="$(date -u '+%Y%m%d_%H%M%S')"
BACKUP_FILE="${BACKUP_DIR}/songnhat_copilot_${TIMESTAMP}.dump"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
LEDGER_SNAPSHOT_FILE="${BACKUP_DIR}/songnhat_copilot_${TIMESTAMP}.ledger.csv"

# --------------- Helpers ---------------
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }

die() { log "ERROR: $*" >&2; exit 1; }

container_is_running() {
    local name="$1"
    docker ps --filter "name=${name}" --filter "status=running" --format '{{.Names}}' 2>/dev/null \
        | grep -qx "${name}"
}

resolve_docker_container() {
    if container_is_running "${POSTGRES_CONTAINER}"; then
        return 0
    fi
    if [ -z "${POSTGRES_CONTAINER_EXPLICIT}" ]; then
        local fallback=""
        if container_is_running "songnhat-copilot-production-db-1"; then
            fallback="songnhat-copilot-production-db-1"
        else
            fallback="$(docker ps --filter "label=com.docker.compose.service=db" --filter "name=songnhat" --filter "status=running" --format '{{.Names}}' 2>/dev/null | head -1 || true)"
        fi
        if [ -n "${fallback}" ]; then
            POSTGRES_CONTAINER="${fallback}"
            return 0
        fi
    fi
    return 1
}

compute_sha256_file() {
    local target_file="$1"
    local out_file="$2"
    local dir_name
    local base_name
    dir_name="$(dirname "${target_file}")"
    base_name="$(basename "${target_file}")"

    if command -v sha256sum >/dev/null 2>&1; then
        (cd "${dir_name}" && sha256sum "${base_name}") > "${out_file}"
    elif command -v shasum >/dev/null 2>&1; then
        (cd "${dir_name}" && shasum -a 256 "${base_name}") > "${out_file}"
    elif command -v openssl >/dev/null 2>&1; then
        local digest
        digest="$(openssl dgst -sha256 -r "${target_file}" | awk '{print tolower($1)}')"
        printf '%s  %s\n' "${digest}" "${base_name}" > "${out_file}"
    else
        die "Không tìm thấy công cụ tính SHA256 (sha256sum/shasum/openssl)."
    fi
}

# --------------- Detect connection mode & ensure backup directory ---------------
START_TS="$(date +%s)"
MODE=""

if resolve_docker_container; then
    MODE="docker"
elif [ -n "${DATABASE_URL:-}" ] || [ -n "${PGHOST:-}" ]; then
    MODE="direct"
else
    die "Không tìm thấy container '${POSTGRES_CONTAINER}' và chưa cấu hình DATABASE_URL/PGHOST."
fi

mkdir -p "${BACKUP_DIR}"

log "=============================================="
log "SongNhat Copilot — PostgreSQL Backup"
log "DB: ${POSTGRES_DB} | Target: ${BACKUP_FILE}"
log "=============================================="

# --------------- Run pg_dump ---------------
if [ "${MODE}" = "docker" ]; then
    # --- Docker mode (không dùng -t để tránh TTY làm hỏng dữ liệu binary .dump) ---
    log "Chế độ: docker exec → container '${POSTGRES_CONTAINER}'"
    MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" \
        pg_dump \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --format=custom \
            --compress=9 \
            --no-password \
        > "${BACKUP_FILE}"
else
    # --- Direct pg_dump mode ---
    log "Chế độ: pg_dump trực tiếp (PGHOST/DATABASE_URL)"
    if [ -n "${DATABASE_URL:-}" ]; then
        pg_dump --format=custom --compress=9 "${DATABASE_URL}" > "${BACKUP_FILE}"
    else
        pg_dump \
            --host="${PGHOST:-localhost}" \
            --port="${PGPORT:-5432}" \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --format=custom \
            --compress=9 \
            > "${BACKUP_FILE}"
    fi
fi

# --------------- Verify backup file ---------------
if [ ! -f "${BACKUP_FILE}" ]; then
    die "File backup không tồn tại: ${BACKUP_FILE}"
fi

BACKUP_SIZE="$(stat -c%s "${BACKUP_FILE}" 2>/dev/null || stat -f%z "${BACKUP_FILE}")"
if [ "${BACKUP_SIZE}" -eq 0 ]; then
    die "File backup rỗng (0 bytes): ${BACKUP_FILE}"
fi

# Kiểm tra tính toàn vẹn của file .dump (nếu có container hoặc pg_restore)
if [ "${MODE}" = "docker" ]; then
    MSYS_NO_PATHCONV=1 docker exec -i "${POSTGRES_CONTAINER}" pg_restore --list < "${BACKUP_FILE}" > /dev/null \
        || die "File backup bị hỏng — pg_restore --list thất bại!"
elif command -v pg_restore >/dev/null 2>&1; then
    pg_restore --list "${BACKUP_FILE}" > /dev/null \
        || die "File backup bị hỏng — pg_restore --list thất bại!"
fi

# --------------- Generate checksum ---------------
compute_sha256_file "${BACKUP_FILE}" "${CHECKSUM_FILE}"

# --------------- Export deletion_ledgers snapshot (optional) ---------------
LEDGER_SNAPSHOT_STATUS="SKIPPED"
if [ "${EXPORT_LEDGER_SNAPSHOT}" = "true" ]; then
    HAS_LEDGER_SQL="SELECT CASE WHEN to_regclass('public.deletion_ledgers') IS NOT NULL THEN 1 ELSE 0 END;"
    EXPORT_LEDGER_CMD="\\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO STDOUT WITH (FORMAT csv, HEADER true)"
    HAS_LEDGER="0"

    if [ "${MODE}" = "docker" ]; then
        HAS_LEDGER="$(MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --no-psqlrc --tuples-only --no-align \
            --command="${HAS_LEDGER_SQL}" 2>/dev/null || echo "0")"
        if [ "${HAS_LEDGER}" = "1" ]; then
            MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
                --username="${POSTGRES_USER}" \
                --dbname="${POSTGRES_DB}" \
                --no-psqlrc \
                --command="${EXPORT_LEDGER_CMD}" > "${LEDGER_SNAPSHOT_FILE}"
        fi
    elif [ -n "${DATABASE_URL:-}" ]; then
        HAS_LEDGER="$(psql "${DATABASE_URL}" --no-psqlrc --tuples-only --no-align --command="${HAS_LEDGER_SQL}" 2>/dev/null || echo "0")"
        if [ "${HAS_LEDGER}" = "1" ]; then
            psql "${DATABASE_URL}" --no-psqlrc --command="${EXPORT_LEDGER_CMD}" > "${LEDGER_SNAPSHOT_FILE}"
        fi
    elif [ -n "${PGHOST:-}" ]; then
        HAS_LEDGER="$(psql --host="${PGHOST:-localhost}" --port="${PGPORT:-5432}" --username="${POSTGRES_USER}" --dbname="${POSTGRES_DB}" --no-psqlrc --tuples-only --no-align --command="${HAS_LEDGER_SQL}" 2>/dev/null || echo "0")"
        if [ "${HAS_LEDGER}" = "1" ]; then
            psql --host="${PGHOST:-localhost}" --port="${PGPORT:-5432}" --username="${POSTGRES_USER}" --dbname="${POSTGRES_DB}" --no-psqlrc --command="${EXPORT_LEDGER_CMD}" > "${LEDGER_SNAPSHOT_FILE}"
        fi
    fi

    if [ "${HAS_LEDGER}" = "1" ] && [ -f "${LEDGER_SNAPSHOT_FILE}" ]; then
        LEDGER_ROWS="0"
        if [ "${MODE}" = "docker" ]; then
            LEDGER_ROWS="$(MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
                --username="${POSTGRES_USER}" \
                --dbname="${POSTGRES_DB}" \
                --no-psqlrc --tuples-only --no-align \
                --command="SELECT COUNT(*) FROM deletion_ledgers;" 2>/dev/null || echo "0")"
        elif [ -n "${DATABASE_URL:-}" ]; then
            LEDGER_ROWS="$(psql "${DATABASE_URL}" --no-psqlrc --tuples-only --no-align --command="SELECT COUNT(*) FROM deletion_ledgers;" 2>/dev/null || echo "0")"
        else
            LEDGER_ROWS="$(psql --host="${PGHOST:-localhost}" --port="${PGPORT:-5432}" --username="${POSTGRES_USER}" --dbname="${POSTGRES_DB}" --no-psqlrc --tuples-only --no-align --command="SELECT COUNT(*) FROM deletion_ledgers;" 2>/dev/null || echo "0")"
        fi
        LEDGER_SNAPSHOT_STATUS="${LEDGER_SNAPSHOT_FILE} (${LEDGER_ROWS} rows)"
    else
        LEDGER_SNAPSHOT_STATUS="SKIPPED (bảng deletion_ledgers chưa tồn tại)"
    fi
fi

END_TS="$(date +%s)"
ELAPSED=$(( END_TS - START_TS ))

log "✅ Backup hoàn tất!"
log "   File    : ${BACKUP_FILE}"
log "   Size    : ${BACKUP_SIZE} bytes"
log "   SHA256  : $(cat "${CHECKSUM_FILE}")"
log "   Ledger  : ${LEDGER_SNAPSHOT_STATUS}"
log "   Thời gian: ${ELAPSED}s"

# --------------- Cleanup old backups ---------------
log "Dọn dẹp backup cũ hơn ${RETENTION_DAYS} ngày..."
find "${BACKUP_DIR}" -maxdepth 1 \
    \( -name "*.dump" -o -name "*.sql.gz" -o -name "*.sha256" -o -name "*.ledger.csv" -o -name "*.ledger.json" \) \
    -mtime "+${RETENTION_DAYS}" \
    -print -delete

log "=============================================="
log "Backup hoàn tất. RPO target < 24h ✓"
log "=============================================="
