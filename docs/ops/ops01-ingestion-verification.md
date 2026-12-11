# OPS 01 — Ingestion Verification Report (1.000 Dòng Thay Đổi & 4 Tình Huống DAT 02 / OPS 01 / VN 03)

- **Subtask:** CRM-98 (`[DB] Chuẩn hóa CSV Mẫu & Kiểm chứng Nạp 1.000 Dòng - OPS 01`)
- **Yêu cầu tham chiếu:** SongNhat RFP — DAT 01, DAT 02, DAT 03, DAT 04, OPS 01, VN 03
- **Thời điểm thực thi (UTC):** `2026-12-11T10:39:38Z` (`run_id`: `OPS01-20261211103938`)
- **Script kiểm chứng:** [`scripts/verify_ops01_ingestion.py`](../../scripts/verify_ops01_ingestion.py)
- **Kết quả tổng thể:** **PASS**

---

## 1. Môi trường kiểm chứng thực tế

Stack Docker Compose chạy đầy đủ 5 container từ cơ sở dữ liệu PostgreSQL 16 trống (`docker compose down -v && docker compose up -d --build`):

| Service | Container | Trạng thái | Ghi chú |
|---|---|---|---|
| `db` | `songnhat-copilot-production-db-1` | `Up (healthy)` | `PostgreSQL 16.15 on x86_64-pc-linux-musl` (không dùng SQLite) |
| `db-init` | `songnhat-copilot-production-db-init-1` | `Exited (0)` | Khởi tạo đủ 15 bảng từ `docs/database/schema.sql` |
| `camunda` | `songnhat-copilot-production-camunda-1` | `Up (healthy)` | `operaton/operaton:latest`, cổng `8088` |
| `backend` | `songnhat-copilot-production-backend-1` | `Up (healthy)` | FastAPI + Uvicorn (`--workers 2`), cổng `8000` |
| `frontend` | `songnhat-copilot-production-frontend-1` | `Up (healthy)` | Nginx + React build, cổng `80` |

---

## 2. Cấu trúc 3 bộ CSV mẫu UTF-8 chuẩn hóa (`backend/app/ingestion/sample_data/`)

Tất cả 3 tệp mẫu được mã hóa UTF-8 chuẩn tiếng Việt, phủ đủ 2 dòng sản phẩm (`MOTORS`, `DRIVES`), 3 nhóm yêu cầu (`DOCUMENT_REQUEST`, `SERVICE_PROGRESS`, `TECHNICAL_ESCALATION`), có cặp tài liệu cũ bị thay thế (`supersession`) và các dòng lỗi định dạng / vượt quá 8.000 ký tự để kiểm chứng cơ chế quarantine:

| Tệp CSV mẫu | Số cột | Tổng dòng | Hợp lệ (`accepted`) | Cách ly (`quarantined`) | Điểm kiểm chứng nổi bật |
|---|---:|---:|---:|---:|---|
| [`cases_and_events.csv`](../../backend/app/ingestion/sample_data/cases_and_events.csv) | 14 | 15 | 12 | 3 | Đủ `MOTORS`/`DRIVES`, 3 nhóm yêu cầu; cách ly `EVT-009` (sai role), `EVT-014` (sai `access_label` + ISO timestamp), `EVT-015` (vượt 8.000 ký tự) |
| [`customer_product_links.csv`](../../backend/app/ingestion/sample_data/customer_product_links.csv) | 15 | 12 | 10 | 2 | Đủ `approved`, `pending_review`, `conflicted`, `rejected`; cách ly `LNK-BAD-001` (`auto_inference` tự gắn `approved` — vi phạm DAT 03), `LNK-BAD-002` (sai `product_code` + `confidence_score > 1.0`) |
| [`curated_knowledge_passages.csv`](../../backend/app/ingestion/sample_data/curated_knowledge_passages.csv) | 20 | 14 | 11 | 3 | Đủ `MOTORS`/`DRIVES`, 3 nhóm yêu cầu, 2 cặp `superseded -> current` (`PKG-KP-005 -> PKG-KP-006`, `PKG-KP-007 -> PKG-KP-008`); cách ly `PKG-KP-BAD` (thiếu trường bắt buộc), `PKG-KP-SUP-BAD` (`superseded` thiếu `supersession_link`), `PKG-KP-8001` (vượt 8.000 ký tự) |

> Ràng buộc độ dài tối đa `MAX_INGESTION_TEXT_CHARS = 8000` được áp dụng tại `CaseEventRow.original_text` và `KnowledgePassageRow.passage_content` trong [`backend/app/ingestion/schemas.py`](../../backend/app/ingestion/schemas.py), đồng bộ với ngưỡng `MAX_PASSAGE_CHARS = 8000` của Copilot Engine.

---

## 3. Lệnh thực thi kiểm chứng

```powershell
# 1. Khởi tạo stack sạch từ PostgreSQL 16 trống
docker compose down -v
docker compose up -d --build

# 2. Chạy script kiểm chứng 4 tình huống OPS 01 (tự tạo CSV tạm trong TemporaryDirectory và tự dọn sau khi chạy)
$env:PYTHONIOENCODING = "utf-8"
python scripts/verify_ops01_ingestion.py
```

Script thực hiện đăng nhập `POST /api/auth/login` để lấy Bearer JWT token hợp lệ, gọi trực tiếp `POST /api/v1/ingestion/upload` và `POST /api/v1/ingestion/tombstone` trên `http://localhost:8000`, sau đó truy vấn trực tiếp PostgreSQL (`docker compose exec -T db psql`) để đối soát số bản ghi thực tế.

---

## 4. Kết quả đối soát 4 tình huống bắt buộc OPS 01

### Tình huống (a): Nạp 1.000 dòng thay đổi (SLA < 30 phút)

- **Tổng số dòng gửi lên:** **1.000 dòng** (UTF-8 tiếng Việt, `record_version = 2`, phân bổ trên cả 3 schema)
- **Tổng thời gian xử lý thực tế:** **`0.4518 giây`** (đạt yêu cầu `< 1.800 giây` / 30 phút)
- **Trạng thái đối soát (`reconciliation_ok`):** **`true`** trên toàn bộ 3 lô (`accepted + quarantined == expected`)

| Tệp nguồn | Batch ID | Expected | Accepted | Quarantined | Thời gian (s) | Bản ghi thực tế trong PostgreSQL | Đối soát |
|---|---|---:|---:|---:|---:|---|---|
| `cases_and_events.csv` | `OPS01-20261211103938-A-cases_and_events` | 400 | 390 | 10 | 0.1545 | `case_events`: **390** | PASS |
| `customer_product_links.csv` | `OPS01-20261211103938-A-customer_product_links` | 300 | 295 | 5 | 0.1489 | `customer_product_links`: **295** | PASS |
| `curated_knowledge_passages.csv` | `OPS01-20261211103938-A-curated_knowledge_passages` | 300 | 295 | 5 | 0.1484 | `knowledge_passages`: **295** | PASS |
| **Tổng cộng** | **3 batch (`run_ingestion_batches`: 3)** | **1.000** | **980** | **20** | **0.4518** | `import_quarantine`: **20** | **PASS** |

### Tình huống (b): Chạy lại lô trùng lặp (Idempotency)

- Gửi lại nguyên vẹn toàn bộ 3 tệp (1.000 dòng, cùng `batch_id` và `record_version = 2`).
- **Tổng thời gian chạy lại:** **`1.3924 giây`**, tất cả 3 lô trả `reconciliation_ok = true`.
- **Đối soát số bản ghi PostgreSQL trước và sau khi chạy lại:**

| Bảng PostgreSQL | Trước khi chạy lại | Sau khi chạy lại | Chênh lệch (bản ghi trùng) | Kết quả |
|---|---:|---:|---:|---|
| `case_events` | 390 | 390 | **0** | PASS |
| `customer_product_links` | 295 | 295 | **0** | PASS |
| `knowledge_passages` | 295 | 295 | **0** | PASS |
| `import_quarantine` | 20 | 20 | **0** | PASS |
| `run_ingestion_batches` | 3 | 3 | **0** | PASS |

### Tình huống (c): Gửi lô trễ (`older version` — `record_version = 1` < `2`)

- Gửi 30 dòng trễ (10 dòng mỗi bảng) mang khóa trùng với dữ liệu `record_version = 2` hiện có nhưng `record_version = 1` và nội dung cố tình ghi đè (`STALE_OVERWRITE_ATTEMPT_V1`).
- **Tổng thời gian xử lý:** **`1.0083 giây`**.
- Nhờ cơ chế đồng bộ phiên bản từ PostgreSQL (`fetch_existing_versions` trong `db_writer.py`) kết hợp điều kiện `WHERE record_version < EXCLUDED.record_version` trên cả 3 bảng, kiểm soát hoạt động nhất quán ngay cả khi backend chạy đa worker (`--workers 2`).

| Tệp nguồn | Tổng gửi | Accepted | Quarantined (`STALE_VERSION`) | Số dòng bị ghi đè trong DB | Kết quả |
|---|---:|---:|---:|---:|---|
| `cases_and_events.csv` | 10 | 0 | 10 | **0** | PASS |
| `customer_product_links.csv` | 10 | 0 | 10 | **0** | PASS |
| `curated_knowledge_passages.csv` | 10 | 0 | 10 | **0** | PASS |
| **Tổng cộng** | **30** | **0** | **30** (`import_quarantine`: 30) | **0** | **PASS** |

### Tình huống (d): Dòng `tombstone` (xóa / vô hiệu hóa logic & đối soát DAT 02)

- Gửi 3 yêu cầu `POST /api/v1/ingestion/tombstone` có `reason`, `authorized_by = admin@example.com`, `batch_id` cho 3 bản ghi đại diện thuộc 3 bảng.
- **Tổng thời gian xử lý:** **`1.2241 giây`**.

| Tệp nguồn | `source_key` | API `deactivated_rows` | Trạng thái xác minh thực tế trong PostgreSQL | Audit `import_quarantine` & `run_ingestion_batches` | Kết quả |
|---|---|---:|---|---|---|
| `cases_and_events.csv` | `OPS01-20261211103938-EVT-0001` | 1 | Đã xóa khỏi `case_events` (`COUNT(*) = 0`) | `is_tombstone = TRUE`, `quarantine_reason = 'TOMBSTONE'`, batch `import_type = 'tombstone'` (`reconciliation_ok = TRUE`) | PASS |
| `customer_product_links.csv` | `OPS01-20261211103938-LNK-0001` | 1 | `link_status = 'rejected'` (vô hiệu hóa logic) | `is_tombstone = TRUE`, `quarantine_reason = 'TOMBSTONE'`, batch `import_type = 'tombstone'` (`reconciliation_ok = TRUE`) | PASS |
| `curated_knowledge_passages.csv` | `OPS01-20261211103938-PKG-0001` | 1 | `is_approved = false`, `approved_at = NULL`, `effective_status = 'withdrawn'`, `is_tombstoned = true` | `is_tombstone = TRUE`, `quarantine_reason = 'TOMBSTONE'`, batch `import_type = 'tombstone'` (`reconciliation_ok = TRUE`) | PASS |

---

## 5. Kết luận nghiệm thu OPS 01

- Cả **4/4 tình huống bắt buộc** của Annex D — OPS 01 (nạp 1.000 dòng < 30 phút, chạy lại lô trùng lặp idempotent, từ chối/cách ly lô trễ `STALE_VERSION`, xử lý `tombstone` kèm vô hiệu hóa logic và đối soát) đều đạt **PASS** trên môi trường **PostgreSQL 16** thực tế.
- Không có tệp CSV tạm nào từ quá trình benchmark bị để lại trong repository.
