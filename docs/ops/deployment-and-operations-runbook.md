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