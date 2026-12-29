# Runbook triển khai và vận hành SongNhat Support Resolution Copilot

**Build chốt** [`256932e982932eebb5688999cf13d9786d5fa0d9`](https://github.com/thanhhai375/support-resolution-ai/commit/256932e982932eebb5688999cf13d9786d5fa0d9) · `develop-from-main`

**DEL 04 · OPS 04/08 · SEC 08** · [Dựng thử local](../../README.md#chay-thu) · [Chuyển PostgreSQL 16 lên 17](#pg-migration) · [Ngắt AI](#sec08) · [Checklist bàn giao](#checklist) · [Kết quả diễn tập](#drill).

## 1. Kiến trúc triển khai

Phân biệt [Compose cơ sở](../../docker-compose.yml) và [cấu hình production bổ sung](../../docker-compose.prod.yml). Luôn truyền cả hai file theo thứ tự này khi vận hành production. Năm container gồm bốn dịch vụ thường trực và một job khởi tạo.

| Service | Chức năng | Cổng host cơ sở | Cổng host production | Điều kiện |
| --- | --- | --- | --- | --- |
| `db` | PostgreSQL 17 | Không công bố | Không công bố | `pg_isready` thành công |
| `db-init` | Chạy [schema.sql](../database/schema.sql) | Không | Không | Thoát mã 0 |
| `camunda` | Operaton, [ticket-triage.bpmn](../../camunda/ticket-triage.bpmn) | 8088 | Không công bố | `/engine-rest/engine` |
| `backend` | FastAPI/Uvicorn, hai worker | 8000 | Không công bố | `/docs` |
| `frontend` | Nginx phục vụ React và chuyển `/api/` đến backend | 80 | `127.0.0.1:8080` theo mẫu | `/` |

Volume bền vững gồm `pgdata`, `camunda_data` và `backend_data`. Overlay production đặt tên volume cố định. Đổi riêng tên project không tách các volume ấy. DB gắn thêm `./backups:/backups`. Quản lý quyền đọc bản sao lưu độc lập với quyền người dùng ứng dụng.

## 2. Điều kiện trước triển khai

- Kiểm tra `docker compose version`, dùng Compose v2 hỗ trợ `!override` và `--wait`. Xác minh mã ứng dụng, digest image, release được duyệt và tên volume. Nếu có dữ liệu cũ, [kiểm tra major PostgreSQL](#pg-migration) trước khi dựng.
- Chuẩn bị DNS, reverse proxy TLS, firewall, danh tính, lưu trữ backup ngoài host, giám sát và người chịu trách nhiệm rollback. [Sổ xử lý](../governance/ai-compliance-and-processing-register.md) phải được duyệt trước dữ liệu thật.
- [Backend](../../backend/app/repositories/user_repository.py) có tài khoản thử mặc định. Trước khi mở truy cập thật, xác minh đã loại bỏ hoặc khóa các tài khoản demo trên mọi worker, đổi thông tin bootstrap và kiểm tra lại sau restart. Nếu chưa đáp ứng, chỉ dùng dữ liệu thử và cô lập mạng.

## 3. Chuẩn bị cấu hình production

Sử dụng [`.env.production.example`](../../.env.production.example) ở thư mục gốc làm mẫu. Cấp `.env.production` từ kho bí mật, giới hạn quyền đọc và thay toàn bộ giá trị mẫu. Nếu lưu ngoài repository, thay đường dẫn sau `--env-file` trong tất cả lệnh. Không đưa tệp cấu hình thật, nội dung token hay kết quả render chứa secret vào Git hoặc log.

| Nhóm | Giá trị cần kiểm tra |
| --- | --- |
| CSDL | `POSTGRES_IMAGE=postgres:17` cho DB mới và db-init, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`. Dùng mật khẩu tương thích với URL kết nối được ghép trong Compose |
| Workflow | `OPERATON_IMAGE` theo digest đã duyệt. Kiểm tra BPMN sau khi khởi động |
| Danh tính | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `SEED_ADMIN_EMAIL` và `SEED_ADMIN_PASSWORD` theo môi trường |
| HTTP | `CORS_ORIGINS` là danh sách JSON origin HTTPS đã duyệt. `FRONTEND_PORT` mặc định trong mẫu là 8080 |
| AI | Cả hai file Compose đều chuyển `GEMINI_API_KEY` và `GEMINI_MODEL` vào backend. Mẫu để trống khóa, model mặc định `gemini-2.5-flash`. Chỉ cấp khóa sau khi duyệt tuyến, giới hạn và chi phí. Xác minh bằng telemetry của ca thử, không in khóa |

Kiểm tra cú pháp mà không in giá trị bí mật.

```sh
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml config --quiet
```

### 3.1. Python trên Windows khi chạy QA ngoài Docker

Dùng Python 3.11 tại thư mục gốc. Môi trường này chỉ phục vụ script và kiểm thử cục bộ. Docker đã cài dependencies trong image.

```powershell
py -3.11 -m venv .\venv
.\venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
.\venv\Scripts\python.exe .\scripts\verify_exit_export.py --help
```

## 4. Khởi động production

Chạy tại thư mục gốc sau khi hoàn thành các bước trên. Với volume đã chuyển major, phải dùng cả file ánh xạ đích theo mục 13.1.1.

```sh
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml up -d --build --wait
```

## 5. Kiểm tra sức khỏe và giám sát

```sh
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps -a
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml logs --tail=100 db-init backend camunda
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml exec -T backend python -c "import urllib.request as u; print(u.urlopen('http://camunda:8080/engine-rest/engine',timeout=5).status)"
curl -fsS http://127.0.0.1:8080/ -o /dev/null
```

Lệnh curl dùng Bash và cổng mẫu. Xác minh tiếp qua HTTPS thật, đăng nhập bằng tài khoản thử được duyệt, mở Dashboard và kiểm tra `GET /api/v1/dashboard/summary` qua Nginx. Đối chiếu PostgreSQL bằng dữ liệu kiểm tra đã biết. Nếu backend báo chuyển sang SQLite, dừng mở truy cập và rà kết nối hoặc migration. Kiểm tra schema, đặc biệt các cột đo độ trễ và chi phí của migration 011/012.

Theo dõi restart, trạng thái không khỏe, 5xx, độ trễ và HOLD, job Operaton, dung lượng, tuổi bản sao lưu, hạn mức và chi phí. Cấu hình cảnh báo bên ngoài Compose. Phân biệt thời gian truy xuất, sinh và đầu cuối như [đo OPS 02](../handover/executive-proposal-and-handover-pack.md#ops02).

## 6. Vận hành thường ngày

Dùng lệnh mục 4 sau khi cập nhật bản phát hành. Để áp cấu hình mới cho backend, tạo lại container trong cửa sổ bảo trì.

```sh
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml up -d --no-deps --force-recreate backend
```

Dùng `docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml stop` khi cần dừng cả hệ thống. Giữ volume và bản sao lưu. Kiểm tra lại mục 5 sau khi khởi động.

## 7. Backup, restore và OPS 04

[Quy trình DR](disaster-recovery-drill.md) quy định cách chọn nguồn, đích cô lập, bản dump, checksum và ledger. Lập lịch backup hằng ngày, sao chép ra ngoài host và theo dõi tuổi bản có thể phục hồi. Restore có thể ghi đè DB đích. Đối chiếu schema, dữ liệu, khóa ngoại, quyền, tombstone và phê duyệt bị hủy trước khi cho truy cập.

**Mục tiêu RTO ≤4 giờ hỗ trợ, RPO ≤24 giờ cho dữ liệu workspace local.** CRM-124 đo 3,1 giây cho restore và replay. CRM-125 ghi 2 giây chạy script. Cả hai phép đo đều thiếu thời điểm gián đoạn, mức mất dữ liệu thực và thời điểm mở lại toàn bộ dịch vụ. QA chưa xác nhận RTO/RPO đầu cuối.

## 8. Luân chuyển secret / key

1. Mở change/ticket, xác định owner, thời điểm, rollback và dịch vụ bị ảnh hưởng.
2. Tạo secret mới trong secret manager; không gửi secret qua chat/ticket và không commit `.env.production`.
3. **JWT signing key:** thay `JWT_SECRET_KEY` trong secret manager/`.env.production`, triển khai Backend. Token được ký bằng key cũ có thể không còn xác thực được sau rollout; yêu cầu người dùng đăng nhập lại. Với hai Uvicorn workers, triển khai đồng nhất một key cho mọi worker. Nếu cần zero-downtime multi-key rotation, code hiện tại phải hỗ trợ key ring trước; không giả định có sẵn.
4. **PostgreSQL password:** đổi password role DB theo quy trình DB, cập nhật `POSTGRES_PASSWORD` và `DATABASE_URL` đồng bộ, sau đó tạo lại Backend và xác minh kết nối. Không chỉ đổi `.env.production` mà quên thay password trong PostgreSQL.
5. **Seed admin:** cập nhật mật khẩu qua chức năng quản trị tài khoản được hỗ trợ; cập nhật secret bootstrap nếu quy trình seed còn sử dụng. Không dựa vào việc thay env để đổi password đã hash trong DB.
6. **Gemini/API keys:** khi sử dụng Gemini, đổi khóa tại provider, cập nhật secret và recreate Backend.
7. Smoke test, theo dõi log, xác nhận token/key cũ không còn được chấp nhận theo mục tiêu, ghi nhận người thực hiện và xóa bản secret cũ khỏi nơi lưu trữ được phép.

## 9. Rollback và sự cố

- Nếu image mới lỗi: dừng rollout, giữ nguyên volumes, quay lại image/tag release trước đó và kiểm tra log; không xóa volumes.
- Nếu DB lỗi: không chạy `down -v`; thu thập log, kiểm tra disk/health, thực hiện OPS 04 restore theo phê duyệt.
- Nếu nghi ngờ lộ secret: ưu tiên revoke/rotate theo mục 8, xem xét vô hiệu hóa phiên đăng nhập, giữ audit evidence và theo quy trình incident response.
- Nếu Operaton không healthy: kiểm tra log `camunda`, volume `camunda_data`, phiên bản image và BPMN mount; không xóa volume để “thử lại” khi chưa backup.


## 10. Kiểm soát bàn giao

Dùng [checklist mục 13.4](#checklist) cho từng môi trường. Người vận hành lưu biên bản ngoài Git gồm môi trường, giờ UTC, phiên bản cấu hình, checksum, kết quả, chủ xử lý và người ký. Mục 11–14 bảo toàn bằng chứng từng đợt. Phân biệt kiểm tra cấu hình, diễn tập cô lập và vận hành thật.

## 11. CRM-125 Production overlay validation — 2026-12-17

CRM-125 added a separate `docker-compose.prod.yml` overlay and `.env.production.example`. The actual `.env.production` used for rendering is kept outside the repository at `%USERPROFILE%\songnhat-production\.env.production`. Never commit or disclose its secret values.

### 11.1. Compose configuration validation

The merged Compose configuration was rendered successfully using the external production environment file. This was a configuration-only validation. No Production deployment, container recreation, migration or database mutation was performed.

| Item | Validated result |
|---|---|
| Compose project | `songnhat-copilot-production` |
| PostgreSQL image | `postgres:17` |
| DB-init image | `postgres:17` |
| Operaton image | `operaton/operaton@sha256:5e6fcf15868877232b93a6313cc39c59f499f47c10b774d62c721e6acbe38b32` |
| DB, db-init, Operaton, Backend ports | No published host ports |
| Frontend port | `127.0.0.1:8080` to container port `80` |

The rendered configuration preserved these named volume identities:

- `songnhat-copilot-production_pgdata`
- `songnhat-copilot-production_camunda_data`
- `songnhat-copilot-production_backend_data`

The PostgreSQL image is specified by the mutable `postgres:17` tag. Before a reproducible Production release, approve and record immutable image references for all service images.

### 11.2. Production readiness findings

The inspected `.env.production` contained all required variable names, but the secret-quality checks flagged the PostgreSQL password and seed-admin password as known development defaults and below the tested minimum length. The JWT secret passed only the basic length/default heuristic; this is not a complete secret-management assessment.

Before Production deployment:

1. Generate unique high-entropy PostgreSQL and bootstrap-admin credentials and store them in the approved secret manager.
2. Rotate the PostgreSQL role password in PostgreSQL and update the application environment as one coordinated change. Changing only `.env.production` will break database authentication.
3. Update the seed-admin credential using the supported account-management/bootstrap procedure. Changing an environment variable does not necessarily update an existing user's stored password.
4. Configure `CORS_ORIGINS` with the approved HTTPS frontend origin.
5. Deploy and verify an approved TLS reverse proxy or ingress, certificate management and external access controls.
6. Approve immutable image references and record release image digests.
7. Complete Production database, Backend, Operaton and Frontend smoke tests, backup/restore rehearsal, monitoring and alerting checks.

The production overlay binds the Frontend to loopback. It does not, by itself, provide external HTTPS access.

### 11.3. CRM-125 readiness status

| Area | Status |
|---|---|
| Production Compose rendering | PASS |
| Port exposure in rendered overlay | PASS |
| Named volume identity preservation in rendered overlay | PASS |
| PostgreSQL secret readiness | NOT VERIFIED — development default detected |
| Seed-admin secret readiness | NOT VERIFIED — development default detected |
| JWT secret management and rotation | NOT VERIFIED |
| HTTPS CORS origin | NOT CONFIGURED in inspected environment |
| TLS reverse proxy / external HTTPS | NOT VERIFIED |
| Actual Production deployment | NOT PERFORMED |
| Production smoke tests and acceptance | NOT VERIFIED |
| Timed RTO/RPO exercise | NOT VERIFIED |

Successful `docker compose config` rendering is not evidence that Production has been deployed or accepted. Do not use `docker compose down -v` during routine operations or this verification.


## 12. OPS 08 · Đối chiếu bản xuất CRM-125 ngày 18/12/2026

ADMIN tải `GET /api/v1/admin/exit-export?format=zip` qua cổng ứng dụng. Đối chiếu checksum, nạp bằng [trình kiểm trung lập](../../scripts/verify_exit_export.py) và kiểm tra khóa ngoại SQLite. Đọc [báo cáo xác minh](ops08-exit-export-verification.md) theo đúng môi trường.

| Nguồn | Ca | Tham chiếu | Ánh xạ | Phiên bản | Mục audit xuất ra |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mục 7 · DEMO ban đầu | 19 | 38 | 19 | 1 | 78 |
| Mục 8 · DEMO cập nhật | 19 | 38 | 19 | 1 | 87 |
| **Mục 9 · Production** | **19** | **38** | **19** | **1** | **90** |

Dùng **90 bản ghi audit** cho hồ sơ production. Số mục trong `audit_logs.json` có thể gồm telemetry của gói, do đó không dùng để suy ra số hàng vật lý của PostgreSQL. Bản production đạt kiểm tra liên kết ca và citation, verifier thoát 0, `integrity_check=ok` và `foreign_key_check` không có vi phạm. Khi chuyển giao, đối chiếu riêng tệp đính kèm, danh tính, quyền, thu hồi, cấu hình và dữ liệu workflow theo [exit playbook](exit-playbook.md).

### 12.1. OPS-04 isolated restore rehearsal result — 2026-12-18

The following is a recorded technical rehearsal result, not a replacement for a Production change plan or a Production DR exercise.

### Rehearsal scope

- Source snapshot: `songnhat_copilot` (approved CRM-124 DEMO/sample dataset at backup time).
- Backup: `backups/songnhat_copilot_20261218_001955.dump`.
- SHA-256: `6826df0e81a7615ae69fcf72d7a42668f0a16bc943ea3f11d506b7f2f41a53d6`.
- Companion ledger CSV: `backups/songnhat_copilot_20261218_001955.ledger.csv` (0 rows at snapshot time).
- Restore target: `songnhat_ops04_test` only.
- Synthetic replay input: `backups/ops04-synthetic-test-ledger.csv`.
- The application database `songnhat_copilot` and OPS-08 verification database `songnhat_ops08_verify` were not restore targets.

### Observed outcome

1. Check the backup SHA-256 and inspect the archive with `pg_restore --list`.
2. Restore using `scripts/restore_db.ps1`, explicitly setting `-PostgresDb songnhat_ops04_test` and supplying the synthetic ledger with `-LedgerFile`.
3. Confirm the restore script reports success and the expected replay summary: `SYNCED=1`, `REPLAYED=1`, `AFFECTED_TARGETS=1`.
4. Verify the synthetic passage is withdrawn (`is_approved=false`, approval fields NULL, metadata `revoked=true` and `status=withdrawn`), the ledger is `COMPLETED`, and one corresponding `revoked_entities` row exists.
5. Verify all five restored FK constraints are validated and the five checked table relationships have zero orphan rows.
6. Replay the same CSV a second time without running `pg_restore`; verify ledger count = 1, completed ledger count = 1, target revoked entity count = 1, and withdrawn passage count = 1.

**Recorded result:** PASS for this isolated restore and synthetic `KNOWLEDGE_PASSAGE / WITHDRAW` replay case. The restore script reported 2 seconds; this is not an end-to-end RTO measurement. The database flag `revoked_entities.cache_cleaned=true` was observed, but external cache invalidation was not independently tested.

### Safety requirements

- Never use the Production database as a restore/replay test target.
- Before any restore, verify the exact target database name and obtain the required approval/change window.
- Keep backup archives, ledger CSVs, SQLite evidence and data-bearing exports out of Git.
- Do not use `docker compose down -v` as a cleanup step; it can remove persistent volumes.
- Keep the isolated test database available until evidence retention is approved. Remove it only through a separately approved cleanup action.
- This rehearsal does not establish Production readiness, full-system recovery, formal RTO/RPO compliance, or correctness of every deletion-ledger action type.

For the full evidence record and limitations, see [CRM-99 verification report](./CRM-99-verification-report.md), Section 12.

## 13. DEL-04 final operational review — CRM-125

<a id="pg-migration"></a>
### 13.1. PostgreSQL image and volume compatibility

The root `docker-compose.yml` uses `${POSTGRES_IMAGE:-postgres:17}` for both `db` and `db-init`. The Production overlay `docker-compose.prod.yml` requires `POSTGRES_IMAGE` for both services, and `.env.production.example` sets `POSTGRES_IMAGE=postgres:17`. Set one approved value in the environment file; do not allow `db` and `db-init` to use different PostgreSQL major versions.

Before any PostgreSQL image change, inspect the existing data volume using the currently compatible container/image:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml exec -T db sh -c 'printf "PGDATA major: "; cat "$PGDATA/PG_VERSION"; psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SHOW server_version;"'
```

The authoritative on-disk major version is the `PG_VERSION` file; `SHOW server_version` confirms the running server version.

**Never attach a PG16-initialized `pgdata` volume directly to a PG17 server, or the reverse.** A major-version transition requires an approved `pg_upgrade` or logical dump/restore into a newly initialized target volume. Validate backup checksum, schema, row counts, foreign keys and application smoke tests before cutover. Keep the old volume and backup until explicit retention approval. Do not use `docker compose down -v` as a version-mismatch workaround.


### 13.1.1. PostgreSQL 16 to 17 migration procedure

This procedure describes a major-version migration from PostgreSQL 16 to PostgreSQL 17 using logical dump and restore.

**Important compatibility rule:** Never attach a PostgreSQL 16 data volume directly to a PostgreSQL 17 server. The data directory formats are not interchangeable. Use logical dump/restore or an approved and tested `pg_upgrade` procedure.

Official reference: https://www.postgresql.org/docs/17/upgrading.html

#### Preconditions

- Obtain DBA approval, maintenance window and rollback approval.
- Confirm the source volume `PG_VERSION` and running server version.
- Keep `db` and `db-init` on the same PostgreSQL major version.
- Ensure enough disk space for the backup and new volume.
- Stop all application processes that write to the database.
- Preserve the original PG16 volume and backup. Never use `docker compose down -v` for migration.

#### Step 1 — Identify the source version

Run using the currently compatible PostgreSQL image:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml exec -T db sh -c 'printf "PGDATA major: "; cat "$PGDATA/PG_VERSION"; psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SHOW server_version;"'
```

Record the source version, database name, Compose project and actual volume name.

#### Step 2 — Stop application writes

During the approved maintenance window:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml stop backend frontend
```

Also stop external workers, ingestion processes and scheduled jobs that write to PostgreSQL.

#### Step 3 — Create and verify a logical backup

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/songnhat_pg16_to_pg17.dump'

docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml exec -T db pg_restore --list /tmp/songnhat_pg16_to_pg17.dump

New-Item -ItemType Directory -Force .\backups | Out-Null

docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml cp db:/tmp/songnhat_pg16_to_pg17.dump .\backups\songnhat_pg16_to_pg17.dump

Get-FileHash .\backups\songnhat_pg16_to_pg17.dump -Algorithm SHA256
```

Record the backup checksum, size and timestamp. Store an additional copy in the approved off-host backup location.

`pg_dump` backs up one database, not cluster-wide roles or tablespaces. Review and recreate required custom roles and tablespaces on the target. Review application grants and ownership separately.

A successful `pg_restore --list` confirms archive readability, not successful restoration.

#### Step 4 — Configure a new PG17 volume

Set `POSTGRES_IMAGE=postgres:17` in the protected `.env.production`. Both `db` and `db-init` must use PostgreSQL 17.

Create `docker-compose.pg17-migration.yml`:

```yaml
services:
  db:
    image: postgres:17
  db-init:
    image: postgres:17

volumes:
  pgdata:
    name: songnhat-copilot-production_pgdata_pg17
```

The volume name is an example. Confirm the actual source volume identity and choose a unique target volume name. Never reuse the PG16 volume.

Validate the merged configuration:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml config --quiet
```


#### Step 5 — Start the new target and restore

Start only the new PostgreSQL 17 database:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml up -d db

docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml ps db
```

Wait until the target database reports healthy. The new volume is initialized by the PostgreSQL 17 image. The image initialization also creates the configured `POSTGRES_DB` database.

Before restoring, drop this empty bootstrap database and recreate it from `template0`. This ensures a pristine target database without site-local objects inherited from `template1`:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml exec -T db sh -c 'dropdb --if-exists --maintenance-db=postgres -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb --maintenance-db=postgres --template=template0 -U "$POSTGRES_USER" -O "$POSTGRES_USER" "$POSTGRES_DB"'
```

Copy and restore the verified backup:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml cp .\backups\songnhat_pg16_to_pg17.dump db:/tmp/songnhat_pg16_to_pg17.dump

docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges --exit-on-error /tmp/songnhat_pg16_to_pg17.dump'
```

Do not start Backend if restore exits non-zero. Preserve the original PG16 volume and investigate restore errors before proceeding.

#### Step 6 — Apply schema and validate

The repository `db-init` service executes `docs/database/schema.sql`, which uses re-runnable `CREATE TABLE IF NOT EXISTS` and `ON CONFLICT` statements.

Run it against the restored target and require exit code 0:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml run --rm db-init
```

Verify the data directory and server versions:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml exec -T db sh -c 'test "$(cat "$PGDATA/PG_VERSION")" = "17" && psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SHOW server_version;"'
```

Compare source and target row counts for at least:

- `tickets`
- `knowledge_passages`
- `products`
- `categories`
- `copilot_packages`
- `audit_logs`

Check extensions, indexes, foreign keys, application roles, ownership and grants.

Check for unvalidated foreign keys:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.pg17-migration.yml exec -T db psql -X -v ON_ERROR_STOP=1 -U songnhat -d songnhat_copilot -c "SELECT conrelid::regclass, conname FROM pg_constraint WHERE contype = 'f' AND NOT convalidated;"
```

The query must return no rows. Record validation output and source/target counts.

#### Step 7 — Application acceptance and cutover

Only after database validation passes:

- Start the full stack using the migration override.
- Confirm `db`, `camunda`, `backend` and `frontend` are healthy.
- Confirm `db-init` exits with code 0.
- Run authentication, ticket, knowledge, PDF export and audit logging smoke tests.
- Verify Backend connects to the PG17 target.
- Record image, volume, backup checksum, row counts, test results, timestamp and approver.

Continue including `docker-compose.pg17-migration.yml` in subsequent Compose commands while it supplies the new volume mapping. Alternatively, incorporate the new volume mapping into the approved permanent Production Compose configuration and validate it before removing the override.

#### Rollback

Before application writes are enabled on PG17:

1. Stop the PG17 stack without deleting volumes.
2. Restore the original PG16 image setting.
3. Remove the PG17 migration override.
4. Start the original Compose configuration against the original PG16 volume.
5. Verify server version and application connectivity.

After new writes have been accepted on PG17, the original PG16 volume is stale. Do not simply switch back to it and treat it as current. A post-cutover rollback requires an approved reverse-migration or data-recovery plan.

Retain the original PG16 volume, logical backup, checksum and migration evidence until acceptance and retention approval. Never use `docker compose down -v` as cleanup.


### 13.2. One-command stack startup and acceptance checks

From repository root, with `.env.production` populated from the approved secret manager:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml up -d --build --wait
```

This is the single startup command for the five services. `db-init` is a one-shot job and is expected to finish with exit code `0`; it is not expected to remain `healthy`. The other four long-running services (`db`, `camunda`, `backend`, `frontend`) must report `healthy`.

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps -a
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml logs --tail=150 db db-init camunda backend frontend

$ids = docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps -a -q
docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} {{.State.ExitCode}}' $ids
```

Acceptance: `db`, `camunda`, `backend`, and `frontend` are `running/healthy`; `db-init` is `exited` with exit code `0`. Record the actual command output and timestamp in the deployment evidence. A documented command is not evidence that a fresh runtime check has passed.


<a id="sec08"></a>
### 13.3. SEC-08 AI Generation Kill-Switch procedure

The emergency control is `ai_generation_enabled`. Its API is available under `/api/v1/admin`:

- `GET /api/v1/admin/ai-kill-switch`: MANAGER (knowledge_steward) or ADMIN may inspect status.
- `PATCH /api/v1/admin/ai-kill-switch`: ADMIN only may change state.
- Disabling AI requires a non-empty reason (maximum 2,000 characters); every change creates an `AI_KILL_SWITCH_TOGGLE` audit record.
- If the control row is missing, the status endpoint reports `enabled=false` (fail-closed).

Set `$origin` to the approved HTTPS frontend origin without a trailing slash. Nginx forwards `/api/` to the backend. PowerShell examples below assume `$headers` contains a valid ADMIN bearer token obtained securely; never paste or log the token.

**Emergency disable (ADMIN):**

```powershell
$body = @{
    enabled = $false
    reason = "SEC-08 emergency disable: <incident/change reference>"
} | ConvertTo-Json

$disabled = Invoke-RestMethod -Method Patch `
    -Uri "$origin/api/v1/admin/ai-kill-switch" `
    -Headers $headers -ContentType "application/json" -Body $body

if ($disabled.enabled -ne $false) { throw "Kill-Switch disable was not confirmed" }
```

**Verify status (MANAGER or ADMIN):**

```powershell
$status = Invoke-RestMethod -Method Get `
    -Uri "$origin/api/v1/admin/ai-kill-switch" `
    -Headers $headers
$status | Select-Object control_key, enabled, reason, updated_by, updated_at
if ($status.enabled -ne $false) { throw "AI generation is still enabled" }
```

**Controlled re-enable (ADMIN, after incident owner approval):**

```powershell
$body = @{
    enabled = $true
    reason = "SEC-08 re-enable approved: <incident/change reference>"
} | ConvertTo-Json

$enabled = Invoke-RestMethod -Method Patch `
    -Uri "$origin/api/v1/admin/ai-kill-switch" `
    -Headers $headers -ContentType "application/json" -Body $body

if ($enabled.enabled -ne $true) { throw "Kill-Switch re-enable was not confirmed" }
```

After either transition, verify the returned state, re-read with GET, inspect the corresponding audit record, record actor/time/reason/change reference, and perform an approved smoke test. Do not re-enable automatically when the incident clears; require explicit incident-owner approval. Keep the control enabled only when AI generation is approved for service.

#### SEC-08 automated test evidence — 2026-12-18

Targeted regression tests from the `backend` directory

```powershell
python -m pytest -q tests/test_crm119_ai_kill_switch.py
```
Result: **5 passed, 2 warnings in 7.21s**.

Coverage includes enabled-state behavior, disabled-state reason handling, fail-closed behavior when the control row is missing, database connection failure, and API HOLD response without invoking the AI pipeline.


The regression suite checks application behavior. Section 14 records the live, isolated drill. For containment, verification and controlled recovery see [SEC 07/08](../governance/incident-response-playbook.md#kill-switch).

<a id="checklist"></a>
### 13.4. Checklist bàn giao DEL 04

**Bằng chứng đã có** theo mục 14 và báo cáo đi kèm.

- [x] Khởi động một lệnh trên môi trường cô lập, bốn dịch vụ healthy, `db-init` thoát 0.
- [x] Kiểm tra frontend, backend, DB và Operaton trên hệ thống thử. Đọc, tắt, xác nhận HTTP 503, bật lại và kiểm tra trạng thái sinh AI.
- [x] OPS 08 production ngày 18/12, 5 tập có dữ liệu, gồm 90 mục audit. Verifier và SQLite đạt trong phạm vi bản xuất.
- [x] OPS 04 có checksum, restore cô lập và phát lại ledger thử.

**Điều kiện chờ ký trên môi trường bàn giao**

- [ ] Ghi digest image, phiên bản triển khai đã duyệt, major của DB và volume đích.
- [ ] Xác nhận secret, tài khoản thử, TLS, CORS, kênh provider và smoke test production. Lưu xác nhận của chủ kiểm soát và bằng chứng audit được phép.
- [ ] Đo RTO/RPO đầu cuối, kiểm tra sao lưu ngoài host, quyền sau restore, giám sát và lịch trực.
- [ ] Rà Git và gói bàn giao để loại bí mật, dữ liệu khách và bản xuất. Xác nhận người nhận mã, quyền vận hành, đào tạo và hỗ trợ.

### Latest isolated restore execution — 2026-12-18

A separate execution of `scripts/restore_db.ps1` used container `crm125-ops04-restore-test`, database `songnhat_copilot`, and PostgreSQL role `postgres`. It did not target Production.

- Backup checksum and `pg_restore --list`: PASS.
- Restore script: PASS, exit code 0; reported duration 2 seconds.
- Restored state: 18 tables, 38 knowledge passages, 19 tickets.
- Synthetic ledger replay: `SYNCED=1; REPLAYED=1; AFFECTED_TARGETS=1`.
- Target passage `050b813f-b10e-59d3-a454-4b366c5c7541` (`SD700-UM-V3`) was withdrawn; its ledger status was `COMPLETED`.
- All five restored FK constraints had `convalidated=true`.

This latest execution did not include a separate orphan-row scan or a second replay. The 2-second script duration is not an end-to-end Production RTO measurement. No Production database was restored or modified.

<a id="drill"></a>
## 14. Diễn tập cô lập CRM-125 và kiểm tra CRM-146

### 14.1. Fresh one-command startup verification · CRM-125 · 18/12/2026

A separate Compose project crm125-smoke was started with an isolated environment file and Compose override. It used dedicated volumes, network, and published ports; it did not reuse Production volumes.

Command executed:

    docker compose -p crm125-smoke --env-file .\.env.crm125-smoke -f .\docker-compose.yml -f .\docker-compose.crm125-smoke.yml up -d --build

Result: PASS.

| Service | Result |
|---|---|
| backend | Up, healthy |
| frontend | Up, healthy |
| db | Up, healthy |
| camunda | Up, healthy |
| db-init | Exited (0), expected one-shot initialization |

Published isolated ports: backend 18000, frontend 18080, Camunda 18088. The isolated database used its dedicated named volume. The override did not mount the host backups directory into the test database container.

This verifies a fresh one-command startup in the isolated environment. It does not establish a fresh Production restart test.

### 14.2. SEC-08 isolated Kill-Switch drill · CRM-125 · 18/12/2026

The drill was performed against the isolated backend at http://localhost:18000, not Production.

- Admin authentication: PASS. The access token remained in the local PowerShell session.
- Initial Kill-Switch state: enabled.
- Disable operation: PASS; API returned enabled=false.
- AI analysis request while disabled: HTTP 503, confirming the endpoint was blocked.
- Re-enable operation: PASS; API returned enabled=true.
- Final state check: enabled.

The response body for the blocked request was not captured. A separate audit-log export was not inspected as part of this drill. No Production Kill-Switch state was changed.

### 14.3. Safety boundaries and evidence limitations

- No Production containers were restarted or recreated for this isolated startup test.
- No Production Kill-Switch toggle was performed.
- Test environment credentials and secrets remain local and must not be committed.
- The isolated startup result must not be represented as a Production startup rehearsal.
- The CRM-125 result confirms HTTP 503 blocking, but does not independently verify the response error code or audit-log record.

### 14.4. Đối chiếu CRM-146 ngày 28/12/2026

Bản thử Docker Compose tách biệt dùng PostgreSQL 17, lưu dữ liệu tạm, không gắn volume production, không cấp khóa Gemini. Bốn dịch vụ healthy, `db-init` thoát 0, PostgreSQL có 38 đoạn sau nạp mẫu. Bốn tài khoản đăng nhập qua Chromium và nhận Dashboard Summary HTTP 200. MANAGER chỉ đọc trạng thái AI, ADMIN đổi được. Lần tắt thử trả `enabled=false`, analyze bị chặn với HTTP 503, `AI_EMERGENCY_DISABLED` và `HOLD`. Bật lại trả `enabled=true`. Truy vấn bảng audit trên DB thử đếm được hai sự kiện `AI_KILL_SWITCH_TOGGLE`. Đợt này không thay đổi dịch vụ production.
