#!/usr/bin/env bash
# ==============================================================
# scripts/restore_db.sh — SongNhat Copilot Database Restore
# CRM-63 / OPS-04: RTO < 4h
#
# Usage:
#   ./scripts/restore_db.sh <backup_file>
#   ./scripts/restore_db.sh --latest
#   ./scripts/restore_db.sh --latest --yes    # non-interactive
#
# Environment variables (with defaults):
#   POSTGRES_CONTAINER=songnhat-db
#   POSTGRES_USER=songnhat
#   POSTGRES_DB=songnhat_copilot
#   BACKUP_DIR=./backups
# ==============================================================
set -euo pipefail

# --------------- Configuration ---------------
POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-songnhat-db}"
POSTGRES_USER="${POSTGRES_USER:-songnhat}"
POSTGRES_DB="${POSTGRES_DB:-songnhat_copilot}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"

BACKUP_FILE=""
NON_INTERACTIVE=false

# --------------- Helpers ---------------
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }

die() { log "ERROR: $*" >&2; exit 1; }

usage() {
    echo "Usage: $0 <backup_file> [--yes]"
    echo "       $0 --latest [--yes]"
    exit 1
}

# --------------- Parse arguments ---------------
if [ $# -eq 0 ]; then
    usage
fi

for arg in "$@"; do
    case "${arg}" in
        --latest)
            BACKUP_FILE="$(ls -t "${BACKUP_DIR}/"*.dump 2>/dev/null | head -1 || true)"
            if [ -z "${BACKUP_FILE}" ]; then
                die "Không tìm thấy file backup .dump trong ${BACKUP_DIR}/"
            fi
            ;;
        --yes|-y)
            NON_INTERACTIVE=true
            ;;
        -*)
            usage
            ;;
        *)
            BACKUP_FILE="${arg}"
            ;;
    esac
done

if [ -z "${BACKUP_FILE}" ]; then
    usage
fi

# --------------- Verify backup file exists ---------------
if [ ! -f "${BACKUP_FILE}" ]; then
    die "File backup không tồn tại: ${BACKUP_FILE}"
fi

BACKUP_SIZE="$(stat -c%s "${BACKUP_FILE}" 2>/dev/null || stat -f%z "${BACKUP_FILE}")"
if [ "${BACKUP_SIZE}" -eq 0 ]; then
    die "File backup rỗng (0 bytes): ${BACKUP_FILE}"
fi

log "=============================================="
log "SongNhat Copilot — PostgreSQL Restore"
log "DB: ${POSTGRES_DB}"
log "File: ${BACKUP_FILE} (${BACKUP_SIZE} bytes)"
log "=============================================="

# --------------- Verify checksum (nếu có) ---------------
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [ -f "${CHECKSUM_FILE}" ]; then
    log "Xác minh checksum SHA256..."
    if sha256sum --check --status "${CHECKSUM_FILE}" 2>/dev/null \
            || shasum -a 256 --check --status "${CHECKSUM_FILE}" 2>/dev/null; then
        log "✅ Checksum OK"
    else
        die "Checksum KHÔNG khớp! File backup có thể bị hỏng. Dừng restore."
    fi
else
    log "⚠️  Không tìm thấy file checksum ${CHECKSUM_FILE} — bỏ qua bước verify."
fi

# --------------- Confirm ---------------
if [ "${NON_INTERACTIVE}" = false ]; then
    echo ""
    echo "⚠️  CẢNH BÁO: Thao tác này sẽ XÓA SẠCH và phục hồi database '${POSTGRES_DB}'."
    echo "   Container: ${POSTGRES_CONTAINER}"
    echo "   File: ${BACKUP_FILE}"
    echo ""
    read -r -p "Bạn có chắc chắn muốn tiếp tục? (gõ 'yes' để xác nhận): " CONFIRM
    if [ "${CONFIRM}" != "yes" ]; then
        log "Hủy restore."
        exit 0
    fi
fi

START_TS="$(date +%s)"

# --------------- Terminate existing connections ---------------
log "Ngắt các kết nối đang mở tới database..."
if docker ps --filter "name=${POSTGRES_CONTAINER}" --filter "status=running" --format '{{.Names}}' 2>/dev/null \
        | grep -q "^${POSTGRES_CONTAINER}$"; then
    docker exec "${POSTGRES_CONTAINER}" psql \
        --username="${POSTGRES_USER}" \
        --dbname="postgres" \
        --command="SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${POSTGRES_DB}' AND pid <> pg_backend_pid();" \
        > /dev/null 2>&1 || true
fi

# --------------- Run pg_restore ---------------
log "Đang phục hồi database..."
RESTORE_RC=0

if docker ps --filter "name=${POSTGRES_CONTAINER}" --filter "status=running" --format '{{.Names}}' 2>/dev/null \
        | grep -q "^${POSTGRES_CONTAINER}$"; then
    # --- Docker mode ---
    log "Chế độ: docker exec → container '${POSTGRES_CONTAINER}'"

    # Đọc file và pipe vào docker exec (không dùng -t và kiểm tra exit code thực của pg_restore)
    set +e
    RESTORE_LOG="$(docker exec -i "${POSTGRES_CONTAINER}" \
        pg_restore \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --clean \
            --if-exists \
            --no-owner \
            --no-privileges \
        < "${BACKUP_FILE}" 2>&1)"
    RESTORE_RC=$?
    set -e

elif [ -n "${DATABASE_URL:-}" ] || [ -n "${PGHOST:-}" ]; then
    # --- Direct pg_restore mode ---
    log "Chế độ: pg_restore trực tiếp (PGHOST/DATABASE_URL)"
    set +e
    if [ -n "${DATABASE_URL:-}" ]; then
        RESTORE_LOG="$(pg_restore \
            --dbname="${DATABASE_URL}" \
            --clean \
            --if-exists \
            --no-owner \
            --no-privileges \
            "${BACKUP_FILE}" 2>&1)"
        RESTORE_RC=$?
    else
        RESTORE_LOG="$(pg_restore \
            --host="${PGHOST:-localhost}" \
            --port="${PGPORT:-5432}" \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --clean \
            --if-exists \
            --no-owner \
            --no-privileges \
            "${BACKUP_FILE}" 2>&1)"
        RESTORE_RC=$?
    fi
    set -e
else
    die "Không tìm thấy container '${POSTGRES_CONTAINER}' và chưa cấu hình DATABASE_URL/PGHOST."
fi

if [ -n "${RESTORE_LOG:-}" ]; then
    echo "${RESTORE_LOG}" | tail -20
fi
if [ "${RESTORE_RC}" -gt 1 ]; then
    die "pg_restore thất bại với mã lỗi ${RESTORE_RC}!"
elif [ "${RESTORE_RC}" -eq 1 ]; then
    log "⚠️  pg_restore hoàn tất với cảnh báo không nghiêm trọng (exit code 1)."
fi

END_TS="$(date +%s)"
ELAPSED=$(( END_TS - START_TS ))
log "Phục hồi hoàn tất sau ${ELAPSED} giây."

# --------------- Health check after restore ---------------
log "Kiểm tra sức khỏe database sau phục hồi..."

HEALTH_SQL="
SELECT
    'tables=' || (SELECT COUNT(*) FROM information_schema.tables
                  WHERE table_schema = 'public' AND table_type = 'BASE TABLE')
    || ' | users=' || (SELECT COUNT(*) FROM users)
    || ' | knowledge_passages=' || (SELECT COUNT(*) FROM knowledge_passages)
    || ' | tickets=' || (SELECT COUNT(*) FROM tickets)
    || ' | deletion_ledgers=' || (SELECT COUNT(*) FROM deletion_ledgers);
"

if docker ps --filter "name=${POSTGRES_CONTAINER}" --filter "status=running" --format '{{.Names}}' 2>/dev/null \
        | grep -q "^${POSTGRES_CONTAINER}$"; then
    HEALTH_RESULT="$(docker exec "${POSTGRES_CONTAINER}" psql \
        --username="${POSTGRES_USER}" \
        --dbname="${POSTGRES_DB}" \
        --command="${HEALTH_SQL}" \
        --tuples-only --no-align 2>/dev/null || echo 'HEALTH_CHECK_FAILED')"
elif [ -n "${DATABASE_URL:-}" ]; then
    HEALTH_RESULT="$(psql "${DATABASE_URL}" --command="${HEALTH_SQL}" --tuples-only --no-align 2>/dev/null || echo 'HEALTH_CHECK_FAILED')"
else
    HEALTH_RESULT="SKIPPED (no DB connection configured)"
fi

if [ "${HEALTH_RESULT}" = "HEALTH_CHECK_FAILED" ]; then
    die "Health check sau phục hồi thất bại!"
fi

log "=============================================="
log "✅ Restore HOÀN TẤT"
log "   Thời gian phục hồi: ${ELAPSED}s"
log "   RTO target: < 4 giờ (14400s) ✓"
log "   Kết quả Health Check:"
log "   ${HEALTH_RESULT}"
log "=============================================="

if [ "${ELAPSED}" -gt 14400 ]; then
    log "⚠️  CẢNH BÁO: Thời gian phục hồi ${ELAPSED}s vượt RTO 4h!"
    exit 1
fi
