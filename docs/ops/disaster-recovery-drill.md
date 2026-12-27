# Diễn tập phục hồi thảm họa và phát lại sổ xóa

**Build chốt** [`256932e982932eebb5688999cf13d9786d5fa0d9`](https://github.com/thanhhai375/support-resolution-ai/commit/256932e982932eebb5688999cf13d9786d5fa0d9) · `develop-from-main`

**OPS 04 · DEL 04** · Dùng [runbook vận hành](deployment-and-operations-runbook.md) cùng [ma trận QA](../qa/release_gate_g3_g4_matrix.md). **Trạng thái đầu cuối chưa xác minh**. Các lần diễn tập trước xác nhận khôi phục DB và phát lại ledger trong phạm vi từng bài thử.

## 1. Hệ thống cần khôi phục

[Compose gốc](../../docker-compose.yml) định nghĩa **5 container**. Cấu hình production dùng thêm [overlay](../../docker-compose.prod.yml). Đọc tên thật bằng `docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps -a`. Tên trong log cũ như `songnhat-db`, `songnhat-camunda`, `songnhat-backend`, `songnhat-frontend` thuộc các đợt trước. Dùng service và ID đã xác minh khi chạy lệnh.

| Service | Dữ liệu hoặc cấu hình | Điều kiện để mở lại |
| --- | --- | --- |
| `db` | PostgreSQL 17, `pgdata`, dump và sổ xóa ngoài DB | Đúng major, `pg_isready`, đối soát hàng, khóa ngoại và quyền |
| `db-init` | PostgreSQL 17 cùng image, [schema](../database/schema.sql) | Job chạy một lần, `Exited (0)` |
| `camunda` | Operaton, `camunda_data` và [BPMN](../../camunda/ticket-triage.bpmn) | Engine healthy, định tuyến và hàng đợi được kiểm tra |
| `backend` | FastAPI, `backend_data`, cấu hình và bí mật được cấp lại | Healthy, kết nối đúng PostgreSQL và kiểm soát đầu ra hoạt động |
| `frontend` | Nginx, React và cấu hình proxy | Healthy, truy cập được qua địa chỉ đã duyệt |

Dùng [`.env.production.example`](../../.env.production.example) làm mẫu cho `.env.production` và cấp bí mật qua kênh an toàn. Với DB mới, đặt `POSTGRES_IMAGE=postgres:17`. Với dữ liệu cũ, kiểm tra `PG_VERSION` và dùng [quy trình chuyển major](deployment-and-operations-runbook.md#pg-migration) khi cần. Bản dump PostgreSQL không bao gồm H2 của Operaton, tệp runtime, bí mật, image hoặc cấu hình hạ tầng. Sao lưu và xác minh riêng từng phần.

## 2. Chính sách sao lưu và cách đo

| Chỉ số | Mục tiêu | Cách ghi nhận |
| --- | --- | --- |
| RTO | ≤4 giờ hỗ trợ | Tính thời gian trong khung hỗ trợ từ gián đoạn đến khi dịch vụ được phép mở lại và người dùng thực hiện được tác vụ kiểm chứng. Ghi cả thời gian thực trôi qua |
| RPO | ≤24 giờ cho dữ liệu local | So thời điểm sự cố với mốc dữ liệu nhất quán gần nhất thực sự khôi phục được. Đối chiếu giao dịch thiếu và sự kiện sau backup |
| Thời gian script | Báo riêng theo công cụ | Ghi bắt đầu, kết thúc, mã thoát, thời gian restore và replay. Thời gian chạy backup không đo lượng dữ liệu có thể mất |

Đặt lịch sao lưu ít nhất hằng ngày bằng cron hoặc Task Scheduler, có dự phòng cho lần chạy lỗi. Xác định rõ múi giờ, kiểm tra lần thành công gần nhất và cảnh báo trước khi vượt RPO. Bảo vệ, mã hóa và lưu ngoài host các tệp `.dump`, `.dump.sha256` và `.ledger.csv`, ghi thời điểm cắt dữ liệu và lịch lưu. Đồng bộ sổ thu hồi phát sinh **sau** backup tới nơi độc lập trước khi mở lại.

## 3. Quy trình diễn tập

### Bước 1 — Chỉ định nguồn và đích

Ghi mã diễn tập, người cho phép, người đo độc lập, giờ bắt đầu giả định và mức dữ liệu được phép dùng. Dựng PostgreSQL 17 trên máy hoặc mạng thử với volume mới và DB đích trống đã tạo sẵn. Đối chiếu cả tên container, volume, host, user và tên DB. Không dùng volume production làm đích. Overlay production đặt tên volume cố định nên chỉ đổi tên project chưa đủ để cách ly.

### Bước 2 — Tạo và kiểm tra backup

Từ thư mục gốc, dùng tài khoản được cấp quyền. Ví dụ PowerShell dưới đây lấy ID từ cấu hình nguồn mặc định. Nếu dùng file chuyển major hoặc project khác, truyền đúng bộ file của nguồn. Điều chỉnh user và DB cho khớp, lưu kết quả đối chiếu trước khi thử.

```powershell
$sourceId = docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps -q db
if ($LASTEXITCODE -ne 0 -or -not $sourceId) { throw "Không xác định được DB nguồn" }
docker inspect --format '{{.Name}} {{.Config.Image}}' $sourceId
.\scripts\backup_db.ps1 -PostgresContainer $sourceId -PostgresUser songnhat -PostgresDb songnhat_copilot
```

Trên Bash, cấp `POSTGRES_CONTAINER`, `POSTGRES_USER` và `POSTGRES_DB` tương ứng rồi chạy `bash scripts/backup_db.sh`. Đối chiếu SHA-256 theo tên file trong thư mục backup, kiểm tra `pg_restore --list` và số dòng sổ xóa. Nếu thiếu hoặc sai checksum, chưa có bản ledger cần thiết hay archive không đọc được, giữ hệ thống cô lập và chọn bản hợp lệ.

### Bước 3 — Tạo mốc kiểm chứng

Trên tập thử, ghi trước số hàng, liên kết và ít nhất một nguồn đối chứng giữ nguyên. Sau mốc backup, ghi nhận một thu hồi và một yêu cầu xóa hợp lệ. Xuất sổ cập nhật độc lập với bản dump. Mô phỏng mất nguồn bằng cách chỉ cấp bản sao và sổ cho đội phục hồi. Không cần xóa bảng hoặc dừng dịch vụ thật.

### Bước 4 — Khôi phục trong môi trường cô lập

Ví dụ dùng container thử `songnhat-dr-db` và DB trống `songnhat_verify`. Thay đường dẫn bằng bộ hiện vật đã đối soát. Script có thể ngắt phiên và ghi đè DB đích. Kiểm tra đích trên màn hình trước khi xác nhận. Nếu container không tồn tại, dừng để tránh tự chọn kết nối khác.

```powershell
$target = 'songnhat-dr-db'
docker inspect --format '{{.Name}} {{.Config.Image}} {{json .Mounts}}' $target
if ($LASTEXITCODE -ne 0 -or (docker inspect -f '{{.Id}}' $target) -eq $sourceId) { throw "Kiểm tra lại DB đích" }
.\scripts\restore_db.ps1 -PostgresContainer $target -PostgresUser songnhat -PostgresDb songnhat_verify -BackupFile .\backups\DR.dump -LedgerFile .\backups\DR.ledger.csv
```

Với [restore_db.sh](../../scripts/restore_db.sh), đặt rõ container, user và DB **đích cô lập**, xác minh tên dump và ledger trước khi thực thi. Kiểm tra mã thoát và đối chiếu `SYNCED`, `REPLAYED`, `AFFECTED_TARGETS` trong [logic replay](../../scripts/replay_deletion_ledger.sql) với các sự kiện thực tế. Không suy ra thành công chỉ từ số giây.

### Bước 5 — Xác minh và ký mở lại

1. Đối chiếu schema, tổng hàng, khóa ngoại và liên kết mồ côi. Xác nhận bản ghi giữ lại còn nguyên, nguồn thu hồi không thể dùng, ticket đã xóa và bản ghi phụ thuộc không xuất hiện lại.
2. Áp lại quyền hiện hành và tombstone, vô hiệu phiên và phê duyệt không còn hợp lệ. Thử truy cập liên kết cũ và xuất gói phụ thuộc. Nếu nguồn quyền chưa sẵn sàng, tiếp tục chặn đầu ra.
3. Phục hồi riêng dữ liệu workflow và runtime, cấp lại cấu hình. Chạy [kiểm tra năm dịch vụ](deployment-and-operations-runbook.md) trên đích đã cách ly. Kiểm tra đăng nhập, xem nguồn, chuyển cấp và duyệt/xuất bằng ca thử hợp lệ.
4. Ghi giờ cho phép mở lại, thời điểm phục hồi dữ liệu thực tế, RTO, RPO và ngoại lệ. Chủ hệ thống, bảo mật và QA xác nhận trước mở. Nếu thất bại, cô lập, giữ chứng cứ và chuyển sang [quy trình sự cố](../governance/incident-response-playbook.md).

### Kết quả lịch sử CRM-63, CRM-80 và CRM-125

Các lần chạy cũ dùng phiên bản DB của từng đợt. Mốc trong log là thời lượng công cụ. Chưa có phép đo RTO/RPO đầu cuối và biên bản nghiệm thu độc lập.

| Đợt | Phạm vi đã xác minh | Thời gian ghi nhận |
| --- | --- | --- |
| CRM-63 · 01/12/2026 · PostgreSQL 16 | Kiểm danh mục archive và checksum, khôi phục 13 bảng | Backup 1 giây, restore 2 giây |
| CRM-80 · 05/12/2026 UTC · PostgreSQL 16 | 14 bảng, 3 sự kiện replay, 2 đích chịu tác động. Kiểm tra bản ghi giữ lại và bản đã thu hồi/xóa | PowerShell restore 1 giây, Bash 3 giây. Khi dùng ledger dự phòng, script báo 0 giây theo độ phân giải công cụ |
| [CRM-125 · 18/12/2026](deployment-and-operations-runbook.md#checklist) | DB cô lập, 18 bảng, 38 đoạn, 19 ticket, một sự kiện WITHDRAW và 5 ràng buộc khóa ngoại hợp lệ | Script restore báo 2 giây |

<details>
<summary>Trích log CRM-80 trên máy thử, chỉ giữ số liệu kỹ thuật</summary>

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
[2026-12-05T17:06:40Z] ✅ Restore HOÀN TẤT | Thời gian phục hồi: 1s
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
[2026-12-05T17:07:00Z] ✅ Restore HOÀN TẤT | Thời gian phục hồi: 3s
[2026-12-05T17:07:00Z] tables=14 | users=0 | knowledge_passages=2 | tickets=0 | deletion_ledgers=3
```

**Log thực tế — Mất trắng DB gốc (`restore_db.ps1 -Latest -Yes -LedgerFile`):**

```text
[2026-12-05T17:07:12Z] ⚠️  Bảng deletion_ledgers chưa tồn tại trên DB hiện hành (DB trống hoặc mất trắng) — dùng file ledger dự phòng nếu có.
[2026-12-05T17:07:13Z] ✅ Deletion Ledger Replay hoàn tất: SYNCED=3 | REPLAYED=3 | AFFECTED_TARGETS=2 (knowledge=2, tickets=0, customer_links=0, case_events=0)
[2026-12-05T17:07:13Z] ✅ Restore HOÀN TẤT | Thời gian phục hồi: 0s
[2026-12-05T17:07:13Z] tables=14 | users=0 | knowledge_passages=2 | tickets=0 | deletion_ledgers=3
```
</details>

## 4. Thu hồi, xóa dữ liệu và kiểm tra sổ

Khi hệ thống chấp nhận thu hồi, phải chặn ngay đầu ra mới và đang xử lý. **Dọn cache trong 5 phút** là phép kiểm riêng của SEC 04 và OPS 05. Mốc `invalidated_at` trong `deletion_ledgers` giúp rà tình trạng xử lý yêu cầu. Cần kiểm tra thêm cache, API và liên kết cũ.

MANAGER hoặc ADMIN có quyền dùng [API sổ xóa](../../backend/app/api/v1/deletion_ledger.py) qua origin HTTPS đã duyệt. Tạo yêu cầu bằng `POST /api/v1/deletion-ledger` với `entity_type`, `entity_id`, `action` và `reason`. Lưu ID và trạng thái, đối chiếu bằng `GET /api/v1/deletion-ledger?status=PENDING` và kiểm tra nguồn đã rút. Không gửi bí mật trong lý do hay biên bản.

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

## 5. Tệp vận hành và kiểm thử

- [Backup PowerShell](../../scripts/backup_db.ps1) · [Backup Bash](../../scripts/backup_db.sh) · [Restore PowerShell](../../scripts/restore_db.ps1) · [Restore Bash](../../scripts/restore_db.sh)
- [Xử lý ledger](../../backend/app/services/deletion_ledger_service.py) · [Phát lại ledger](../../scripts/replay_deletion_ledger.sql) · [Kiểm thử CRM-80](../../backend/tests/test_crm80_backup_restore_replay.py) · [Báo cáo CRM-99](CRM-99-verification-report.md)

## 6. Bằng chứng diễn tập CRM-124 (OPS 04) — 2026-12-15 (UTC)

> Diễn tập trên dữ liệu nghiệp vụ mẫu đầy đủ (`docs/database/seed_songnhat_demo.sql`), phục hồi sang CSDL kiểm chứng `songnhat_verify` (cùng container `songnhat-copilot-production-db-1`).

### 6.1 Mốc thời gian (UTC)

| Mốc | Thời điểm | Ghi chú |
|-----|-----------|---------|
| Reset sạch + seed lần 1 & 2 | 2026-12-15 17:22Z | DB thử mới, schema từ `schema.sql` |
| Backup toàn phần | 2026-12-15T17:23:16Z → 17:23:17Z | 1 giây (wall-clock 2 giây) |
| Sự kiện sau backup (thu hồi nguồn + xóa ticket) | 2026-12-15T17:23:45Z | 29 giây từ khi bắt đầu backup |
| Bắt đầu restore + replay | 2026-12-15T17:24:05Z | `restore_db.ps1 -Latest -Yes -PostgresDb songnhat_verify` |
| Kết thúc restore + replay | 2026-12-15T17:24:08Z | wall-clock 3,1 giây |


| Phép kiểm | Kết quả | Giới hạn |
| --- | --- | --- |
| Restore, replay và kiểm tra DB | Hoàn tất trong 3,1 giây theo thời gian thực | Thiếu mốc dịch vụ sẵn sàng cho người dùng để đo RTO |
| Thu hồi và xóa sau mốc dump | Hai sự kiện được phát lại từ snapshot ledger ngoài DB | Khoảng 29 giây là mốc tạo sự kiện thử. Chưa đo RPO toàn workspace |

### 6.2 Hiện vật của lần chạy

Bản `songnhat_copilot_20261215_172316.dump` có kích thước 92.511 byte, kèm `.dump.sha256` và `.ledger.csv` cùng tiền tố. Đội diễn tập cập nhật bản ledger sau hai sự kiện và phục hồi vào DB kiểm chứng. Các số đếm dưới đây chỉ áp dụng cho bộ dữ liệu CRM-124.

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
