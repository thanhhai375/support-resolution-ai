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

## 7. CRM-125 verification snapshot — 2026-12-18

This section records an isolated DEMO verification performed for CRM-125. It supplements the historical CRM-99 evidence and does not replace or rewrite the CRM-99 snapshot.

**Environment classification:** DEMO / STAGING verification only. This result is not Production acceptance.

### 7.1. Export execution and manifest

| Item | CRM-125 result |
|---|---|
| Environment | Local Docker Compose with isolated DEMO database |
| Database | `songnhat_ops08_verify` |
| Existing application database | `songnhat_copilot` was not used as the export test database |
| Endpoint | `GET /api/v1/admin/exit-export?format=zip` |
| Authorization | ADMIN |
| Exported by | `admin@example.com` |
| Export timestamp | `2026-12-17T22:30:22.645762+00:00` |
| Local time (UTC+07) | `2026-12-18 05:30:22` |
| ZIP size | 16,310 bytes |
| ZIP CRC / JSON parsing | PASS |
| ZIP contents | `manifest.json` and all five required datasets |

Dataset counts read from the exported ZIP:

| Dataset | CRM-125 count |
|---|---:|
| `cases.json` | 19 |
| `knowledge_references.json` | 38 |
| `mappings.json` | 19 |
| `versions.json` | 1 metadata object |
| `audit_logs.json` | 78 |

The `audit_logs.json` dataset combines 59 persisted audit records with 19 telemetry records serialized from `copilot_packages`. The 78 exported entries must not be interpreted as 78 rows in the source `audit_logs` table.

### 7.2. Neutral verifier result

The independent verifier `scripts/verify_exit_export.py` was run against the exported ZIP using Python Standard Library only. It does not import Backend application modules.

| Check | CRM-125 result |
|---|---|
| Verifier result | `PASS` |
| Process exit code | `0` |
| Case IDs unique | PASS |
| Knowledge IDs unique | PASS |
| Package IDs unique | PASS |
| Mapping ticket links valid | PASS |
| Citation-to-passage links valid | PASS |
| Citation ID lists match | PASS |
| Knowledge versions covered | PASS |
| Neutral SQLite created | PASS |
| Neutral SQLite size | 159,744 bytes |

Verifier limitations recorded in its report:

- `product_id` and `category_id` reference tables not included in the five OPS-08 datasets.
- `audit_logs.resource_id` is polymorphic and is not asserted as a foreign key.

### 7.3. Independent SQLite checks

The neutral SQLite database was reopened using Python Standard Library after the verifier completed.

| Check | CRM-125 result |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 0 violations |
| Imported tables | 5 expected tables |
| `audit_logs` | 78 rows |
| `cases` | 19 rows |
| `knowledge_references` | 38 rows |
| `mappings` | 19 rows |
| `versions` | 1 row |

The five imported tables were `audit_logs`, `cases`, `knowledge_references`, `mappings`, and `versions`.

The ZIP SHA-256 recorded by the verifier matches the independently recorded SHA-256.

### 7.4. CRM-125 evidence artifacts and SHA-256

Evidence is retained outside the Git repository under:

`%USERPROFILE%\songnhat-production\evidence\CRM-125`

| Artifact | File | SHA-256 |
|---|---|---|
| Export ZIP | `CRM125-DEMO-exit-export-20261218_053021.zip` | `0219DF67424D3B997401E6E0AA35B02E7D3EAA39BBD68DB895A0C1A58406FEBF` |
| Neutral SQLite | `CRM125-DEMO-neutral-20261218_053343.sqlite3` | `E765B5E7E8333AB46B32D3F5F7C34EFD5898CC2DFACED507D6FD69F9574F5C2E` |
| Verifier report | `CRM125-DEMO-verification-20261218_053343.json` | `EBFB7BE7A626076D6D6283C04CBE567DF031483ADF6167081EAA272DA0C7267D` |

These evidence artifacts must not be committed to Git.

### 7.5. Scope and acceptance limitations

CRM-125 demonstrates that the OPS-08 export endpoint can produce the five required datasets from an isolated DEMO database, and that the exported package can be independently parsed, imported into neutral SQLite, and validated by the neutral verifier.

Unlike the earlier CRM-99 snapshot, the CRM-125 DEMO dataset contains non-empty cases, knowledge references, and mappings. This demonstrates linkage validation against populated test data, but does not establish completeness of actual customer or Production business data.

The export endpoint does not constitute a full-system backup. Other database and runtime information is not independently exported as a dataset by this endpoint, including users, revoked tokens, system controls, AI usage meters, deletion ledgers, revoked entities, products, categories, ticket notes, case events, ingestion/quarantine records, attachments, and Operaton runtime/process state.

The isolated verification backend was stopped after testing and its final container state was confirmed as `exited`. The isolated DEMO database was retained. The existing application database `songnhat_copilot` was not used as the test database.

**CRM-125 OPS-08 result:** PASS for the observed DEMO technical export, neutral verification, and independent SQLite integrity checks. Production acceptance, completeness of actual business-data handover, full-system recovery, and timed RTO/RPO remain NOT VERIFIED.

## 8. CRM-125 refreshed populated DEMO verification — 2026-12-18 (supersedes prior snapshot)

This section is the latest OPS-08 verification evidence for CRM-125. It supersedes the older CRM-125 count table in Section 7 and the historical empty-dataset results in Sections 4–6 for purposes of the latest acceptance review. Earlier snapshots remain retained as historical evidence and are not deleted.

**Environment classification:** isolated local Docker Compose DEMO database `songnhat_ops08_verify`; not Production and not actual customer data.

### 8.1. Export artifact

| Item | Latest observed result |
|---|---|
| Endpoint | `GET /api/v1/admin/exit-export?format=zip` |
| Authorization | ADMIN |
| ZIP artifact | `CRM112-exit-export-20261218_070744.zip` |
| ZIP size | 18,362 bytes |
| SHA-256 | `94FB08BAFD3048D7C2C25AA5E71BFBAE7ECFDA57EEC3DE9B72A4E144E637B7F8` |
| Evidence directory | `%USERPROFILE%\songnhat-production\evidence\CRM-112` |
| ZIP/manifest/five required datasets | PASS |

### 8.2. Populated dataset counts

| Dataset | Exported records | Acceptance |
|---|---:|---|
| `cases.json` | 19 | PASS (> 0) |
| `knowledge_references.json` | 38 | PASS (> 0) |
| `mappings.json` | 19 | PASS (> 0) |
| `versions.json` | 1 | PASS (> 0) |
| `audit_logs.json` | 87 | PASS (> 0) |

All five required datasets are non-empty. The `audit_logs` count is the number of entries in the exported dataset; it must not automatically be interpreted as the row count of the source `audit_logs` table because the export may include serialized package telemetry.

### 8.3. Neutral verifier and SQLite validation

The independent `scripts/verify_exit_export.py` verifier was run against the refreshed ZIP using Python Standard Library only, without importing Backend modules.

| Check | Latest result |
|---|---|
| Verifier result | `PASS` |
| Process exit code | `0` |
| Case IDs unique | PASS |
| Knowledge IDs unique | PASS |
| Package IDs unique | PASS |
| Mapping `ticket_id` → case | PASS |
| Citation `passage_id` → knowledge reference | PASS |
| Citation ID lists match | PASS |
| Knowledge version coverage | PASS |
| Neutral SQLite created | PASS (176,128 bytes) |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 0 violations |

The neutral verifier also reported the known scope limitations: `product_id` and `category_id` refer to reference tables outside the five-dataset package, while `audit_logs.resource_id` is polymorphic and is not asserted as a conventional foreign key.

### 8.4. Acceptance result and scope

**Latest OPS-08 result: PASS for populated isolated DEMO export, neutral import, referential checks within the verifier's declared scope, and SQLite integrity.** The five exported datasets all contain more than zero records.

This closes the earlier empty-dataset limitation for the tested DEMO dataset. It does not establish that actual customer or Production data is complete, nor does it prove a full-system backup or a completed customer exit/handover. Production data completeness, supplemental assets, recipient acknowledgement, access revocation, provider deletion and formal RTO/RPO remain separate acceptance activities.

The ZIP, neutral SQLite, verifier report and any database backups remain outside Git. Do not commit data-bearing evidence artifacts.

## 9. CRM-125 Production Exit Export verification — 2026-12-18

**Environment:** Production Docker Compose; database `songnhat_copilot`.
**Export endpoint:** `GET /api/v1/admin/exit-export?format=zip`.

### 9.1. Production dataset counts

| Dataset | Exported records | Acceptance |
|---|---:|---|
| `cases.json` | 19 | PASS (> 0) |
| `knowledge_references.json` | 38 | PASS (> 0) |
| `mappings.json` | 19 | PASS (> 0) |
| `versions.json` | 1 metadata object | PASS (> 0) |
| `audit_logs.json` | 90 | PASS (> 0) |

The `audit_logs` count represents exported entries, including package telemetry where applicable; it is not necessarily the physical PostgreSQL `audit_logs` row count.

### 9.2. Neutral verifier result

The neutral verifier `scripts/verify_exit_export.py` was run against the Production ZIP using Python Standard Library only.

| Check | Production result |
|---|---|
| Verifier result | PASS |
| Process exit code | 0 |
| Case IDs unique | PASS |
| Knowledge IDs unique | PASS |
| Package IDs unique | PASS |
| Ticket links valid | PASS |
| Citation-to-passage links valid | PASS |
| Citation ID lists match | PASS |
| Knowledge versions covered | PASS |
| Neutral SQLite created | PASS |
| Neutral SQLite size | 176,128 bytes |

### 9.3. Independent SQLite checks

The imported neutral SQLite database was reopened and checked independently.

| Check | Result |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 0 violations |

### 9.4. Production evidence artifacts

Evidence directory: `evidence/CRM-125/`.

| Artifact | File / value |
|---|---|
| Production export ZIP | `CRM125-PRODUCTION-exit-export.zip` |
| ZIP SHA-256 | `82EF6DD907658E800F1E65B31FE89DD23BE43B54B2AB5D636A8181A677DB5984` |
| Neutral SQLite | `CRM125-PRODUCTION-neutral.sqlite3` |
| Verification report | `CRM125-PRODUCTION-verification.json` |

### 9.5. Acceptance assessment

**CRM-125 OPS-08 Production verification: PASS.** All five exported datasets are non-empty. The neutral verifier returned `PASS` with exit code 0. Ticket, citation and knowledge-version linkage checks passed. Independent SQLite integrity and foreign-key checks also passed.

Known scope limitations remain: `product_id` and `category_id` reference tables outside the five OPS-08 datasets, and `audit_logs.resource_id` is polymorphic rather than a conventional foreign key. This export is not a full-system backup.
