# Hướng dẫn Vận hành & Kịch bản Diễn tập Phục hồi Thảm họa

> **Dự án:** SongNhat Copilot  
> **Phiên bản:** CRM-63 / WP-06 & Infra  
> **Cập nhật:** 2026-11-29  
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
| **RPO** (Recovery Point Objective) | < 24 giờ | Cron backup hàng ngày lúc 02:00 UTC |
| **RTO** (Recovery Time Objective) | < 4 giờ | Script `restore_db.sh` tự động |
| **SLA Invalidation** | ≤ 5 phút | `deletion_ledgers` + revocation ngay lập tức |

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

```bash
# Backup ngay lập tức
./scripts/backup_db.sh

# Kết quả: backups/songnhat_copilot_YYYYMMDD_HHMMSS.dump
#          backups/songnhat_copilot_YYYYMMDD_HHMMSS.dump.sha256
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

### 2.4 Quy trình phục hồi

```bash
# Phục hồi từ file cụ thể (có xác nhận tương tác)
./scripts/restore_db.sh backups/songnhat_copilot_20261129_020000.dump

# Phục hồi từ bản backup mới nhất (không tương tác — dùng cho automation)
./scripts/restore_db.sh --latest --yes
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

- **Ngày diễn tập:** `01/12/2026`
- **Môi trường:** Docker Compose 4 container chính (`postgres:16-alpine`, `operaton/operaton:latest`, FastAPI, React Nginx)

| Chỉ số | Mục tiêu | Kết quả thực tế | Pass/Fail |
|--------|----------|-----------------|-----------|
| Thời gian backup (`backup_db.sh`) | < 10 phút | `1s` (file `44,499 bytes`, verify `pg_restore --list` & SHA256 OK) | **PASS** ✅ |
| Thời gian restore DB (`restore_db.sh --latest --yes`) | < 4 giờ (`14,400s`) | `2s` (RTO thực tế) | **PASS** ✅ |
| **RTO tổng cộng** | **< 4 giờ (`14,400s`)** | **`2s`** | **PASS** ✅ |
| Toàn vẹn dữ liệu | 100% bảng & bản ghi | 13 bảng khôi phục nguyên vẹn (`pg_restore` exit 0) | **PASS** ✅ |

> [!NOTE]
> **Lưu ý khi chạy trên Windows:** Sử dụng Git Bash (`C:\Program Files\Git\bin\bash.exe`) để chạy `scripts/backup_db.sh` và `scripts/restore_db.sh` nếu WSL chưa cài đặt distro Linux (lệnh `bash` mặc định của Windows có thể trỏ vào WSL).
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

## 5. Danh sách file liên quan (CRM-63)

| File | Mô tả |
|------|-------|
| `docker-compose.yml` | Cấu hình 4 container + volume độc lập + network |
| `docs/database/schema.sql` | Schema đầy đủ bao gồm `deletion_ledgers` |
| `backend/migrations/001_initial_schema.sql` | Migration cơ sở bao gồm `deletion_ledgers` |
| `backend/migrations/005_deletion_ledgers.sql` | Migration riêng cho `deletion_ledgers` |
| `backend/migrations/runner.py` | Tự động chạy migration 005 khi startup |
| `backend/models.py` | ORM model `DeletionLedger` |
| `backend/app/services/deletion_ledger_service.py` | Service xử lý thu hồi & invalidation |
| `backend/app/api/v1/deletion_ledger.py` | REST API endpoints (ADMIN/MANAGER only) |
| `scripts/backup_db.sh` | Script backup PostgreSQL (pg_dump + checksum) |
| `scripts/restore_db.sh` | Script restore PostgreSQL (pg_restore + health check) |
| `docs/ops/disaster-recovery-drill.md` | Tài liệu này |

---

*Tài liệu này được tạo như một phần của Sprint CRM-63 (WP-06 & Infra) — SongNhat Copilot.*
