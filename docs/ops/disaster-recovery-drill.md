# Hướng dẫn Vận hành & Kịch bản Diễn tập Phục hồi Thảm họa

> **Dự án:** SongNhat Copilot  
> **Phiên bản:** CRM-63 / CRM-80 (WP-06 & Infra)  
> **Cập nhật:** 2026-12-15 (diễn tập CRM-124)  
> **Phụ trách:** Tấn Triều (WP-06 & Infra)

---

## 1. Kiến trúc Vận hành Docker Compose Production

### 1.1 Sơ đồ 4 container chính

```mermaid
flowchart LR
    subgraph songnhat-net ["Bridge Network: songnhat-net"]
        DB["🐘 songnhat-db\npostgres:16-alpine\nPort: 5432"]
        INIT["⚙️ songnhat-db-init\none-shot schema loader"]
        CAM["⚙️ songnhat-camunda\noperaton/operaton:latest\nPort: 8088→8080"]
        BE["🚀 songnhat-backend\nFastAPI\nPort: 8000"]
        FE["🌐 songnhat-frontend\nReact + Nginx\nPort: 80"]
    end

    DB -->|service_healthy| INIT
    DB -->|service_healthy| BE
    CAM -->|service_healthy| BE
    BE -->|service_healthy| FE

    DB -.->|pgdata volume| PG[(pgdata)]
    DB -.->|backup mount| BK[/./backups/]
    CAM -.->|H2 data volume| CD[(camunda_data)]
    BE -.->|runtime volume| BD[(backend_data)]
```

### 1.2 Thông tin chi tiết các Container

| # | Container | Image | Port ngoài → trong | Volume độc lập | Healthcheck |
|---|-----------|-------|---------------------|----------------|-------------|
| 1 | `songnhat-db` | `postgres:16-alpine` | `5432:5432` | `pgdata:/var/lib/postgresql/data` | `pg_isready` |
| 2 | `songnhat-db-init` | `postgres:16-alpine` | — (one-shot) | `./docs/database/schema.sql:ro` | — |
| 3 | `songnhat-camunda` | `operaton/operaton:latest` | `8088:8080` | `camunda_data:/operaton/operaton-h2-default` | `/engine-rest/engine` |
| 4 | `songnhat-backend` | FastAPI (custom) | `8000:8000` | `backend_data` + `./backend:/app` | `/docs` endpoint |
| 5 | `songnhat-frontend` | React Nginx (custom) | `80:80` | — | HTTP 200 |

### 1.3 Biến môi trường quan trọng

```env
# PostgreSQL
POSTGRES_USER=songnhat
POSTGRES_PASSWORD=<secret>
POSTGRES_DB=songnhat_copilot
POSTGRES_PORT=5432

# Camunda
CAMUNDA_PORT=8088
CAMUNDA_URL=http://camunda:8080   # Backend gọi nội bộ

# JWT
JWT_SECRET_KEY=<secret>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60

# Admin seed
SEED_ADMIN_EMAIL=admin@example.com
SEED_ADMIN_PASSWORD=<secret>
```

> [!IMPORTANT]
> Sao chép `.env.example` → `.env` và điền giá trị thật trước khi chạy production.

### 1.4 Lệnh khởi động

```bash
# Khởi động toàn bộ hệ thống
docker compose up -d

# Kiểm tra trạng thái
docker compose ps

# Xem log realtime
docker compose logs -f

# Dừng và xóa container (giữ volumes)
docker compose down

# Dừng và xóa cả volumes (NGUY HIỂM — mất dữ liệu!)
docker compose down -v
```

---

## 2. Chính sách Sao lưu & Phục hồi

### 2.1 Mục tiêu (SLO)

| Chỉ số | Mục tiêu | Phương pháp |
|--------|----------|-------------|
| **RPO** (Recovery Point Objective) | < 24 giờ | Cron backup hàng ngày lúc 02:00 UTC (`backup_db.sh` / `backup_db.ps1`) |
| **RTO** (Recovery Time Objective) | < 4 giờ | Script `restore_db.sh` / `restore_db.ps1` tự động + Deletion Ledger Replay |
| **SLA Invalidation** | ≤ 5 phút | `deletion_ledgers` + revocation ngay lập tức + tự động replay sau restore |

### 2.2 Thiết lập Cronjob hàng ngày (RPO < 24h)

```bash
# Mở crontab
crontab -e

# Thêm dòng sau (chạy backup lúc 02:00 UTC mỗi ngày)
0 2 * * * cd /path/to/support-resolution-ai && bash scripts/backup_db.sh >> /var/log/songnhat_backup.log 2>&1
```

> [!TIP]
> Nên kết hợp với lưu trữ off-site (S3, GCS, hoặc NFS mount) để bảo vệ backup khỏi mất hoàn toàn khi server lỗi.

### 2.3 Quy trình backup thủ công

**Linux / macOS / Git Bash:**

```bash
# Backup ngay lập tức (kèm snapshot ledger)
./scripts/backup_db.sh

# Kết quả: backups/songnhat_copilot_YYYYMMDD_HHMMSS.dump
#          backups/songnhat_copilot_YYYYMMDD_HHMMSS.dump.sha256
#          backups/songnhat_copilot_YYYYMMDD_HHMMSS.ledger.csv
```

**Windows PowerShell:**

```powershell
# Backup an toàn binary qua docker exec + docker cp
.\scripts\backup_db.ps1
```

**Cấu hình có thể ghi đè qua biến môi trường:**

```bash
POSTGRES_CONTAINER=songnhat-db \
POSTGRES_USER=songnhat \
POSTGRES_DB=songnhat_copilot \
BACKUP_DIR=./backups \
RETENTION_DAYS=7 \
./scripts/backup_db.sh
```

### 2.4 Quy trình phục hồi & Deletion Ledger Replay

Cả `scripts/restore_db.sh` và `scripts/restore_db.ps1` đều tự động:
1. Xác minh checksum `SHA256` và cấu trúc archive bằng `pg_restore --list`.
2. Trước khi ngắt kết nối và chạy `pg_restore`, xuất các bản ghi từ `deletion_ledgers` hiện hành (hoặc dùng file dự phòng `--ledger-file` / `-LedgerFile` nếu DB gốc bị mất trắng).
3. Chạy `pg_restore --clean --if-exists --no-owner --no-privileges`.
4. Phát lại toàn bộ `deletion_ledgers` (`scripts/replay_deletion_ledger.sql`) lên DB vừa khôi phục để đảm bảo dữ liệu đã thu hồi/xóa không bị "sống lại".
5. Đo thời gian RTO, kiểm tra `pg_isready` và chạy health check bảng chính.

```bash
# Linux / macOS / Git Bash
./scripts/restore_db.sh backups/songnhat_copilot_20261205_170653.dump
./scripts/restore_db.sh --latest --yes
./scripts/restore_db.sh --latest --yes --ledger-file backups/external_ledger.csv
```

```powershell
# Windows PowerShell
.\scripts\restore_db.ps1 -Latest -Yes
.\scripts\restore_db.ps1 -Latest -Yes -LedgerFile .\backups\external_ledger.csv
```

---

## 3. Kịch bản Diễn tập Phục hồi (DR Drill Runbook)

> [!WARNING]
> Thực hiện DR Drill trên môi trường **staging/test** — KHÔNG phải production. Toàn bộ dữ liệu DB sẽ bị xóa và phục hồi lại.

### Bước 1 — Chuẩn bị môi trường & dữ liệu mẫu

```bash
# 1. Khởi động toàn bộ hệ thống
docker compose up -d

# Chờ tất cả healthy
docker compose ps

# 2. Seed dữ liệu mẫu (nếu chưa có)
#    Hệ thống tự seed khi backend khởi động lần đầu.
#    Hoặc gọi API:
curl -s http://localhost:8000/docs | grep -o 'SongNhat'

# 3. Kiểm tra số bản ghi hiện có
docker exec songnhat-db psql -U songnhat -d songnhat_copilot \
  -c "SELECT schemaname, tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;"
```

**✅ Tiêu chí pass:** Hệ thống khởi động, ít nhất các bảng `users`, `knowledge_passages`, `tickets`, `deletion_ledgers` tồn tại.

---

### Bước 2 — Tạo bản backup

```bash
# Ghi lại thời điểm bắt đầu
DRILL_START="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "DR Drill bắt đầu lúc: ${DRILL_START}"

# Chạy backup
./scripts/backup_db.sh

# Lưu tên file backup
BACKUP_FILE="$(ls -t ./backups/*.dump | head -1)"
echo "File backup: ${BACKUP_FILE}"
```

**✅ Tiêu chí pass:** File `.dump` được tạo, kích thước > 0 bytes, file `.sha256` tồn tại.

---

### Bước 3 — Giả lập sự cố (xóa bảng / mất dữ liệu)

```bash
# Giả lập sự cố: xóa một bảng quan trọng
echo "⚠️ Giả lập sự cố: xóa bảng knowledge_passages..."
docker exec songnhat-db psql -U songnhat -d songnhat_copilot \
  -c "DROP TABLE IF EXISTS knowledge_passages CASCADE;"

# Xác nhận bảng đã bị xóa
docker exec songnhat-db psql -U songnhat -d songnhat_copilot \
  -c "\dt knowledge_passages"
# Kết quả mong đợi: "No relations found"

INCIDENT_TIME="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "Sự cố xảy ra lúc: ${INCIDENT_TIME}"
```

> [!CAUTION]
> Lệnh DROP TABLE sẽ xóa vĩnh viễn dữ liệu. Chỉ chạy trên môi trường test.

---

### Bước 4 — Phục hồi database

```bash
# Ghi lại thời điểm bắt đầu restore
RESTORE_START="$(date +%s)"
echo "Bắt đầu restore lúc: $(date -u '+%Y-%m-%dT%H:%M:%SZ')"

# Phục hồi từ backup mới nhất (non-interactive)
./scripts/restore_db.sh --latest --yes

RESTORE_END="$(date +%s)"
ELAPSED_RESTORE=$(( RESTORE_END - RESTORE_START ))
echo "Thời gian restore: ${ELAPSED_RESTORE}s ($(( ELAPSED_RESTORE / 60 )) phút)"
```

**✅ Tiêu chí pass:** Script kết thúc không có lỗi, `ELAPSED_RESTORE < 14400` (< 4 giờ).

---

### Bước 5 — Xác minh toàn vẹn dữ liệu & ứng dụng

```bash
# 5a. Kiểm tra bảng tồn tại
docker exec songnhat-db psql -U songnhat -d songnhat_copilot \
  -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name;"

# 5b. Kiểm tra số bản ghi
docker exec songnhat-db psql -U songnhat -d songnhat_copilot -c "
SELECT
  (SELECT COUNT(*) FROM users)              AS users,
  (SELECT COUNT(*) FROM knowledge_passages) AS knowledge_passages,
  (SELECT COUNT(*) FROM tickets)            AS tickets,
  (SELECT COUNT(*) FROM deletion_ledgers)   AS deletion_ledgers;
"

# 5c. Kiểm tra ứng dụng backend
curl -s http://localhost:8000/ | python3 -m json.tool

# 5d. Restart backend để kết nối lại DB
docker compose restart backend
docker compose ps

# 5e. Chờ backend healthy
sleep 20
curl -sf http://localhost:8000/docs > /dev/null && echo "Backend OK ✅" || echo "Backend FAIL ❌"
```

**✅ Tiêu chí pass:** Tất cả bảng tồn tại, số bản ghi khớp với trước sự cố, backend healthy.

---

### Bảng kết quả đo thời gian thực tế

#### Đợt 1 — 01/12/2026 (CRM-63)

- **Ngày diễn tập:** `01/12/2026`
- **Môi trường:** Docker Compose 4 container chính (`postgres:16-alpine`, `operaton/operaton:latest`, FastAPI, React Nginx)

| Chỉ số | Mục tiêu | Kết quả thực tế | Pass/Fail |
|--------|----------|-----------------|-----------|
| Thời gian backup (`backup_db.sh`) | < 10 phút | `1s` (file `44,499 bytes`, verify `pg_restore --list` & SHA256 OK) | **PASS** ✅ |
| Thời gian restore DB (`restore_db.sh --latest --yes`) | < 4 giờ (`14,400s`) | `2s` (RTO thực tế) | **PASS** ✅ |
| **RTO tổng cộng** | **< 4 giờ (`14,400s`)** | **`2s`** | **PASS** ✅ |
| Toàn vẹn dữ liệu | 100% bảng & bản ghi | 13 bảng khôi phục nguyên vẹn (`pg_restore` exit 0) | **PASS** ✅ |

#### Đợt 2 — 05/12/2026 (CRM-80: PowerShell + Bash + Deletion Ledger Replay)

- **Ngày diễn tập:** `05/12/2026` (`17:06–17:07 UTC` / `06/12/2026 00:06–00:07 UTC+7`)
- **Môi trường:** Docker Desktop (`songnhat-db` `postgres:16-alpine` healthy, stack 5 container CRM-81)
- **Kịch bản kiểm chứng:**
  1. **PowerShell (`backup_db.ps1` + `restore_db.ps1 -Latest -Yes`):** Tạo dữ liệu trước backup (`DR-KP-KEEP-002`, `DR-KP-REVOKE-001`, `DR-TK-DELETE-001`) → Backup → Sau backup thêm `DR-KP-POST-003` và 3 bản ghi `deletion_ledgers` (`WITHDRAW` cho `DR-KP-REVOKE-001`, `DELETE_REQUEST` cho `DR-TK-DELETE-001` và `DR-KP-POST-003`) → Giả lập sự cố `DROP TABLE knowledge_passages CASCADE` → Restore bằng `.\scripts\restore_db.ps1 -Latest -Yes`.
  2. **Git Bash (`backup_db.sh` + `restore_db.sh --latest --yes`):** Tạo dữ liệu trước backup (`DR-SH-KP-KEEP-002`, `DR-SH-KP-DEL-001`, `DR-SH-KP-WD-003`) → Backup → Sau backup thêm `DR-SH-KP-POST-004` và 3 bản ghi `deletion_ledgers` (`DELETE_REQUEST`, `WITHDRAW`, `TOMBSTONE`) → `DROP TABLE knowledge_passages CASCADE` → Restore bằng `./scripts/restore_db.sh --latest --yes`.
  3. **Mất trắng DB gốc (`-LedgerFile` fallback):** `DROP TABLE deletion_ledgers, knowledge_passages, tickets CASCADE` → Restore bằng `.\scripts\restore_db.ps1 -Latest -Yes -LedgerFile ...`.

| Chỉ số | Mục tiêu | Kết quả thực tế | Pass/Fail |
|--------|----------|-----------------|-----------|
| Backup PowerShell (`backup_db.ps1`) | < 24h (RPO) | `0s` (`48,346 bytes`, SHA256 + `pg_restore --list` + `.ledger.csv` OK) | **PASS** ✅ |
| Restore PowerShell (`restore_db.ps1 -Latest -Yes`) | RTO < 4h (`14,400s`) | `1s` (`SYNCED=3 \| REPLAYED=3 \| AFFECTED_TARGETS=2`, 14 bảng healthy) | **PASS** ✅ |
| Backup Bash (`backup_db.sh`) | < 24h (RPO) | `2s` (`48,191 bytes`, SHA256 + `pg_restore --list` + `.ledger.csv` OK) | **PASS** ✅ |
| Restore Bash (`restore_db.sh --latest --yes`) | RTO < 4h (`14,400s`) | `3s` (`SYNCED=3 \| REPLAYED=3 \| AFFECTED_TARGETS=2`, 14 bảng healthy) | **PASS** ✅ |
| Khôi phục khi DB gốc mất trắng (`-LedgerFile`) | RTO < 4h (`14,400s`) | `0s` (`SYNCED=3 \| REPLAYED=3 \| AFFECTED_TARGETS=2`, 14 bảng healthy) | **PASS** ✅ |
| Chống "sống lại" bản ghi đã thu hồi/xóa | 0 bản ghi rò rỉ | `DR-KP-REVOKE-001` & `DR-SH-KP-WD-003` (`is_approved=f, status=withdrawn`); `DR-TK-DELETE-001` & `DR-SH-KP-DEL-001` (`COUNT=0`); bản ghi hợp lệ `KEEP-002` còn nguyên (`is_approved=t`) | **PASS** ✅ |

**Log thực tế — Windows PowerShell (`restore_db.ps1 -Latest -Yes`):**

```text
[2026-12-05T17:06:38Z] SongNhat Copilot — PostgreSQL Restore (PowerShell)
[2026-12-05T17:06:38Z] DB: songnhat_copilot
[2026-12-05T17:06:38Z] File: C:\Project\support-resolution-ai\backups\songnhat_copilot_20261205_170637.dump (48346 bytes)
[2026-12-05T17:06:38Z] ✅ Checksum OK (afa3d4116af69d5b601c4da6183703015e0c50dad1cf48583bb371246dcb0faa)
[2026-12-05T17:06:39Z] ✅ pg_restore --list OK
[2026-12-05T17:06:39Z] ✅ Đã xuất 3 bản ghi từ deletion_ledgers hiện hành ra file tạm.
[2026-12-05T17:06:39Z] Chế độ: docker exec + docker cp → container 'songnhat-db'
[2026-12-05T17:06:40Z] ✅ Deletion Ledger Replay hoàn tất: SYNCED=3 | REPLAYED=3 | AFFECTED_TARGETS=2 (knowledge=1, tickets=1, customer_links=0, case_events=0)
[2026-12-05T17:06:40Z] ✅ Restore HOÀN TẤT | Thời gian phục hồi: 1s | RTO target: < 4 giờ (14400s) ✓
[2026-12-05T17:06:40Z] tables=14 | users=0 | knowledge_passages=2 | tickets=0 | deletion_ledgers=3
```

**Log thực tế — Git Bash (`restore_db.sh --latest --yes`):**

```text
[2026-12-05T17:06:56Z] SongNhat Copilot — PostgreSQL Restore
[2026-12-05T17:06:56Z] DB: songnhat_copilot
[2026-12-05T17:06:56Z] File: ./backups/songnhat_copilot_20261205_170653.dump (48191 bytes)
[2026-12-05T17:06:56Z] ✅ Checksum OK (d414a0613d83cbd0f68f54758e61bcbc36651c5f78313eb95aea08956b45c336)
[2026-12-05T17:06:56Z] ✅ pg_restore --list OK
[2026-12-05T17:06:57Z] ✅ Đã xuất 3 bản ghi từ deletion_ledgers hiện hành ra file tạm.
[2026-12-05T17:06:57Z] Chế độ: docker exec → container 'songnhat-db'
[2026-12-05T17:06:59Z] ✅ Deletion Ledger Replay hoàn tất: SYNCED=3 | REPLAYED=3 | AFFECTED_TARGETS=2 (knowledge=2, tickets=0, customer_links=0, case_events=0)
[2026-12-05T17:07:00Z] ✅ Restore HOÀN TẤT | Thời gian phục hồi: 3s | RTO target: < 4 giờ (14400s) ✓
[2026-12-05T17:07:00Z] tables=14 | users=0 | knowledge_passages=2 | tickets=0 | deletion_ledgers=3
```

**Log thực tế — Mất trắng DB gốc (`restore_db.ps1 -Latest -Yes -LedgerFile`):**

```text
[2026-12-05T17:07:12Z] ⚠️  Bảng deletion_ledgers chưa tồn tại trên DB hiện hành (DB trống hoặc mất trắng) — dùng file ledger dự phòng nếu có.
[2026-12-05T17:07:13Z] ✅ Deletion Ledger Replay hoàn tất: SYNCED=3 | REPLAYED=3 | AFFECTED_TARGETS=2 (knowledge=2, tickets=0, customer_links=0, case_events=0)
[2026-12-05T17:07:13Z] ✅ Restore HOÀN TẤT | Thời gian phục hồi: 0s | RTO target: < 4 giờ (14400s) ✓
[2026-12-05T17:07:13Z] tables=14 | users=0 | knowledge_passages=2 | tickets=0 | deletion_ledgers=3
```

> [!NOTE]
> **Lưu ý khi chạy trên Windows:** Có thể chạy trực tiếp `.\scripts\backup_db.ps1` và `.\scripts\restore_db.ps1` bằng Windows PowerShell, hoặc dùng Git Bash (`C:\Program Files\Git\bin\bash.exe`) để chạy `scripts/backup_db.sh` và `scripts/restore_db.sh` (lệnh `bash` mặc định của Windows có thể trỏ vào WSL chưa cài distro).
> Điền kết quả thực tế sau mỗi lần diễn tập định kỳ và lưu lại vào thư mục `docs/ops/drill-results/`.

---

## 4. Quy trình Thu hồi & Xóa Dữ liệu với `deletion_ledgers` (SLA ≤ 5 phút)

### 4.1 Cơ chế hoạt động

```mermaid
sequenceDiagram
    participant Admin
    participant API as POST /api/v1/deletion-ledger
    participant Service as deletion_ledger_service
    participant Revocation as revocation_repository
    participant DB as PostgreSQL

    Admin->>API: Gửi yêu cầu thu hồi (entity_id, action, reason)
    API->>Service: request_deletion(...)
    Service->>DB: INSERT deletion_ledgers (status=PENDING)
    Service->>Revocation: revoke_source(entity_id, reason)
    Note over Revocation: Lập tức chặn nguồn<br/>khỏi retrieval & export
    Service->>DB: UPDATE invalidated_at = NOW(), status = COMPLETED
    Service->>API: Trả về entry với sla_met=True
    API->>Admin: 201 Created — invalidation hoàn tất
```

### 4.2 Kiểm tra SLA

Hệ thống tự động kiểm tra `invalidated_at <= sla_deadline_at` (sla_deadline_at = requested_at + 5 phút):

```sql
-- Truy vấn báo cáo SLA compliance
SELECT
    id,
    entity_type,
    entity_id,
    action,
    status,
    requested_at,
    sla_deadline_at,
    invalidated_at,
    CASE
        WHEN invalidated_at IS NULL THEN 'PENDING'
        WHEN invalidated_at <= sla_deadline_at THEN 'SLA_MET ✅'
        ELSE 'SLA_BREACH ❌'
    END AS sla_result,
    EXTRACT(EPOCH FROM (invalidated_at - requested_at)) AS elapsed_seconds
FROM deletion_ledgers
ORDER BY requested_at DESC
LIMIT 50;
```

### 4.3 Hướng dẫn tạo yêu cầu thu hồi (API)

```bash
# Lấy JWT token (ADMIN/MANAGER)
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@example.com", "password": "Admin@123"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Tạo yêu cầu thu hồi tài liệu
curl -s -X POST http://localhost:8000/api/v1/deletion-ledger \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "entity_type": "KNOWLEDGE_PASSAGE",
    "entity_id": "<passage-uuid>",
    "action": "WITHDRAW",
    "reason": "Tài liệu chứa thông tin không còn chính xác sau cập nhật firmware v3.1.",
    "audit_metadata": {"ticket": "CRM-99", "approved_by": "manager@songnhat.vn"}
  }'

# Kết quả mong đợi:
# {
#   "id": "...",
#   "status": "COMPLETED",
#   "invalidated_at": "...",
#   "sla_met": true,
#   "message": "Yêu cầu thu hồi đã được ghi nhận và invalidation hoàn tất (SLA đạt)."
# }
```

### 4.4 Tra cứu Sổ cái

```bash
# Liệt kê tất cả yêu cầu (chưa hoàn tất)
curl -s "http://localhost:8000/api/v1/deletion-ledger?status=PENDING" \
  -H "Authorization: Bearer ${TOKEN}"

# Liệt kê theo entity type
curl -s "http://localhost:8000/api/v1/deletion-ledger?entity_type=KNOWLEDGE_PASSAGE&limit=20" \
  -H "Authorization: Bearer ${TOKEN}"
```

---

## 5. Danh sách file liên quan (CRM-63 / CRM-80)

| File | Mô tả |
|------|-------|
| `docker-compose.yml` | Cấu hình 5 service container production (CRM-81) + volume độc lập + network |
| `docs/database/schema.sql` | Schema đầy đủ bao gồm `deletion_ledgers` |
| `backend/migrations/001_initial_schema.sql` | Migration cơ sở bao gồm `deletion_ledgers` |
| `backend/migrations/005_deletion_ledgers.sql` | Migration riêng cho `deletion_ledgers` |
| `backend/migrations/runner.py` | Tự động chạy migration 005 khi startup |
| `backend/models.py` | ORM model `DeletionLedger` |
| `backend/app/services/deletion_ledger_service.py` | Service xử lý thu hồi & invalidation |
| `backend/app/api/v1/deletion_ledger.py` | REST API endpoints (ADMIN/MANAGER only) |
| `scripts/backup_db.sh` | Script backup PostgreSQL Bash (pg_dump + SHA256 + snapshot ledger) |
| `scripts/restore_db.sh` | Script restore PostgreSQL Bash (pg_restore + Deletion Ledger Replay + health check) |
| `scripts/backup_db.ps1` | Script backup PostgreSQL Windows PowerShell (docker cp an toàn binary + SHA256 + snapshot ledger) |
| `scripts/restore_db.ps1` | Script restore PostgreSQL Windows PowerShell (docker cp + Deletion Ledger Replay + health check) |
| `scripts/replay_deletion_ledger.sql` | Logic SQL idempotent phát lại `deletion_ledgers` sau restore |
| `backend/tests/test_crm80_backup_restore_replay.py` | Unit tests cho 4 script (`.sh`, `.ps1`) và Deletion Ledger Replay |
| `docs/ops/disaster-recovery-drill.md` | Tài liệu này |

---

## 6. Bằng chứng diễn tập CRM-124 (OPS 04) — 2026-12-15 (UTC)

> Nhánh `CRM-124-DB-DR-Nạp-Dữ-liệu-Nghiệp-vụ-Mẫu-Đầy-đủ-Diễn-tập-Backup-Restore-Ledger-Replay-OPS-04`. Diễn tập trên dữ liệu nghiệp vụ mẫu đầy đủ (`docs/database/seed_songnhat_demo.sql`), phục hồi sang CSDL kiểm chứng `songnhat_verify` (cùng container `songnhat-copilot-production-db-1`).

### 6.1 Mốc thời gian (UTC)

| Mốc | Thời điểm | Ghi chú |
|-----|-----------|---------|
| Reset sạch + seed lần 1 & 2 | 2026-12-15 17:22Z | `docker compose down -v && up -d`, schema từ `schema.sql` |
| Backup toàn phần | 2026-12-15T17:23:16Z → 17:23:17Z | 1 giây (wall-clock 2 giây) |
| Sự kiện sau backup (thu hồi nguồn + xóa ticket) | 2026-12-15T17:23:45Z | sau mốc backup 29 giây |
| Bắt đầu restore + replay | 2026-12-15T17:24:05Z | `restore_db.ps1 -Latest -Yes -PostgresDb songnhat_verify` |
| Kết thúc restore + replay | 2026-12-15T17:24:08Z | wall-clock 3,1 giây |

| Chỉ số | Mục tiêu | Thực tế | Kết quả |
|--------|----------|---------|---------|
| **RTO** | < 4 giờ (14400s) | 3,1 giây (restore + replay + health check) | ✅ PASS |
| **RPO** | ≤ 24 giờ | Sự kiện mới nhất mất nếu chỉ dùng dump: 29 giây sau backup; được khôi phục lại bằng ledger snapshot ngoài DB | ✅ PASS |

### 6.2 Câu lệnh đã chạy

```bash
# 1. Reset sạch & nạp seed 2 lần (idempotent)
docker compose down -v && docker compose up -d
docker cp docs/database/seed_songnhat_demo.sql songnhat-copilot-production-db-1:/tmp/seed.sql
docker exec -e PGCLIENTENCODING=UTF8 songnhat-copilot-production-db-1 psql -v ON_ERROR_STOP=1 -q -U songnhat -d songnhat_copilot -f /tmp/seed.sql   # chạy 2 lần
```

```powershell
# 2. Backup toàn phần
.\scripts\backup_db.ps1
#   -> backups/songnhat_copilot_20261215_172316.dump (92.511 bytes)
#   -> backups/songnhat_copilot_20261215_172316.dump.sha256
#   -> backups/songnhat_copilot_20261215_172316.ledger.csv

# 3. Sự kiện sau backup (SQL: thu hồi nguồn + yêu cầu xóa) rồi xuất lại snapshot ledger ngoài DB
docker exec songnhat-copilot-production-db-1 psql -v ON_ERROR_STOP=1 -U songnhat -d songnhat_copilot -f /tmp/pb.sql
docker exec songnhat-copilot-production-db-1 psql -U songnhat -d songnhat_copilot -c "\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO '/tmp/ledger_new.csv' WITH (FORMAT csv, HEADER true)"
docker cp songnhat-copilot-production-db-1:/tmp/ledger_new.csv backups/songnhat_copilot_20261215_172316.ledger.csv

# 4. Phục hồi sang CSDL kiểm chứng + replay (restore_db.ps1 tự chạy scripts/replay_deletion_ledger.sql)
docker exec songnhat-copilot-production-db-1 psql -U songnhat -d postgres -c "CREATE DATABASE songnhat_verify"
.\scripts\restore_db.ps1 -Latest -Yes -PostgresDb songnhat_verify
```

### 6.3 Sự kiện phát sinh SAU backup

| Sự kiện | Chi tiết | Thực thi |
|---------|----------|----------|
| (a) Thu hồi nguồn tri thức | `knowledge_passages.id = 392f84b7-f7c6-5541-a9a6-62a63877b59b` (SD700-UM-V3, mục 8.3, trang 118) | ghi `revoked_entities` (`source`), `is_approved = FALSE`, `approved_at = NULL`, `metadata.status = withdrawn`, vô hiệu hóa gói duyệt đang trích dẫn (REV 07) |
| (b) Yêu cầu xóa hợp lệ | `deletion_ledgers`: `entity_type = TICKET`, `entity_id = TK-20261215-E10`, `action = DELETE_REQUEST` | xóa `case_events` và `tickets` (cascade `copilot_packages`) |
| (a') Ledger thu hồi nguồn | `deletion_ledgers`: `KNOWLEDGE_PASSAGE` / `392f84b7-…` / `WITHDRAW` | cả 2 dòng ledger được xuất ra `.ledger.csv` (snapshot ngoài DB), đúng tên song hành `<dump>.ledger.csv` mà `restore_db.ps1` tự phát hiện |

Bản dump chỉ chứa trạng thái trước các sự kiện này (ticket `TK-20261215-E10` còn tồn tại, passage `392f84b7-…` còn `is_approved = TRUE`).

### 6.4 Đối chiếu `row-count` từng bảng

| Bảng | Sau seed 1 | Sau seed 2 (trước backup) | CSDL gốc sau sự kiện | CSDL kiểm chứng sau restore + replay | Khớp |
|------|-----------:|-------------------------:|---------------------:|-------------------------------------:|:----:|
| `ai_package_usage_meters` | 0 | 0 | 0 | 0 | ✅ |
| `ai_usage_meters` | 1 | 1 | 1 | 1 | ✅ |
| `audit_logs` | 58 | 58 | 58 | 58 | ✅ |
| `case_events` | 38 | 38 | 36 | 36 | ✅ |
| `categories` | 3 | 3 | 3 | 3 | ✅ |
| `copilot_packages` | 19 | 19 | 18 | 18 | ✅ |
| `customer_product_links` | 22 | 22 | 22 | 22 | ✅ |
| `deletion_ledgers` | 0 | 0 | 2 | 2 | ✅ |
| `import_quarantine` | 0 | 0 | 0 | 0 | ✅ |
| `knowledge_passages` | 38 | 38 | 38 | 38 | ✅ |
| `products` | 2 | 2 | 2 | 2 | ✅ |
| `revoked_entities` | 0 | 0 | 1 | 1 | ✅ |
| `revoked_tokens` | 0 | 0 | 0 | 0 | ✅ |
| `run_ingestion_batches` | 4 | 4 | 4 | 4 | ✅ |
| `system_controls` | 1 | 1 | 1 | 1 | ✅ |
| `ticket_notes` | 0 | 0 | 0 | 0 | ✅ |
| `tickets` | 19 | 19 | 18 | 18 | ✅ |
| `users` | 0 | 0 | 0 | 0 | ✅ |

Ghi chú: `knowledge_passages` = 34 đã duyệt + 4 `superseded`/`withdrawn` (sau thu hồi: 33 đã duyệt + 5 `withdrawn`/`superseded`); `tickets` giảm 19 → 18 và `copilot_packages` 19 → 18 (cascade), `case_events` 38 → 36 do yêu cầu xóa.

### 6.5 Bằng chứng SQL: replay `deletion_ledgers` / `revoked_entities` thành công

Log `restore_db.ps1`: `Deletion Ledger Replay: SYNCED=2 | REPLAYED=2 | AFFECTED_TARGETS=4 (knowledge=1, tickets=1, customer_links=0, case_events=2)`.

Truy vấn trực tiếp trên `songnhat_verify` (trước khi mở truy cập):

```sql
SELECT id, is_approved, metadata->>'status' FROM knowledge_passages WHERE id = '392f84b7-f7c6-5541-a9a6-62a63877b59b';
-- 392f84b7-... | false | withdrawn            (KHÔNG bị hồi sinh từ dump cũ)
SELECT target_type, target_id FROM revoked_entities;
-- source | 392f84b7-f7c6-5541-a9a6-62a63877b59b
SELECT entity_type, entity_id, action, status FROM deletion_ledgers ORDER BY id;
-- KNOWLEDGE_PASSAGE | 392f84b7-... | WITHDRAW       | COMPLETED
-- TICKET            | TK-20261215-E10 | DELETE_REQUEST | COMPLETED
SELECT count(*) FROM tickets WHERE ticket_number = 'TK-20261215-E10';   -- 0
SELECT count(*) FROM case_events WHERE case_key = 'TK-20261215-E10';    -- 0
```

Điều chỉnh script: `scripts/replay_deletion_ledger.sql` bổ sung bước ghi lại các dòng ledger `WITHDRAW`/`DELETE_REQUEST`/`TOMBSTONE` của `DOCUMENT`/`KNOWLEDGE_PASSAGE` vào `revoked_entities` (`ON CONFLICT (target_type, target_id) DO NOTHING`), vì `.dump` cũ không chứa bản ghi thu hồi này. Các assertion của `test_crm80_backup_restore_replay.py` được giữ nguyên.

---

*Tài liệu này được cập nhật trong Sprint CRM-80 (task cha CRM-72) trên nền CRM-63 — SongNhat Copilot.*
