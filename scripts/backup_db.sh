#!/usr/bin/env bash
# ==============================================================
# scripts/backup_db.sh — SongNhat Copilot Database Backup
# CRM-63 / OPS-04: RPO < 24h (run daily via cron)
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
#   DATABASE_URL=""    (set to use direct pg_dump instead of docker exec)
# ==============================================================
set -euo pipefail

# --------------- Configuration ---------------
POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-songnhat-db}"
POSTGRES_USER="${POSTGRES_USER:-songnhat}"
POSTGRES_DB="${POSTGRES_DB:-songnhat_copilot}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

TIMESTAMP="$(date -u '+%Y%m%d_%H%M%S')"
BACKUP_FILE="${BACKUP_DIR}/songnhat_copilot_${TIMESTAMP}.dump"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"

# --------------- Helpers ---------------
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }

die() { log "ERROR: $*" >&2; exit 1; }

# --------------- Ensure backup directory ---------------
mkdir -p "${BACKUP_DIR}"

log "=============================================="
log "SongNhat Copilot — PostgreSQL Backup"
log "DB: ${POSTGRES_DB} | Target: ${BACKUP_FILE}"
log "=============================================="

START_TS="$(date +%s)"

# --------------- Run pg_dump ---------------
if docker ps --filter "name=${POSTGRES_CONTAINER}" --filter "status=running" --format '{{.Names}}' 2>/dev/null \
        | grep -q "^${POSTGRES_CONTAINER}$"; then
    # --- Docker mode (không dùng -t để tránh TTY làm hỏng dữ liệu binary .dump) ---
    log "Chế độ: docker exec → container '${POSTGRES_CONTAINER}'"
    docker exec "${POSTGRES_CONTAINER}" \
        pg_dump \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --format=custom \
            --compress=9 \
            --no-password \
        > "${BACKUP_FILE}"
elif [ -n "${DATABASE_URL:-}" ] || [ -n "${PGHOST:-}" ]; then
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
else
    die "Không tìm thấy container '${POSTGRES_CONTAINER}' và chưa cấu hình DATABASE_URL/PGHOST."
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
if docker ps --filter "name=${POSTGRES_CONTAINER}" --filter "status=running" --format '{{.Names}}' 2>/dev/null \
        | grep -q "^${POSTGRES_CONTAINER}$"; then
    docker exec -i "${POSTGRES_CONTAINER}" pg_restore --list < "${BACKUP_FILE}" > /dev/null \
        || die "File backup bị hỏng — pg_restore --list thất bại!"
elif command -v pg_restore >/dev/null 2>&1; then
    pg_restore --list "${BACKUP_FILE}" > /dev/null \
        || die "File backup bị hỏng — pg_restore --list thất bại!"
fi

# --------------- Generate checksum ---------------
sha256sum "${BACKUP_FILE}" > "${CHECKSUM_FILE}" 2>/dev/null \
    || shasum -a 256 "${BACKUP_FILE}" > "${CHECKSUM_FILE}"

END_TS="$(date +%s)"
ELAPSED=$(( END_TS - START_TS ))

log "✅ Backup hoàn tất!"
log "   File    : ${BACKUP_FILE}"
log "   Size    : ${BACKUP_SIZE} bytes"
log "   SHA256  : $(cat "${CHECKSUM_FILE}")"
log "   Thời gian: ${ELAPSED}s"

# --------------- Cleanup old backups ---------------
log "Dọn dẹp backup cũ hơn ${RETENTION_DAYS} ngày..."
find "${BACKUP_DIR}" -maxdepth 1 \
    \( -name "*.dump" -o -name "*.sql.gz" -o -name "*.sha256" \) \
    -mtime "+${RETENTION_DAYS}" \
    -print -delete

log "=============================================="
log "Backup hoàn tất. RPO target < 24h ✓"
log "=============================================="
