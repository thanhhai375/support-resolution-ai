# OPS 08 — Exit Export Verification

- **Yêu cầu:** SongNhat RFP OPS 08 — Exit Export
- **Gate:** G4
- **Endpoint:** `GET /api/v1/admin/exit-export?format=zip` (hoặc `format=json`)
- **Quyền:** ADMIN
- **Verifier độc lập:** [`scripts/verify_exit_export.py`](../../scripts/verify_exit_export.py)

## 1. Mục tiêu và phạm vi

Xác minh gói bàn giao có đủ năm dataset bắt buộc, đọc được bằng công cụ trung lập không import bất kỳ module backend nào, và các liên kết nội bộ trong phạm vi gói không bị đứt. Verifier chỉ dùng Python Standard Library (`zipfile`, `json`, `sqlite3`, `hashlib`); không cần FastAPI, SQLAlchemy, PostgreSQL hoặc thư viện dự án.

Endpoint hiện xuất ZIP chứa `manifest.json`, `cases.json`, `knowledge_references.json`, `mappings.json`, `versions.json`, `audit_logs.json`. Chế độ JSON trả cùng năm dataset trong một object.

## 2. Điều kiện chạy kiểm chứng trên môi trường có dữ liệu thật

1. Đảm bảo stack Production đang chạy và đã có dữ liệu nghiệp vụ thật (không chỉ dữ liệu seed/rỗng).
2. Dùng tài khoản ADMIN đã được cấp riêng. Không ghi mật khẩu, JWT hoặc nội dung dữ liệu khách hàng vào Git/tài liệu bằng chứng.
3. Lấy token qua luồng đăng nhập được cấu hình trong môi trường; ví dụ dưới đây giả định API login nhận `email` và `password` và trả `access_token`. Đối chiếu schema đăng nhập đang triển khai trước khi chạy.
4. Tải gói bằng PowerShell:

```powershell
$base = "http://localhost:8000"
$login = Invoke-RestMethod -Method Post -Uri "$base/api/auth/login" `
  -ContentType "application/json" `
  -Body (@{ email = $env:OPS08_ADMIN_EMAIL; password = $env:OPS08_ADMIN_PASSWORD } | ConvertTo-Json)
$token = $login.access_token
if (-not $token) { throw "Login response did not contain access_token" }
$headers = @{ Authorization = "Bearer $token" }
Invoke-WebRequest -Uri "$base/api/v1/admin/exit-export?format=zip" `
  -Headers $headers -OutFile ".\songnhat-exit-export.zip"
Get-FileHash .\songnhat-exit-export.zip -Algorithm SHA256
```

Linux/macOS equivalent (do not put credentials directly in shell history):

```bash
read -r -p 'ADMIN email: ' OPS08_ADMIN_EMAIL
read -r -s -p 'ADMIN password: ' OPS08_ADMIN_PASSWORD; echo
LOGIN_JSON="$(jq -n --arg email "$OPS08_ADMIN_EMAIL" --arg password "$OPS08_ADMIN_PASSWORD" '{email:$email,password:$password}')"
TOKEN="$(curl -fsS -H 'Content-Type: application/json' -d "$LOGIN_JSON" http://localhost:8000/api/auth/login | jq -r .access_token)"
test -n "$TOKEN" && test "$TOKEN" != null
curl -fS -H "Authorization: Bearer $TOKEN" \
  'http://localhost:8000/api/v1/admin/exit-export?format=zip' \
  -o songnhat-exit-export.zip
sha256sum songnhat-exit-export.zip
unset OPS08_ADMIN_PASSWORD LOGIN_JSON TOKEN
```

> Nếu login contract tại môi trường triển khai khác ví dụ trên, chỉ thay phần lấy token; không thay endpoint export hoặc bỏ xác thực ADMIN. API từ chối role không phải ADMIN bằng HTTP 403.

## 3. Nạp thử vào hệ thống trung lập

Chạy tại thư mục gốc repository hoặc sao chép riêng script verifier sang máy kiểm toán. Không cần chạy trong container Backend:

```bash
mkdir -p evidence
python scripts/verify_exit_export.py ./songnhat-exit-export.zip \
  --sqlite ./evidence/exit-export-neutral.sqlite3 \
  --report ./evidence/ops08-verification.json
```

PowerShell:

```powershell
New-Item -ItemType Directory -Force .\evidence | Out-Null
python .\scripts\verify_exit_export.py .\songnhat-exit-export.zip `
  --sqlite .\evidence\exit-export-neutral.sqlite3 `
  --report .\evidence\ops08-verification.json
if ($LASTEXITCODE -ne 0) { throw "OPS-08 verification failed" }
```

Script thực hiện:

- Kiểm tra ZIP/CRC, tên entry an toàn, manifest, danh sách file và count.
- Parse JSON và xác nhận đủ `cases`, `knowledge_references`, `mappings`, `versions`, `audit_logs`.
- Kiểm tra ID bắt buộc, tính duy nhất của case/knowledge/package/audit key.
- Kiểm tra `mappings.ticket_id` trỏ đến `cases.id`.
- Kiểm tra mọi `citations[].passage_id` trỏ đến `knowledge_references.id`, và khớp `citation_passage_ids`.
- Kiểm tra `versions.knowledge_sources` bao phủ revision/status của các knowledge references.
- Nạp payload vào SQLite độc lập, bật `PRAGMA foreign_keys=ON`, và chạy `PRAGMA foreign_key_check`.
- Ghi SHA-256 của gói nguồn, số lượng dataset, kết quả và giới hạn kiểm chứng ra report JSON.

## 4. Bằng chứng và kết quả thực hiện

**Trạng thái tại thời điểm tạo hồ sơ từ source ZIP:** `NOT RUN — chờ chạy trên Docker Compose có dữ liệu thật`.

Verifier đã được chạy thành công với một ZIP fixture tổng hợp (1 case, 1 knowledge reference, 1 mapping, 1 versions object, 1 audit log): SQLite tạo được và `PRAGMA foreign_key_check` trả danh sách rỗng. Đây chỉ là self-test của script, **không phải** bằng chứng Exit Export của dữ liệu thật.

Trong phiên làm việc này chỉ có mã nguồn ZIP; không có Docker daemon/môi trường Production, ADMIN credential/token hoặc dữ liệu vận hành để gọi API. Vì vậy không thể tuyên bố đã tải gói từ môi trường thật hoặc đã PASS OPS 08. Không được dùng dữ liệu fixture tự tạo để thay thế bằng chứng thật.

Sau khi chạy trên môi trường có dữ liệu thật, commit/cất giữ các artifact không nhạy cảm dưới `evidence/` (hoặc kho bằng chứng có kiểm soát truy cập), rồi cập nhật bảng:

| Bằng chứng | Giá trị cần ghi | Trạng thái hiện tại |
|---|---|---|
| Ngày/giờ UTC, môi trường, release/commit | Giá trị thực tế | NOT RUN |
| HTTP status của export | `200` | NOT RUN |
| SHA-256 gói ZIP | Hash từ `Get-FileHash`/`sha256sum` | NOT RUN |
| Dataset counts | Từ `manifest.json` và report | NOT RUN |
| Nạp vào SQLite trung lập | File SQLite tạo được, mở lại được | NOT RUN |
| Kiểm tra liên kết IDs | ticket + passage + version checks | NOT RUN |
| Người thực hiện / người chứng kiến | Tên/role theo quy trình nội bộ | NOT RUN |

Không đưa ZIP chứa dữ liệu cá nhân/khách hàng vào Git. Bảo quản theo chính sách phân loại dữ liệu và thời hạn lưu trữ của tổ chức.

## 5. Giới hạn của hợp đồng export hiện tại

- Năm dataset trong OPS 08 không bao gồm bảng `products` và `categories`; do đó `cases.product_id` và `cases.category_id`, cũng như `knowledge_references.product_id`, là tham chiếu đến bảng ngoài gói. Verifier báo rõ giới hạn này, không thể xác nhận các khóa ngoại đó chỉ từ gói OPS 08.
- `audit_logs.resource_id` là tham chiếu đa hình (polymorphic), không có đủ metadata để áp đặt một FK chung. Audit telemetry từ `copilot_packages` dùng `package_id` thay cho `id`.
- Export hiện không bao gồm `users`, `revoked_tokens`, `ticket_notes`, `deletion_ledgers`, file upload gốc, cấu hình Camunda/Operaton hoặc H2 runtime data. Đây là điểm cần đánh giá khi xác định phạm vi “toàn bộ dữ liệu bàn giao”; không nên hiểu OPS 08 là bản backup/restore đầy đủ của toàn hệ thống.

## 6. Tiêu chí PASS

Chỉ đánh dấu OPS 08 PASS khi export thực tế trả HTTP 200 bằng ADMIN, verifier trả exit code `0`/`result: PASS`, SQLite trung lập được tạo và mở lại thành công, mọi liên kết IDs được kiểm tra đều hợp lệ, và bằng chứng/hash/người thực hiện được lưu theo quy định. Nếu có dataset rỗng, ghi rõ count `0`; không tự coi dataset rỗng là lỗi nếu hợp đồng nghiệp vụ không quy định tối thiểu một bản ghi.
