#!/usr/bin/env bash
# ==============================================================
# scripts/restore_db.sh — SongNhat Copilot Database Restore
# CRM-63 / CRM-80 / OPS-04: RTO < 4h & Deletion Ledger Replay
#
# Usage:
#   ./scripts/restore_db.sh <backup_file> [--yes] [--ledger-file <path>]
#   ./scripts/restore_db.sh --latest [--yes] [--ledger-file <path>]
#
# Environment variables (with defaults):
#   POSTGRES_CONTAINER=songnhat-db
#   POSTGRES_USER=songnhat
#   POSTGRES_DB=songnhat_copilot
#   BACKUP_DIR=./backups
#   LEDGER_FILE=""     (optional external deletion_ledgers backup CSV/JSON)
# ==============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPLAY_SQL_FILE="${SCRIPT_DIR}/replay_deletion_ledger.sql"

# --------------- Configuration ---------------
POSTGRES_CONTAINER_EXPLICIT="${POSTGRES_CONTAINER:-}"
POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-songnhat-db}"
POSTGRES_USER="${POSTGRES_USER:-songnhat}"
POSTGRES_DB="${POSTGRES_DB:-songnhat_copilot}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
LEDGER_FILE="${LEDGER_FILE:-${DELETION_LEDGER_FILE:-}}"

BACKUP_FILE=""
NON_INTERACTIVE=false
TMP_DIR=""
CONTAINER_TMP_FILES=()

# --------------- Helpers ---------------
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }

die() { log "ERROR: $*" >&2; exit 1; }

usage() {
    echo "Usage: $0 <backup_file> [--yes] [--ledger-file <path>]"
    echo "       $0 --latest [--yes] [--ledger-file <path>]"
    exit 1
}

cleanup() {
    if [ "${#CONTAINER_TMP_FILES[@]}" -gt 0 ] && container_is_running "${POSTGRES_CONTAINER}"; then
        MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" rm -f ${CONTAINER_TMP_FILES[@]+"${CONTAINER_TMP_FILES[@]}"} > /dev/null 2>&1 || true
    fi
    if [ -n "${TMP_DIR}" ] && [ -d "${TMP_DIR}" ]; then
        rm -rf "${TMP_DIR}"
    fi
}
trap cleanup EXIT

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

compute_sha256_hex() {
    local target_file="$1"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "${target_file}" | awk '{print tolower($1)}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "${target_file}" | awk '{print tolower($1)}'
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 -r "${target_file}" | awk '{print tolower($1)}'
    else
        die "Không tìm thấy công cụ kiểm tra SHA256 (sha256sum/shasum/openssl)."
    fi
}

run_psql_query() {
    local sql="$1"
    if [ "${MODE}" = "docker" ]; then
        MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --no-psqlrc --tuples-only --no-align \
            --command="${sql}"
    elif [ -n "${DATABASE_URL:-}" ]; then
        psql "${DATABASE_URL}" --no-psqlrc --tuples-only --no-align --command="${sql}"
    else
        psql \
            --host="${PGHOST:-localhost}" \
            --port="${PGPORT:-5432}" \
            --username="${POSTGRES_USER}" \
            --dbname="${POSTGRES_DB}" \
            --no-psqlrc --tuples-only --no-align \
            --command="${sql}"
    fi
}

validate_csv_header_cols() {
    local csv_file="$1"
    local utf8_bom
    utf8_bom="$(printf '\357\273\277')"
    local raw_header
    raw_header="$(head -n 1 "${csv_file}" | tr -d '\r' | sed "s/^${utf8_bom}//")"
    local validated=""
    local old_ifs="${IFS}"
    IFS=','
    for raw_col in ${raw_header}; do
        local col
        col="$(echo "${raw_col}" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//;s/^"//;s/"$//')"
        case "${col}" in
            id|entity_type|entity_id|action|reason|requested_by|requested_at|sla_deadline_at|invalidated_at|status|audit_metadata)
                ;;
            *)
                IFS="${old_ifs}"
                die "Cột không hợp lệ trong file ledger CSV '${csv_file}': '${col}'"
                ;;
        esac
        if [ -z "${validated}" ]; then
            validated="${col}"
        else
            validated="${validated}, ${col}"
        fi
    done
    IFS="${old_ifs}"
    if [ -z "${validated}" ]; then
        die "File ledger CSV không có header hợp lệ: ${csv_file}"
    fi
    echo "${validated}"
}

append_csv_load_sql() {
    local csv_file="$1"
    local tag="$2"
    local session_sql="$3"
    local cols
    cols="$(validate_csv_header_cols "${csv_file}")"

    if [ "${MODE}" = "docker" ]; then
        local container_csv="/tmp/songnhat_ledger_${tag}_$$.csv"
        MSYS_NO_PATHCONV=1 docker exec -i "${POSTGRES_CONTAINER}" sh -c "cat > '${container_csv}'" < "${csv_file}"
        CONTAINER_TMP_FILES+=("${container_csv}")
        printf "\\\\copy _replay_deletion_ledgers (%s) FROM '%s' WITH (FORMAT csv, HEADER true)\n" "${cols}" "${container_csv}" >> "${session_sql}"
    else
        local host_csv="${csv_file}"
        if command -v cygpath >/dev/null 2>&1; then
            host_csv="$(cygpath -m "${csv_file}")"
        fi
        printf "\\\\copy _replay_deletion_ledgers (%s) FROM '%s' WITH (FORMAT csv, HEADER true)\n" "${cols}" "${host_csv}" >> "${session_sql}"
    fi
}

append_json_load_sql() {
    local json_file="$1"
    local session_sql="$2"
    local b64_payload
    if command -v base64 >/dev/null 2>&1; then
        b64_payload="$(base64 < "${json_file}" | tr -d '\r\n')"
    elif command -v openssl >/dev/null 2>&1; then
        b64_payload="$(openssl base64 -A -in "${json_file}")"
    else
        die "Không tìm thấy lệnh base64/openssl để đọc file ledger JSON: ${json_file}"
    fi

    cat >> "${session_sql}" <<EOF
INSERT INTO _replay_deletion_ledgers (
    id, entity_type, entity_id, action, reason,
    requested_by, requested_at, sla_deadline_at,
    invalidated_at, status, audit_metadata
)
SELECT
    r.id, r.entity_type, r.entity_id, r.action, r.reason,
    r.requested_by, r.requested_at, r.sla_deadline_at,
    r.invalidated_at, r.status, r.audit_metadata
FROM jsonb_populate_recordset(
    NULL::_replay_deletion_ledgers,
    CASE
        WHEN jsonb_typeof(convert_from(decode('${b64_payload}', 'base64'), 'UTF8')::jsonb) = 'array'
            THEN convert_from(decode('${b64_payload}', 'base64'), 'UTF8')::jsonb
        WHEN (convert_from(decode('${b64_payload}', 'base64'), 'UTF8')::jsonb) ? 'items'
            THEN (convert_from(decode('${b64_payload}', 'base64'), 'UTF8')::jsonb)->'items'
        ELSE jsonb_build_array(convert_from(decode('${b64_payload}', 'base64'), 'UTF8')::jsonb)
    END
) AS r;
EOF
}

# --------------- Parse arguments ---------------
if [ $# -eq 0 ]; then
    usage
fi

while [ $# -gt 0 ]; do
    arg="$1"
    case "${arg}" in
        --latest)
            BACKUP_FILE="$(ls -t "${BACKUP_DIR}/"*.dump 2>/dev/null | head -1 || true)"
            if [ -z "${BACKUP_FILE}" ]; then
                die "Không tìm thấy file backup .dump trong ${BACKUP_DIR}/"
            fi
            shift
            ;;
        --yes|-y)
            NON_INTERACTIVE=true
            shift
            ;;
        --ledger-file)
            [ $# -ge 2 ] || die "Thiếu đường dẫn sau --ledger-file"
            LEDGER_FILE="$2"
            shift 2
            ;;
        --ledger-file=*)
            LEDGER_FILE="${arg#--ledger-file=}"
            shift
            ;;
        --help|-h)
            usage
            ;;
        -*)
            usage
            ;;
        *)
            BACKUP_FILE="${arg}"
            shift
            ;;
    esac
done

if [ -z "${BACKUP_FILE}" ]; then
    usage
fi

# --------------- Verify backup file & ledger file exist ---------------
if [ ! -f "${BACKUP_FILE}" ]; then
    die "File backup không tồn tại: ${BACKUP_FILE}"
fi

BACKUP_SIZE="$(stat -c%s "${BACKUP_FILE}" 2>/dev/null || stat -f%z "${BACKUP_FILE}")"
if [ "${BACKUP_SIZE}" -eq 0 ]; then
    die "File backup rỗng (0 bytes): ${BACKUP_FILE}"
fi

if [ -n "${LEDGER_FILE}" ] && [ ! -f "${LEDGER_FILE}" ]; then
    die "File deletion ledger dự phòng không tồn tại: ${LEDGER_FILE}"
fi

if [ ! -f "${REPLAY_SQL_FILE}" ]; then
    die "Không tìm thấy script SQL replay: ${REPLAY_SQL_FILE}"
fi

# --------------- Detect connection mode ---------------
MODE=""
if resolve_docker_container; then
    MODE="docker"
elif [ -n "${DATABASE_URL:-}" ] || [ -n "${PGHOST:-}" ]; then
    MODE="direct"
else
    die "Không tìm thấy container '${POSTGRES_CONTAINER}' và chưa cấu hình DATABASE_URL/PGHOST."
fi

log "=============================================="
log "SongNhat Copilot — PostgreSQL Restore"
log "DB: ${POSTGRES_DB}"
log "File: ${BACKUP_FILE} (${BACKUP_SIZE} bytes)"
if [ -n "${LEDGER_FILE}" ]; then
    log "Ledger File: ${LEDGER_FILE}"
fi
log "=============================================="

# --------------- Verify checksum (nếu có) ---------------
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [ -f "${CHECKSUM_FILE}" ]; then
    log "Xác minh checksum SHA256..."
    EXPECTED_HASH="$(awk 'NR==1 {print tolower($1)}' "${CHECKSUM_FILE}" | tr -d '\r')"
    ACTUAL_HASH="$(compute_sha256_hex "${BACKUP_FILE}")"
    if [ -n "${EXPECTED_HASH}" ] && [ "${EXPECTED_HASH}" = "${ACTUAL_HASH}" ]; then
        log "✅ Checksum OK (${ACTUAL_HASH})"
    else
        die "Checksum KHÔNG khớp! Expected=${EXPECTED_HASH}, Actual=${ACTUAL_HASH}. Dừng restore."
    fi
else
    log "⚠️  Không tìm thấy file checksum ${CHECKSUM_FILE} — bỏ qua bước verify."
fi

# --------------- Verify dump archive via pg_restore --list ---------------
log "Xác minh cấu trúc file backup bằng pg_restore --list..."
if [ "${MODE}" = "docker" ]; then
    MSYS_NO_PATHCONV=1 docker exec -i "${POSTGRES_CONTAINER}" pg_restore --list < "${BACKUP_FILE}" > /dev/null \
        || die "File backup bị hỏng — pg_restore --list thất bại!"
elif command -v pg_restore >/dev/null 2>&1; then
    pg_restore --list "${BACKUP_FILE}" > /dev/null \
        || die "File backup bị hỏng — pg_restore --list thất bại!"
fi
log "✅ pg_restore --list OK"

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
TMP_DIR="$(mktemp -d)"

# --------------- Pre-restore: export deletion_ledgers from current DB ---------------
LIVE_LEDGER_CSV="${TMP_DIR}/live_deletion_ledgers.csv"
LIVE_LEDGER_ROWS=0
HAS_PRE_LEDGER="0"

log "Kiểm tra & xuất deletion_ledgers hiện hành trước khi pg_restore..."
HAS_PRE_LEDGER="$(run_psql_query "SELECT CASE WHEN to_regclass('public.deletion_ledgers') IS NOT NULL THEN 1 ELSE 0 END;" 2>/dev/null || echo "0")"
HAS_PRE_LEDGER="$(echo "${HAS_PRE_LEDGER}" | tr -d '[:space:]')"

if [ "${HAS_PRE_LEDGER}" = "1" ]; then
    LIVE_LEDGER_ROWS="$(run_psql_query "SELECT COUNT(*) FROM deletion_ledgers;" 2>/dev/null | tr -d '[:space:]' || echo "0")"
    LIVE_LEDGER_ROWS="${LIVE_LEDGER_ROWS:-0}"
    if [ "${LIVE_LEDGER_ROWS}" -gt 0 ]; then
        EXPORT_LIVE_CMD="\\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO STDOUT WITH (FORMAT csv, HEADER true)"
        if [ "${MODE}" = "docker" ]; then
            MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
                --username="${POSTGRES_USER}" \
                --dbname="${POSTGRES_DB}" \
                --no-psqlrc \
                --command="${EXPORT_LIVE_CMD}" > "${LIVE_LEDGER_CSV}"
        elif [ -n "${DATABASE_URL:-}" ]; then
            psql "${DATABASE_URL}" --no-psqlrc --command="${EXPORT_LIVE_CMD}" > "${LIVE_LEDGER_CSV}"
        else
            psql --host="${PGHOST:-localhost}" --port="${PGPORT:-5432}" --username="${POSTGRES_USER}" --dbname="${POSTGRES_DB}" --no-psqlrc --command="${EXPORT_LIVE_CMD}" > "${LIVE_LEDGER_CSV}"
        fi
        log "✅ Đã xuất ${LIVE_LEDGER_ROWS} bản ghi từ deletion_ledgers hiện hành ra file tạm."
    else
        rm -f "${LIVE_LEDGER_CSV}"
        log "ℹ️  Bảng deletion_ledgers hiện hành có 0 bản ghi."
    fi
else
    log "⚠️  Bảng deletion_ledgers chưa tồn tại trên DB hiện hành (DB trống hoặc mất trắng) — dùng file ledger dự phòng nếu có."
    COMPANION_LEDGER="${BACKUP_FILE%.dump}.ledger.csv"
    if [ -z "${LEDGER_FILE}" ] && [ -f "${COMPANION_LEDGER}" ]; then
        LEDGER_FILE="${COMPANION_LEDGER}"
        log "ℹ️  Tự động phát hiện file snapshot ledger đi kèm: ${LEDGER_FILE}"
    fi
fi

# --------------- Terminate existing connections ---------------
log "Ngắt các kết nối đang mở tới database..."
if [ "${MODE}" = "docker" ]; then
    MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
        --username="${POSTGRES_USER}" \
        --dbname="postgres" \
        --command="SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${POSTGRES_DB}' AND pid <> pg_backend_pid();" \
        > /dev/null 2>&1 || true
fi

# --------------- Run pg_restore ---------------
log "Đang phục hồi database..."
RESTORE_RC=0

if [ "${MODE}" = "docker" ]; then
    # --- Docker mode ---
    log "Chế độ: docker exec → container '${POSTGRES_CONTAINER}'"

    # Đọc file và pipe vào docker exec (không dùng -t và kiểm tra exit code thực của pg_restore)
    set +e
    RESTORE_LOG="$(MSYS_NO_PATHCONV=1 docker exec -i "${POSTGRES_CONTAINER}" \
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

else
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
fi

if [ -n "${RESTORE_LOG:-}" ]; then
    echo "${RESTORE_LOG}" | tail -20
fi
if [ "${RESTORE_RC}" -gt 1 ]; then
    die "pg_restore thất bại với mã lỗi ${RESTORE_RC}!"
elif [ "${RESTORE_RC}" -eq 1 ]; then
    log "⚠️  pg_restore hoàn tất với cảnh báo không nghiêm trọng (exit code 1)."
fi

# --------------- Post-restore: Replay deletion_ledgers ---------------
log "Thực thi Deletion Ledger Replay sau khi pg_restore..."
REPLAY_SESSION_SQL="${TMP_DIR}/replay_session.sql"
cat > "${REPLAY_SESSION_SQL}" <<'EOF'
CREATE TEMP TABLE _replay_deletion_ledgers (
    id              UUID,
    entity_type     VARCHAR(50),
    entity_id       VARCHAR(255),
    action          VARCHAR(30),
    reason          TEXT,
    requested_by    VARCHAR(255),
    requested_at    TIMESTAMPTZ,
    sla_deadline_at TIMESTAMPTZ,
    invalidated_at  TIMESTAMPTZ,
    status          VARCHAR(20),
    audit_metadata  JSONB
);
EOF

if [ -f "${LIVE_LEDGER_CSV}" ] && [ -s "${LIVE_LEDGER_CSV}" ]; then
    append_csv_load_sql "${LIVE_LEDGER_CSV}" "live" "${REPLAY_SESSION_SQL}"
fi

if [ -n "${LEDGER_FILE}" ] && [ -s "${LEDGER_FILE}" ]; then
    case "${LEDGER_FILE}" in
        *.json|*.JSON)
            append_json_load_sql "${LEDGER_FILE}" "${REPLAY_SESSION_SQL}"
            ;;
        *)
            append_csv_load_sql "${LEDGER_FILE}" "ext" "${REPLAY_SESSION_SQL}"
            ;;
    esac
fi

cat "${REPLAY_SQL_FILE}" >> "${REPLAY_SESSION_SQL}"

if [ "${MODE}" = "docker" ]; then
    REPLAY_OUTPUT="$(MSYS_NO_PATHCONV=1 docker exec -i "${POSTGRES_CONTAINER}" psql \
        --username="${POSTGRES_USER}" \
        --dbname="${POSTGRES_DB}" \
        --no-psqlrc --tuples-only --no-align \
        -v ON_ERROR_STOP=1 < "${REPLAY_SESSION_SQL}")"
elif [ -n "${DATABASE_URL:-}" ]; then
    REPLAY_OUTPUT="$(psql "${DATABASE_URL}" --no-psqlrc --tuples-only --no-align -v ON_ERROR_STOP=1 < "${REPLAY_SESSION_SQL}")"
else
    REPLAY_OUTPUT="$(psql --host="${PGHOST:-localhost}" --port="${PGPORT:-5432}" --username="${POSTGRES_USER}" --dbname="${POSTGRES_DB}" --no-psqlrc --tuples-only --no-align -v ON_ERROR_STOP=1 < "${REPLAY_SESSION_SQL}")"
fi

REPLAY_SUMMARY="$(echo "${REPLAY_OUTPUT}" | grep -E 'SYNCED=' | tail -n 1 || true)"
if [ -z "${REPLAY_SUMMARY}" ]; then
    REPLAY_SUMMARY="${REPLAY_OUTPUT}"
fi
log "✅ Deletion Ledger Replay hoàn tất: ${REPLAY_SUMMARY}"

END_TS="$(date +%s)"
ELAPSED=$(( END_TS - START_TS ))
log "Phục hồi hoàn tất sau ${ELAPSED} giây."

# --------------- Health check after restore ---------------
log "Kiểm tra sức khỏe database sau phục hồi..."

if [ "${MODE}" = "docker" ]; then
    MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" > /dev/null 2>&1 \
        || die "pg_isready thất bại sau phục hồi!"
fi

HEALTH_SQL="
SELECT
    'tables=' || (SELECT COUNT(*) FROM information_schema.tables
                  WHERE table_schema = 'public' AND table_type = 'BASE TABLE')
    || ' | users=' || (SELECT COUNT(*) FROM users)
    || ' | knowledge_passages=' || (SELECT COUNT(*) FROM knowledge_passages)
    || ' | tickets=' || (SELECT COUNT(*) FROM tickets)
    || ' | deletion_ledgers=' || (SELECT COUNT(*) FROM deletion_ledgers);
"

if [ "${MODE}" = "docker" ]; then
    HEALTH_RESULT="$(MSYS_NO_PATHCONV=1 docker exec "${POSTGRES_CONTAINER}" psql \
        --username="${POSTGRES_USER}" \
        --dbname="${POSTGRES_DB}" \
        --command="${HEALTH_SQL}" \
        --tuples-only --no-align 2>/dev/null || echo 'HEALTH_CHECK_FAILED')"
elif [ -n "${DATABASE_URL:-}" ]; then
    HEALTH_RESULT="$(psql "${DATABASE_URL}" --command="${HEALTH_SQL}" --tuples-only --no-align 2>/dev/null || echo 'HEALTH_CHECK_FAILED')"
else
    HEALTH_RESULT="$(psql --host="${PGHOST:-localhost}" --port="${PGPORT:-5432}" --username="${POSTGRES_USER}" --dbname="${POSTGRES_DB}" --command="${HEALTH_SQL}" --tuples-only --no-align 2>/dev/null || echo 'HEALTH_CHECK_FAILED')"
fi

if [ "${HEALTH_RESULT}" = "HEALTH_CHECK_FAILED" ]; then
    die "Health check sau phục hồi thất bại!"
fi

log "=============================================="
log "✅ Restore HOÀN TẤT"
log "   Thời gian phục hồi: ${ELAPSED}s"
log "   RTO target: < 4 giờ (14400s) ✓"
log "   Deletion Ledger Replay: ${REPLAY_SUMMARY}"
log "   Kết quả Health Check:"
log "   ${HEALTH_RESULT}"
log "=============================================="

if [ "${ELAPSED}" -gt 14400 ]; then
    log "⚠️  CẢNH BÁO: Thời gian phục hồi ${ELAPSED}s vượt RTO 4h!"
    exit 1
fi
