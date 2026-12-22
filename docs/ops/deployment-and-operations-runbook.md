# Deployment & Operations Runbook — Production

- **Phạm vi:** Docker Compose Production (PostgreSQL, db-init, Operaton/Camunda, FastAPI Backend, React/Nginx Frontend).
- **Liên quan:** DEL 04, OPS 04 (Backup/Restore), OPS 08 (Exit Export).
- **Compose file thực tế:** repository root `docker-compose.yml`.

## 1. Kiến trúc triển khai

Compose định nghĩa năm service/container:

| Service | Vai trò | Cổng host mặc định | Health/ready condition |
|---|---|---:|---|
| `db` | PostgreSQL 17, lưu dữ liệu trong volume `pgdata` | Không publish | `pg_isready` |
| `db-init` | Khởi tạo schema từ `docs/database/schema.sql` | Không publish | Chạy hoàn tất, exit code `0` |
| `camunda` | Operaton, tương thích Camunda 7 REST/BPMN, dùng H2 | 8088 | `/engine-rest/engine` |
| `backend` | FastAPI/Uvicorn | 8000 | HTTP `/docs` |
| `frontend` | React/Vite build + Nginx SPA/API proxy | 80 | HTTP `/` |

Persistent volumes: `pgdata`, `camunda_data`, `backend_data`. PostgreSQL backup mount: `./backups:/backups` (các script OPS 04 hiện tạo artifact trên host trong `./backups`).

## 2. Yêu cầu trước triển khai

- Docker Engine/Desktop hỗ trợ Docker Compose v2; xác nhận `docker compose version`.
- Git checkout đúng release/tag đã được phê duyệt; không deploy trực tiếp từ branch phát triển.
- DNS/TLS/reverse proxy và firewall do hạ tầng quản lý. Không public PostgreSQL; giới hạn Operaton 8088 và Backend 8000 theo chính sách mạng. Thông thường chỉ expose HTTPS frontend/reverse proxy ra người dùng.
- Có nơi lưu backup off-host, quyền truy cập secrets manager và người chịu trách nhiệm rollback.
- Không dùng dữ liệu mặc định hoặc secret ví dụ trong Production.

## 3. Chuẩn bị `.env`

Tạo `.env` tại **repository root** (cùng cấp `docker-compose.yml`), không phải chỉ trong `backend/`:

```bash
cp backend/.env.example .env
```

Điền tối thiểu các giá trị sau; dùng secret manager/password generator. Không commit `.env`:

```dotenv
POSTGRES_USER=songnhat
POSTGRES_PASSWORD=<unique-long-random-database-password>
POSTGRES_DB=songnhat_copilot

JWT_SECRET_KEY=<unique-high-entropy-signing-secret>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60

SEED_ADMIN_EMAIL=<controlled-admin-mailbox>
SEED_ADMIN_PASSWORD=<unique-one-time-bootstrap-password>

BACKEND_PORT=8000
FRONTEND_PORT=80
CAMUNDA_PORT=8088
CORS_ORIGINS=["https://copilot.example.com"]
# Optional, only if Gemini-backed functionality is enabled
GEMINI_API_KEY=<secret>
GEMINI_MODEL=gemini-2.5-flash
```

Ghi chú cấu hình từ source hiện tại:

- Compose injects `POSTGRES_*`, `DATABASE_URL`, `JWT_*`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `SEED_ADMIN_*`, `CAMUNDA_URL`, `CORS_ORIGINS` vào Backend.
- `CAMUNDA_URL` là URL nội bộ `http://camunda:8080`; không đổi thành localhost bên trong container.
- `POSTGRES_PORT` không cần publish DB port trong Production; Backend kết nối `db:5432` trên private Compose network.
- Compose hiện sử dụng image `operaton/operaton:latest`. Đây là tag có thể thay đổi theo thời gian, không phù hợp để bảo đảm triển khai Production tái lập. Trước Production, cần pin một version cụ thể đã kiểm chứng trong `docker-compose.yml` hoặc cấu hình biến image thực sự được Compose sử dụng.
- PostgreSQL hiện sử dụng `${POSTGRES_IMAGE:-postgres:17}`. Nếu cần pin phiên bản, khai báo `POSTGRES_IMAGE` rõ ràng trong môi trường triển khai và ghi nhận version thực tế.
- Source Compose hiện tại **chưa chuyển tiếp** `GEMINI_API_KEY`/`GEMINI_MODEL` vào container Backend. Nếu bật Gemini, bổ sung mapping hai biến đó vào `services.backend.environment` trước triển khai; nếu không, không khai báo rằng Gemini đã được cấu hình chỉ vì biến có trong `.env`.
- Backend Settings có fallback dev secret và seed credentials. Không để các giá trị mặc định (`dev-only-secret-change-me`, `songnhat_dev`, `Admin@123`) tồn tại ở Production.
- Đổi mật khẩu seed admin ngay sau bootstrap theo quy trình quản trị tài khoản. `SEED_ADMIN_PASSWORD` không phải cơ chế luân chuyển định kỳ JWT secret.

Validate env/Compose trước khi tạo container:

```bash
docker compose --env-file .env config --quiet
docker compose --env-file .env config
```

Kiểm tra output render không làm lộ secrets trong ticket/log. Không paste output đầy đủ lên hệ thống công khai.

## 3.1. Chuẩn bị Python Virtual Environment dùng chung (Windows)

Phần này áp dụng khi phát triển, kiểm thử hoặc chạy các Python scripts trực tiếp trên máy Windows.

Tạo duy nhất một Python virtual environment tên `venv` tại **repository root**, cùng cấp với `backend/`, `frontend/`, `scripts/`, `docs/` và `.env`.

Cấu trúc sau khi tạo:

```text
support-resolution-ai/
├── venv/
├── backend/
├── frontend/
├── scripts/
├── docs/
├── evidence/
├── docker-compose.yml
└── .env
```

**Yêu cầu:**

- Python 3.11.
- Python Launcher (`py`).
- Repository đã được checkout đầy đủ.

Mở PowerShell tại thư mục gốc repository và chạy:

```powershell
# 1. Kiểm tra Python 3.11
py -3.11 --version

if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 is required"
}

# 2. Kiểm tra Backend requirements
if (-not (Test-Path ".\backend\requirements.txt")) {
    throw "Missing backend\requirements.txt"
}

# 3. Tạo môi trường ảo dùng chung nếu chưa tồn tại
$venvPython = ".\venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating shared project virtual environment..."

    py -3.11 -m venv .\venv

    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create virtual environment"
    }
}

# 4. Nâng cấp pip
& $venvPython -m pip install --upgrade pip

if ($LASTEXITCODE -ne 0) {
    throw "Failed to upgrade pip"
}

# 5. Cài đặt Backend Python dependencies
& $venvPython -m pip install -r .\backend\requirements.txt

if ($LASTEXITCODE -ne 0) {
    throw "Failed to install Backend dependencies"
}

Write-Host "Shared Python virtual environment is ready." -ForegroundColor Green
```

**Kích hoạt môi trường:**

```powershell
.\venv\Scripts\Activate.ps1
```

Nếu PowerShell chặn việc chạy activation script, có thể gọi Python trực tiếp:

```powershell
.\venv\Scripts\python.exe --version
```

**Chạy Backend trực tiếp trên Windows:**

```powershell
Push-Location .\backend

try {
    ..\venv\Scripts\python.exe -m uvicorn app.main:app `
        --reload `
        --host 127.0.0.1 `
        --port 8000
}
finally {
    Pop-Location
}
```

Truy cập:

- Backend API: `http://localhost:8000`
- API documentation: `http://localhost:8000/docs`

**Sử dụng môi trường chung cho Python scripts:**

Tại repository root:

```powershell
.\venv\Scripts\python.exe .\scripts\verify_exit_export.py --help
```

Các Python scripts khác cũng có thể sử dụng cùng interpreter:

```powershell
.\venv\Scripts\python.exe .\path\to\script.py
```

**Quản lý dependencies:**

- Cài dependencies Backend từ `backend/requirements.txt`.
- Nếu QA tools hoặc scripts có requirements riêng, cài bổ sung vào cùng `venv` theo requirements tương ứng.
- Khi requirements thay đổi, chạy lại lệnh cài đặt dependencies phù hợp.
- Không cài dependencies vào Python global.
- Không tạo thêm môi trường ảo trong `backend/`.

**Lưu ý về Production:**

`venv` chỉ phục vụ môi trường Python trên máy phát triển/kiểm thử. Production Docker Compose sử dụng dependencies đã được cài trong Backend Docker image. Không cần tạo hoặc kích hoạt `venv` trên máy Production khi triển khai bằng Docker.

## 4. Triển khai mới / dựng lại Production

Từ repository root, sau khi `.env` đã được chuẩn bị:

```bash
docker compose --env-file .env -f docker-compose.yml up -d --build
```

Đây là lệnh khởi động một bước cho cả stack. Compose tự chờ PostgreSQL healthy, chạy `db-init`, chờ Operaton healthy, khởi động Backend rồi Frontend. Lệnh không thay thế chuẩn bị secret, DNS/TLS, backup hoặc kiểm tra nghiệm thu sau deploy.

Kiểm tra ngay sau deploy:

```bash
docker compose --env-file .env ps
docker compose --env-file .env logs --tail=200 db db-init camunda backend frontend
curl -fsS http://localhost:8000/ >/dev/null
curl -fsS http://localhost:8088/engine-rest/engine
curl -fsS http://localhost:80/ >/dev/null
```

Kỳ vọng: `db`, `camunda`, `backend`, `frontend` ở trạng thái healthy; `db-init` exit code `0` (Exited). Backend root trả JSON thông báo đang chạy. Frontend trả HTTP thành công. Operaton REST trả danh sách engine.

## 5. Healthcheck, log và giám sát

```bash
# Trạng thái + health
docker compose --env-file .env ps

docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' \
  $(docker compose --env-file .env ps -q)

# Log theo service / theo dõi realtime
docker compose --env-file .env logs --since=30m db
docker compose --env-file .env logs --since=30m db-init
docker compose --env-file .env logs --since=30m camunda
docker compose --env-file .env logs --since=30m backend
docker compose --env-file .env logs --since=30m frontend
docker compose --env-file .env logs -f --tail=100
```

Theo dõi tối thiểu: container restart count, unhealthy status, DB readiness/storage, Backend 5xx/latency, Operaton engine availability/job failures, frontend 4xx/5xx, dung lượng host/volumes, backup age và checksum/restore drill. Thiết lập cảnh báo từ nền tảng giám sát của tổ chức; Compose healthcheck không tự gửi cảnh báo.

Backend healthcheck hiện chỉ gọi `/docs`; nó chứng minh HTTP process trả lời, không phải synthetic test toàn bộ DB/Camunda/business API. Kiểm tra DB bằng `pg_isready` trong container DB và gọi endpoint nghiệp vụ đã được phê duyệt trong smoke test. Không dùng `/docs` làm bằng chứng duy nhất cho G4.

## 6. Vận hành thường ngày

```bash
# Khởi động / cập nhật sau khi checkout release đã duyệt
docker compose --env-file .env up -d --build

# Restart riêng backend sau thay đổi cấu hình
docker compose --env-file .env restart backend

# Dừng container, giữ volumes
docker compose --env-file .env down
```

Không dùng `down -v` trong vận hành thường ngày. Lệnh này xóa volumes (PostgreSQL, Operaton H2, backend runtime data) và có nguy cơ mất dữ liệu.

## 7. Backup / Restore — liên kết OPS 04

Runbook chi tiết và kết quả DR drill hiện có: [`disaster-recovery-drill.md`](./disaster-recovery-drill.md). Các script vận hành:

- Linux/macOS/Git Bash: `scripts/backup_db.sh`, `scripts/restore_db.sh`.
- Windows PowerShell: `scripts/backup_db.ps1`, `scripts/restore_db.ps1`.

Backup hằng ngày theo mục tiêu hiện ghi trong OPS 04: RPO < 24h; mục tiêu RTO < 4h. Ví dụ Linux:

```bash
./scripts/backup_db.sh
ls -lh backups/
sha256sum -c backups/<matching-backup>.dump.sha256
```

Restore chỉ trên môi trường khôi phục được phê duyệt, sau khi xác nhận đúng backup và có người phê duyệt vì thao tác có thể ghi đè DB:

```bash
./scripts/restore_db.sh --latest --yes

# hoặc chỉ định chính xác artifact
./scripts/restore_db.sh backups/<backup-file>.dump --yes
```

PowerShell:

```powershell
.\scripts\backup_db.ps1
.\scripts\restore_db.ps1 -Latest -Yes
```

Các script restore thực hiện kiểm tra archive bằng `pg_restore --list`. Nếu có checksum sidecar, script PowerShell xác minh checksum; nếu không có sidecar, script cảnh báo và tiếp tục theo logic hiện tại. Việc đọc được danh mục archive không thay thế một lần restore thực tế.

Restore có khả năng ghi đè dữ liệu DB đích. Chỉ thực hiện trên môi trường khôi phục cô lập đã được phê duyệt, không chạy lệnh restore trên Production đang hoạt động. Sau restore cần kiểm tra schema, số lượng bản ghi, foreign key, dữ liệu Deletion Ledger và smoke test ứng dụng.

Bảo quản file `.ledger.csv` cùng cấp bảo vệ với backup. Ghi nhận rõ thời gian đo RTO, thời điểm dữ liệu của backup để đánh giá RPO. Không coi mục tiêu RTO/RPO là kết quả đã đạt nếu chưa có phép đo tương ứng.

Lưu ý: script mặc định dò container `songnhat-db` hoặc Compose container name. Nếu tên container khác, đặt `POSTGRES_CONTAINER` đúng tên hoặc dùng chế độ kết nối DB trực tiếp được script hỗ trợ.

## 8. Luân chuyển secret / key

1. Mở change/ticket, xác định owner, thời điểm, rollback và dịch vụ bị ảnh hưởng.
2. Tạo secret mới trong secret manager; không gửi secret qua chat/ticket và không commit `.env`.
3. **JWT signing key:** thay `JWT_SECRET_KEY` trong secret manager/`.env`, triển khai Backend. Token được ký bằng key cũ có thể không còn xác thực được sau rollout; yêu cầu người dùng đăng nhập lại. Với hai Uvicorn workers, triển khai đồng nhất một key cho mọi worker. Nếu cần zero-downtime multi-key rotation, code hiện tại phải hỗ trợ key ring trước; không giả định có sẵn.
4. **PostgreSQL password:** đổi password role DB theo quy trình DB, cập nhật `POSTGRES_PASSWORD` và `DATABASE_URL` đồng bộ, sau đó recreate/restart Backend và xác minh kết nối. Không chỉ đổi `.env` mà quên thay password trong PostgreSQL.
5. **Seed admin:** cập nhật mật khẩu qua chức năng quản trị tài khoản được hỗ trợ; cập nhật secret bootstrap nếu quy trình seed còn sử dụng. Không dựa vào việc thay env để đổi password đã hash trong DB.
6. **Gemini/API keys:** nếu đã được wiring vào Compose, rotate tại provider, cập nhật secret và recreate Backend.
7. Smoke test, theo dõi log, xác nhận token/key cũ không còn được chấp nhận theo mục tiêu, ghi nhận người thực hiện và xóa bản secret cũ khỏi nơi lưu trữ được phép.

## 9. Rollback và sự cố

- Nếu image mới lỗi: dừng rollout, giữ nguyên volumes, quay lại image/tag release trước đó và kiểm tra log; không xóa volumes.
- Nếu DB lỗi: không chạy `down -v`; thu thập log, kiểm tra disk/health, thực hiện OPS 04 restore theo phê duyệt.
- Nếu nghi ngờ lộ secret: ưu tiên revoke/rotate theo mục 8, xem xét vô hiệu hóa phiên đăng nhập, giữ audit evidence và theo quy trình incident response.
- Nếu Operaton không healthy: kiểm tra log `camunda`, volume `camunda_data`, phiên bản image và BPMN mount; không xóa volume để “thử lại” khi chưa backup.

## 10. Checklist bàn giao vận hành

- [ ] Release/tag và checksum image được ghi nhận.
- [ ] `.env`/secrets nằm trong secret manager, không trong Git.
- [ ] Năm service/container đã được kiểm tra; `db-init` exit 0.
- [ ] DB, Backend, Operaton và Frontend smoke tests đạt.
- [ ] Backup mới nhất và SHA-256 được xác minh; off-site copy chỉ đánh dấu hoàn tất khi có bằng chứng lưu trữ ngoài host.
- [ ] Người vận hành biết chạy OPS 04 backup/restore và tìm deletion ledger.
- [ ] Alerting, owner/on-call và lịch restore drill được cấu hình, kiểm tra hoặc ghi rõ trạng thái chưa thực hiện.
- [ ] Exit Export OPS 08 được kiểm chứng theo [`ops08-exit-export-verification.md`](./ops08-exit-export-verification.md).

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

## 12. CRM-125 OPS-08 Exit Export verification — 2026-12-18

### 12.1. Verification scope

OPS-08 Exit Export was verified against an isolated DEMO database named `songnhat_ops08_verify`.

The verification did not use the existing `songnhat_copilot` application database. The isolated DEMO database was retained after the test. The temporary verification Backend container was stopped successfully after testing.

This is DEMO evidence only. It does not establish Production acceptance, full-system recovery, or completion of a real customer-data handover.

### 12.2. Export and neutral verification results

The authenticated admin endpoint `GET /api/v1/admin/exit-export?format=zip` returned a ZIP export successfully.

| Dataset | Exported entries |
|---|---:|
| cases | 19 |
| knowledge_references | 38 |
| mappings | 19 |
| versions | 1 |
| audit_logs | 78 |

The 78 exported audit entries consist of 59 persisted audit records and 19 serialized Copilot package telemetry entries. They must not be interpreted as 78 rows in the database `audit_logs` table.

The neutral verifier in `scripts/verify_exit_export.py` completed with PASS and exit code 0. Independent SQLite checks also passed:

- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: no violations.
- Imported dataset tables: `audit_logs`, `cases`, `knowledge_references`, `mappings`, `versions`.

### 12.3. Evidence location

Evidence is stored outside the Git repository:

`%USERPROFILE%\songnhat-production\evidence\CRM-125`

| Artifact | SHA-256 |
|---|---|
| `CRM125-DEMO-exit-export-20261218_053021.zip` | `0219DF67424D3B997401E6E0AA35B02E7D3EAA39BBD68DB895A0C1A58406FEBF` |
| `CRM125-DEMO-neutral-20261218_053343.sqlite3` | `E765B5E7E8333AB46B32D3F5F7C34EFD5898CC2DFACED507D6FD69F9574F5C2E` |
| `CRM125-DEMO-verification-20261218_053343.json` | `EBFB7BE7A626076D6D6283C04CBE567DF031483ADF6167081EAA272DA0C7267D` |

### 12.4. Operational limitations and next steps

The OPS-08 ZIP is a logical export of the five listed datasets. It is not a complete infrastructure backup or a full-system exit package.

Before accepting a Production exit/handover, separately verify the required database backup, attachments and files, user and access data, revocation state, configuration and secrets handover, and Operaton runtime/process data according to the approved scope.

Production verification, full restore rehearsal, and timed RTO/RPO measurements remain separate acceptance activities. Do not mark them PASS based on this DEMO test.

## OPS-04 isolated restore rehearsal result — 2026-12-18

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

### 13.1. PostgreSQL image and volume compatibility

The root `docker-compose.yml` uses `${POSTGRES_IMAGE:-postgres:17}` for both `db` and `db-init`. The Production overlay `docker-compose.prod.yml` requires `POSTGRES_IMAGE` for both services, and `.env.production.example` sets `POSTGRES_IMAGE=postgres:17`. Set one approved value in the environment file; do not allow `db` and `db-init` to use different PostgreSQL major versions.

Before any PostgreSQL image change, inspect the existing data volume using the currently compatible container/image:

```powershell
docker compose exec -T db sh -c 'printf "PGDATA major: "; cat "$PGDATA/PG_VERSION"; psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SHOW server_version;"'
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
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

This is the single startup command for the five services. `db-init` is a one-shot job and is expected to finish with exit code `0`; it is not expected to remain `healthy`. The other four long-running services (`db`, `camunda`, `backend`, `frontend`) must report `healthy`.

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml logs --tail=150 db db-init camunda backend frontend

$ids = docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.prod.yml ps -q
docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} {{.State.ExitCode}}' $ids
```

Acceptance: `db`, `camunda`, `backend`, and `frontend` are `running/healthy`; `db-init` is `exited` with exit code `0`. Record the actual command output and timestamp in the deployment evidence. A documented command is not evidence that a fresh runtime check has passed.

### 13.3. SEC-08 AI Generation Kill-Switch procedure

The emergency control is `ai_generation_enabled`. Its API is available under `/api/v1/admin`:

- `GET /api/v1/admin/ai-kill-switch`: MANAGER/ADMIN/KNOWLEDGE_STEWARD may inspect status.
- `PATCH /api/v1/admin/ai-kill-switch`: ADMIN only may change state.
- Disabling AI requires a non-empty reason (maximum 2,000 characters); every change creates an `AI_KILL_SWITCH_TOGGLE` audit record.
- If the control row is missing, the status endpoint reports `enabled=false` (fail-closed).

PowerShell examples below assume `$headers` contains a valid ADMIN bearer token obtained securely; never paste or log the token.

**Emergency disable (ADMIN):**

```powershell
$body = @{
    enabled = $false
    reason = "SEC-08 emergency disable: <incident/change reference>"
} | ConvertTo-Json

$disabled = Invoke-RestMethod -Method Patch `
    -Uri "http://localhost:8000/api/v1/admin/ai-kill-switch" `
    -Headers $headers -ContentType "application/json" -Body $body

if ($disabled.enabled -ne $false) { throw "Kill-Switch disable was not confirmed" }
```

**Verify status (MANAGER or ADMIN):**

```powershell
$status = Invoke-RestMethod -Method Get `
    -Uri "http://localhost:8000/api/v1/admin/ai-kill-switch" `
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
    -Uri "http://localhost:8000/api/v1/admin/ai-kill-switch" `
    -Headers $headers -ContentType "application/json" -Body $body

if ($enabled.enabled -ne $true) { throw "Kill-Switch re-enable was not confirmed" }
```

After either transition, verify the returned state, re-read with GET, inspect the corresponding audit record, record actor/time/reason/change reference, and perform an approved smoke test. Do not re-enable automatically when the incident clears; require explicit incident-owner approval. Keep the control enabled only when AI generation is approved for service.

#### SEC-08 automated test evidence — 2026-12-18

Targeted regression tests:

```powershell
python -m pytest -q tests/test_crm119_ai_kill_switch.py
```
Result: **5 passed, 2 warnings in 7.21s**.

Coverage includes enabled-state behavior, disabled-state reason handling, fail-closed behavior when the control row is missing, database connection failure, and API HOLD response without invoking the AI pipeline.

These are automated isolated tests; they do not constitute an operational disable/verify/re-enable drill against a running environment. Production Kill-Switch state was not changed. The authorized non-production drill and corresponding audit evidence remain outstanding.

---
### 13.4. Final DEL-04 handover checklist

- [ ] Approved release/tag, Compose files and immutable image digests recorded.
- [ ] `POSTGRES_IMAGE` is the same approved major version for `db` and `db-init`; existing volume `PG_VERSION` checked before any major upgrade.
- [ ] One-command Compose startup executed; four long-running services healthy and `db-init` exited `0` (attach timestamped runtime evidence).
- [ ] Backend, Operaton and Frontend smoke tests completed.
- [ ] SEC-08 Kill-Switch GET status checked; authorized disable/verify/re-enable drill completed in a non-production test window, with audit evidence and approval recorded. Do not toggle Production solely to satisfy a checklist.
- [x] OPS-08 Production Exit Export verified on 2026-12-18: all five datasets non-empty; neutral verifier PASS (exit 0); SQLite integrity_check and foreign_key_check PASS. Evidence and checksum are recorded in [`ops08-exit-export-verification.md`](./ops08-exit-export-verification.md). This confirms the exported datasets only, not full-system handover.
- [x] OPS-04 backup checksum, isolated restore and synthetic ledger replay evidence recorded for isolated test data; RTO/RPO claims remain limited to measured exercises.
- [ ] `.env`, `.env.production`, credentials, JWT/API keys and tokens are not tracked or staged; `git check-ignore` confirms local env files are ignored.
- [ ] Local backup dumps, `.ledger.csv`, export ZIPs, neutral SQLite files, verifier JSON and synthetic customer/sample data are not tracked or staged.
- [ ] Review `git status --short`, `git diff --cached --name-only` and staged diff before every commit; reject any secret or data-bearing artifact.
- [ ] Off-host backup, monitoring/alerting, owner/on-call and recipient/provider handover evidence are attached or explicitly marked outstanding.

**Review status:** Documentation and procedures are recorded. Runtime health, an executed SEC-08 drill, Production secret readiness, external backup custody and formal Exit Acceptance must only be marked complete when their separate evidence exists.

### Latest isolated restore execution — 2026-12-18

A separate execution of `scripts/restore_db.ps1` used container `crm125-ops04-restore-test`, database `songnhat_copilot`, and PostgreSQL role `postgres`. It did not target Production.

- Backup checksum and `pg_restore --list`: PASS.
- Restore script: PASS, exit code 0; reported duration 2 seconds.
- Restored state: 18 tables, 38 knowledge passages, 19 tickets.
- Synthetic ledger replay: `SYNCED=1; REPLAYED=1; AFFECTED_TARGETS=1`.
- Target passage `050b813f-b10e-59d3-a454-4b366c5c7541` (`SD700-UM-V3`) was withdrawn; its ledger status was `COMPLETED`.
- All five restored FK constraints had `convalidated=true`.

This latest execution did not include a separate orphan-row scan or a second replay. The 2-second script duration is not an end-to-end Production RTO measurement. No Production database was restored or modified.

## 14. CRM-125 fresh startup and SEC-08 isolated drill — 2026-12-18

### 14.1. Fresh one-command startup verification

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

### 14.2. SEC-08 isolated Kill-Switch drill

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
- The SEC-08 result confirms HTTP 503 blocking, but does not independently verify the response error code or audit-log record.
