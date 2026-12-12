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

1. Đảm bảo stack kiểm chứng đang chạy. Nếu thực hiện nghiệm thu Production, phải dùng môi trường Production và dữ liệu nghiệp vụ thực tế; kết quả Docker Compose local chỉ chứng minh kiểm thử kỹ thuật trên môi trường local.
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
New-Item -ItemType Directory -Force .\evidence\CRM-99 | Out-Null

python .\scripts\verify_exit_export.py `
    .\evidence\CRM-99\ops08-exit-export-post-recovery.zip `
    --sqlite .\evidence\CRM-99\ops08-neutral-post-recovery.sqlite3 `
    --report .\evidence\CRM-99\ops08-verification-post-recovery.json

if ($LASTEXITCODE -ne 0) {
    throw "OPS-08 verification failed"
}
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

**Trạng thái kiểm chứng:** `PASS — post-recovery export được xác minh độc lập bằng neutral verifier và SQLite`.

### 4.1. Bằng chứng export sau phục hồi

| Hạng mục | Kết quả |
|---|---|
| Môi trường | Docker Compose local |
| Endpoint | `GET /api/v1/admin/exit-export?format=zip` |
| Xác thực | ADMIN |
| HTTP request | Thành công |
| File export | `evidence/CRM-99/ops08-exit-export-post-recovery.zip` |
| Thành phần ZIP | `manifest.json` và đủ năm dataset bắt buộc |
| SHA-256 | `81AC9A552A954C3A30C73EDD6B30BDBB5C1CE8FA35BCE1157A1DB92DEBF9A92D` |

### 4.2. Kết quả neutral verification sau phục hồi

Verifier độc lập `scripts/verify_exit_export.py` được chạy bằng Python Standard Library, không import Backend.

| Dataset | Số bản ghi |
|---|---:|
| cases | 0 |
| knowledge_references | 0 |
| mappings | 0 |
| versions | 1 |
| audit_logs | 7 |

| Kiểm tra | Kết quả |
|---|---|
| ZIP và danh sách thành phần | PASS |
| Tính duy nhất của Case ID | PASS |
| Tính duy nhất của Knowledge ID | PASS |
| Tính duy nhất của Package ID | PASS |
| Mapping → Case ID | PASS |
| Citation → Knowledge Reference | PASS |
| Citation ID list | PASS |
| Knowledge version coverage | PASS |
| Neutral SQLite import | PASS |
| Verifier result | `PASS` |
| Verifier exit code | `0` |

### 4.3. Kiểm tra SQLite độc lập

SQLite được mở lại bằng Python Standard Library sau khi neutral verifier tạo database.

| Kiểm tra | Kết quả |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | Không có vi phạm |
| audit_logs | 7 |
| cases | 0 |
| knowledge_references | 0 |
| mappings | 0 |
| versions | 1 |

Số lượng bản ghi đọc trực tiếp từ SQLite khớp với report của verifier.

### 4.4. Artifact và SHA-256

| Artifact | Đường dẫn | SHA-256 |
|---|---|---|
| Export ZIP | `evidence/CRM-99/ops08-exit-export-post-recovery.zip` | `81AC9A552A954C3A30C73EDD6B30BDBB5C1CE8FA35BCE1157A1DB92DEBF9A92D` |
| Neutral SQLite | `evidence/CRM-99/ops08-neutral-post-recovery.sqlite3` | `623F3EF8B23B45CA7D8C7C3924BDAD90CE5BE80AD017F4B8992E5818A2EA39AC` |
| Verifier report | `evidence/CRM-99/ops08-verification-post-recovery.json` | `A6B903E49A30D28476014B528BCF772BCDB74EED05A9151E99427380C6181B16` |

### 4.5. Giới hạn và đánh giá nghiệm thu

Năm audit log lịch sử đã được phục hồi trước đó. Export sau phục hồi có tổng cộng 7 audit log records, bao gồm các bản ghi phát sinh từ những lần đăng nhập kiểm chứng tiếp theo.

Các bản ghi audit login được export có `actor_role` để trống. Không suy diễn hoặc tự điền role cho các bản ghi lịch sử.

Ba dataset nghiệp vụ `cases`, `knowledge_references` và `mappings` hiện không có bản ghi. Vì vậy, kết quả PASS chứng minh khả năng export, parse, import độc lập và kiểm tra các liên kết trong phạm vi dữ liệu hiện có; không chứng minh hệ thống đã bàn giao đầy đủ dữ liệu nghiệp vụ thực tế.

Verifier ghi nhận hai giới hạn:
- `product_id` và `category_id` tham chiếu các bảng ngoài năm dataset OPS-08.
- `audit_logs.resource_id` là tham chiếu đa hình và không được xác nhận như một foreign key.

**Kết luận:** OPS-08 post-recovery neutral verification đạt PASS về mặt kỹ thuật. Việc nghiệm thu mức độ đầy đủ của dữ liệu nghiệp vụ vẫn phụ thuộc vào yêu cầu hợp đồng và bằng chứng từ môi trường có dữ liệu nghiệp vụ thực tế.

Không commit ZIP, SQLite hoặc dữ liệu khách hàng vào Git.

## 5. Giới hạn của hợp đồng export hiện tại

- Năm dataset trong OPS 08 không bao gồm bảng `products` và `categories`; do đó `cases.product_id` và `cases.category_id`, cũng như `knowledge_references.product_id`, là tham chiếu đến bảng ngoài gói. Verifier báo rõ giới hạn này, không thể xác nhận các khóa ngoại đó chỉ từ gói OPS 08.
- `audit_logs.resource_id` là tham chiếu đa hình (polymorphic), không có đủ metadata để áp đặt một FK chung. Audit telemetry từ `copilot_packages` dùng `package_id` thay cho `id`.
- Export hiện không bao gồm `users`, `revoked_tokens`, `ticket_notes`, `deletion_ledgers`, file upload gốc, cấu hình Camunda/Operaton hoặc H2 runtime data. Đây là điểm cần đánh giá khi xác định phạm vi “toàn bộ dữ liệu bàn giao”; không nên hiểu OPS 08 là bản backup/restore đầy đủ của toàn hệ thống.

## 6. Tiêu chí PASS

Chỉ đánh dấu OPS 08 PASS về mặt kỹ thuật khi:

- Export thực tế trả HTTP 200 bằng tài khoản ADMIN.
- ZIP có manifest và đủ năm dataset bắt buộc.
- Verifier độc lập trả exit code `0` và `result: PASS`.
- SQLite trung lập được tạo, mở lại thành công; `integrity_check` trả `ok` và `foreign_key_check` không có vi phạm.
- Các liên kết ID thuộc phạm vi verifier kiểm tra đều hợp lệ.
- Bằng chứng, SHA-256 và kết quả thực hiện được lưu theo quy định.

Nếu dataset rỗng, phải ghi rõ số lượng bản ghi và đánh giá ảnh hưởng. Dataset rỗng không tự động làm kiểm chứng kỹ thuật thất bại, nhưng không được dùng kết quả PASS để khẳng định đã bàn giao đầy đủ dữ liệu nghiệp vụ thực tế.

**Kết quả hiện tại:** PASS về mặt kỹ thuật; chưa xác nhận đầy đủ dữ liệu nghiệp vụ vì `cases`, `knowledge_references` và `mappings` đều có 0 bản ghi.