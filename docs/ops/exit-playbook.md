# Exit Playbook — DEL 04 / OPS 08

- **Mục đích:** Bàn giao dữ liệu, cấu hình và khả năng vận hành khi kết thúc hợp đồng hoặc chuyển khỏi nhà cung cấp.
- **Liên quan:** SongNhat RFP OPS 08, DEL 04, Gate G4, OPS 04 Backup/Restore.
- **Nguyên tắc:** Có phê duyệt, kiểm kê phạm vi, export định dạng mở, kiểm tra độc lập, bàn giao có biên nhận và xác nhận thu hồi/xóa từ nhà cung cấp.

## 1. Kích hoạt và quản trị

1. Chủ hệ thống mở Exit/Transition Change Request và ghi ngày chấm dứt, nhà cung cấp hiện tại, nhà cung cấp/đơn vị tiếp nhận, phạm vi dữ liệu, legal hold, yêu cầu lưu trữ và thời hạn xóa.
2. Chỉ định Exit Manager, Data Owner, Security Owner, DBA/Infra Owner, đại diện nhà cung cấp và người nhận bàn giao.
3. Lập danh sách hệ thống/tài khoản/địa điểm lưu trữ: PostgreSQL, Operaton H2/engine, Backend runtime volume, file upload/object storage nếu có, backup/off-site, secrets manager, log/audit, CI/CD, DNS/TLS, monitoring và repository.
4. Phân loại dữ liệu (customer/confidential/public), xác định cơ sở pháp lý và quyền được phép export/chuyển giao. Xác định retention/legal hold trước khi xóa.
5. Chốt cửa sổ cutover, read-only/freeze policy, RPO/RTO, kênh truyền mã hóa, người nhận và checksum acceptance criteria.

## 2. Đóng băng và kiểm kê trước export

- Thông báo cutover; dừng thay đổi schema/config và hạn chế ghi dữ liệu theo change plan. Không dừng dịch vụ trước khi xác nhận hoàn tất export cần thiết.
- Chụp inventory có timestamp UTC: release/commit, Compose config đã loại secret, service/container, volume, DB table counts, file/object counts, Camunda process definitions/instances cần bàn giao, backup set, audit range và retention/legal hold.
- Tạo backup OPS 04 ngay trước cutover và lưu cả `.dump`, `.sha256`, `.ledger.csv` (nếu script tạo) ở vị trí off-host được kiểm soát.
- Lưu snapshot Deletion Ledger độc lập; đối chiếu các yêu cầu `WITHDRAW`, `DELETE_REQUEST`, `TOMBSTONE` đang pending/completed/failed. Không phục hồi hoặc bàn giao dữ liệu đã phải xóa trái với yêu cầu hợp lệ.

## 3. Trích xuất Exit Export OPS 08

1. Dùng ADMIN có thời hạn, xác thực MFA nếu nền tảng hỗ trợ; không dùng tài khoản cá nhân không kiểm soát.
2. Gọi `GET /api/v1/admin/exit-export?format=zip` bằng tài khoản ADMIN được phê duyệt và lưu nguyên file ZIP. Endpoint mặc định cũng trả ZIP nếu không truyền `format`. Có thể gọi `GET /api/v1/admin/exit-export?format=json` để kiểm tra/đối chiếu.
3. Ghi HTTP status, UTC timestamp, environment/release, người thực hiện, tên file, kích thước và SHA-256. Bảo vệ file theo phân loại dữ liệu; không commit vào Git.
4. Chạy verifier độc lập và nạp vào SQLite trung lập theo [`ops08-exit-export-verification.md`](./ops08-exit-export-verification.md):

```powershell
python .\scripts\verify_exit_export.py `
    .\songnhat-exit-export.zip `
    --sqlite .\evidence\exit-export-neutral.sqlite3 `
    --report .\evidence\ops08-verification.json
```

5. Chỉ ký nhận kết quả kiểm chứng OPS 08 khi:
   - Có đủ năm file dataset: `cases.json`, `knowledge_references.json`, `mappings.json`, `versions.json`, `audit_logs.json`.
   - Manifest và số lượng bản ghi được đối chiếu với source inventory tại cùng thời điểm; mọi dataset rỗng hoặc chênh lệch phải được giải thích và ghi nhận.
   - Các quan hệ ID được verifier kiểm tra và báo cáo rõ kết quả.
   - SQLite trung lập mở được, `PRAGMA integrity_check` trả về `ok`, `PRAGMA foreign_key_check` không có lỗi.
   - Mọi dataset rỗng đều được đối chiếu với dữ liệu nguồn và ghi nhận là empty dataset nếu nguồn thực sự không có bản ghi tương ứng.
   - Mọi limitation, orphan hoặc ngoại lệ đều được ghi rõ và có người chịu trách nhiệm đánh giá.
   - Không coi verifier PASS là bằng chứng rằng dữ liệu nghiệp vụ đã đầy đủ nếu source database không có dữ liệu để kiểm chứng.
### Phạm vi cần bổ sung ngoài năm dataset OPS 08

OPS 08 hiện không xuất các bảng `users`, `revoked_tokens`, `products`, `categories`, `ticket_notes`, `deletion_ledgers`, các file đính kèm, hay dữ liệu volume Operaton H2. Do đó “Exit Export OPS 08 thành công” **không đồng nghĩa** “đã bàn giao toàn bộ hệ thống”. Exit Manager phải phân loại từng mục sau và có quyết định rõ ràng (export riêng, tái tạo, chuyển giao có kiểm soát, hoặc không bàn giao kèm lý do):

| Thành phần | Hành động bàn giao/đánh giá |
|---|---|
| `products`, `categories` | Export dữ liệu tham chiếu để giải quyết `product_id`/`category_id` từ cases và knowledge |
| `users` | Chỉ chuyển thông tin tài khoản tối thiểu theo phê duyệt; không chuyển plaintext password; reset credentials cho bên nhận |
| `revoked_tokens` | Không chuyển token hoạt động; ghi nhận trạng thái phiên và buộc đăng nhập lại |
| `ticket_notes`, file đính kèm/object storage | Export theo retention/consent, giữ liên kết ticket và checksum |
| `deletion_ledgers` | Bàn giao sổ cái, trạng thái yêu cầu xóa và bằng chứng replay; bảo đảm dữ liệu đã xóa không bị tái tạo |
| Operaton BPMN/process data | Bàn giao BPMN/version, cấu hình và quyết định có cần chuyển H2 runtime/process instance hay migrate sang engine mới |
| Backup OPS 04 | Chuyển `.dump`, checksum, ledger snapshot và hướng dẫn restore qua kênh mã hóa |
| Runtime/config/monitoring | Bàn giao Compose file, image versions, sanitized env template, alert rules, DNS/TLS ownership; secrets bàn giao riêng |
| Audit/logs | Xác định phạm vi thời gian, integrity, quyền truy cập và retention |

Nếu yêu cầu hợp đồng định nghĩa các mục trên là dữ liệu phải export, phải tạo gói bổ sung và kiểm chứng riêng; không tự mở rộng endpoint OPS 08 mà không có thay đổi được phê duyệt.

## 4. Kiểm tra toàn vẹn và khả năng khôi phục

- So sánh counts giữa source inventory, manifest OPS 08, report verifier và các export bổ sung.
- Kiểm tra khóa liên kết trong gói OPS 08: mapping → case, citation → knowledge reference, knowledge revision/status → versions.
- Đối với bảng ngoài gói, kiểm tra riêng FK: `product_id`, `category_id`, ticket notes, deletion ledger, file metadata. Lập danh sách orphan/exception và người phê duyệt.
- Tính SHA-256 cho từng artifact; lưu manifest bàn giao có filename, size, hash, timestamp UTC, data owner và classification.
- Mở gói trên máy sạch/độc lập; nạp JSON vào SQLite trung lập. Không dùng Backend API/model làm công cụ duy nhất xác nhận export của chính Backend.
- Thực hiện restore rehearsal backup OPS 04 trên môi trường cô lập, không sử dụng database Production đang hoạt động. Kiểm tra DB query, schema, số lượng bản ghi, foreign key, ứng dụng smoke test và Deletion Ledger replay. Ghi nhận thời gian thực hiện, kết quả và ngoại lệ. Tham khảo [`disaster-recovery-drill.md`](./disaster-recovery-drill.md).
- Bên nhận xác nhận khả năng đọc, schema/format, checksum và danh sách ngoại lệ trước khi cutover.

## 5. Chuyển giao an toàn

1. Mã hóa artifact khi truyền và khi lưu (ví dụ kênh SFTP/object storage được tổ chức phê duyệt); truyền khóa giải mã qua kênh riêng.
2. Dùng least privilege, tài khoản transfer tạm thời, MFA và expiry. Ghi nhận người gửi/nhận, thời điểm, IP/transfer ID nếu chính sách cho phép.
3. Không đưa secret vào gói export, email thường, Git hoặc report. Bàn giao secrets qua secret manager/secure vault với owner mới; rotate ngay sau khi nhận.
4. Bàn giao runbook Production, sơ đồ kiến trúc, version matrix, quy trình OPS 04, lịch backup, retention, monitoring/alert, incident contacts, known issues và release artifact.
5. Thực hiện cutover DNS/traffic và chuyển quyền sở hữu domain, certificate, cloud project, registry, storage, repository, monitoring và billing theo change plan.
6. Bên nhận xác nhận bằng văn bản: artifact nhận đủ, SHA-256 khớp, đọc/nạp thành công, restore rehearsal đạt hoặc ngoại lệ đã được chấp thuận.

## 6. Thu hồi khóa và xóa dữ liệu tại nhà cung cấp

Chỉ thực hiện sau khi Data Owner/Legal/Security xác nhận đã nhận đủ dữ liệu và hết legal hold/retention cần thiết.

- Thu hồi API keys, OAuth grants, service accounts, deploy tokens, SSH keys, DB users, VPN access, cloud IAM roles, CI/CD secrets, webhook credentials và tài khoản nhà cung cấp.
- Rotate mọi secret đã chia sẻ trong giai đoạn bàn giao: JWT signing key, PostgreSQL password, Gemini/provider keys, TLS/private keys và credentials quản trị. Đảm bảo bên nhận vận hành bằng secret mới; không tái sử dụng secret của nhà cung cấp cũ.
- Thu hồi ADMIN/bootstrap account và tài khoản transfer tạm thời; invalidate sessions/tokens theo khả năng hệ thống.
- Nhà cung cấp xác định và xóa dữ liệu còn lại theo hợp đồng: primary DB, replicas, volumes, object storage, snapshots, backups, logs, caches, temp files, export staging và bản sao hỗ trợ. Xử lý backup theo chu kỳ retention nếu không thể xóa chọn lọc ngay; ghi ngày hết hạn và biện pháp ngăn truy cập.
- Với deletion ledger, bảo đảm yêu cầu xóa/thu hồi không bị đảo ngược khi restore hoặc import. Không xóa audit evidence mà pháp luật/hợp đồng yêu cầu lưu.
- Yêu cầu nhà cung cấp cung cấp chứng nhận xóa (certificate of destruction/deletion) ghi rõ phạm vi, phương thức, thời điểm, hệ thống/backup bị ảnh hưởng, ngoại lệ và người xác nhận.
- Kiểm tra sau thu hồi: credentials cũ bị từ chối, tài khoản nhà cung cấp không còn quyền, endpoint/transfer access đã đóng, và không còn bản sao không được phép.

## 7. Biên bản xác nhận thoát hệ thống (Exit Acceptance)

| Hạng mục | Bằng chứng bắt buộc | Trạng thái |
|---|---|---|
| Phê duyệt phạm vi & retention | Change/Exit request, legal hold decision | OPEN |
| Inventory hệ thống/dữ liệu | Signed inventory, source counts | OPEN |
| OPS 08 export | ZIP/JSON, HTTP evidence, SHA-256, verifier report | OPEN |
| Dữ liệu ngoài OPS 08 | Supplemental exports hoặc exception approvals | OPEN |
| Neutral import | SQLite artifact, integrity report | OPEN |
| OPS 04 backup/restore | Backup/checksum, restore drill report, ledger replay evidence | OPEN |
| Secure transfer | Transfer receipt, recipient acknowledgement | OPEN |
| Secrets/access revocation | Rotation/revocation records, negative access test | OPEN |
| Provider deletion | Certificate of deletion/destruction, backup expiry statement | OPEN |
| Final handover | Runbook, architecture/config (sanitized), known issues, acceptance signatures | OPEN |

> **Lưu ý:** Bảng trên là mẫu Exit Acceptance cho một lần bàn giao cụ thể. `OPEN` là trạng thái chưa có bằng chứng hoặc chưa được người có thẩm quyền xác nhận; không thay thế kết quả kiểm chứng kỹ thuật đã ghi trong CRM-99 verification report.

**Exit chỉ được đóng** khi mọi hạng mục bắt buộc đã PASS hoặc có ngoại lệ được Data Owner/Legal/Security phê duyệt bằng văn bản. Ghi rõ các dữ liệu còn lưu theo retention, ngày xóa dự kiến, owner và cơ chế kiểm soát. Không tuyên bố nhà cung cấp đã xóa dữ liệu nếu chưa có bằng chứng xác nhận.

## 8. Liên hệ runbook

- Triển khai, healthcheck, log, secret rotation: [`deployment-and-operations-runbook.md`](./deployment-and-operations-runbook.md).
- Backup/restore và DR drill OPS 04: [`disaster-recovery-drill.md`](./disaster-recovery-drill.md).
- Export và neutral verification OPS 08: [`ops08-exit-export-verification.md`](./ops08-exit-export-verification.md).

## 9. Historical CRM-125 evidence snapshot — 2026-12-17

This section preserves the earlier local export and Production configuration findings recorded on 2026-12-17. It is historical evidence and is superseded by the separate 2026-12-18 isolated DEMO verification in Section 10 for the latest OPS-08 test results. It does not replace the CRM-99 report or constitute Production acceptance.

### 9.1. OPS-08 export evidence

The local Docker Compose export was downloaded and independently checked using the neutral verifier.

| Dataset | Records |
|---|---:|
| `cases.json` | 0 |
| `knowledge_references.json` | 0 |
| `mappings.json` | 0 |
| `versions.json` | 1 metadata object |
| `audit_logs.json` | 8 |

The ZIP contained `manifest.json` and all five required datasets. ZIP CRC, JSON parsing and manifest counts passed. The neutral verifier returned `PASS` with exit code `0`. Its SQLite output passed `PRAGMA integrity_check` (`ok`) and had zero `PRAGMA foreign_key_check` violations.

Evidence artifacts are stored outside the Git repository under `%USERPROFILE%\songnhat-production\evidence\CRM-125`. Their hashes and detailed results are recorded in `ops08-exit-export-verification.md`.

**Interpretation:** this is a technical verification of the observed local export. The three principal business datasets are empty, so it does not demonstrate successful transfer of populated business/customer records.

### 9.2. Source inventory and export boundary

The observed database snapshot contained 18 public tables. In addition to the five OPS-08 datasets, it included operational data such as `system_controls`, `ai_usage_meters`, `ai_package_usage_meters`, `revoked_tokens`, `deletion_ledgers`, `revoked_entities`, `run_ingestion_batches`, `import_quarantine` and `users`.

The OPS-08 export endpoint does not independently export all of these tables or all runtime assets. Products, categories, ticket notes, attachments and Operaton process/runtime state also require explicit handover-scope decisions.

The observed source counts and export counts must be retained as separate inventories. Do not infer that an empty export dataset proves that all related information is absent from every external store.

### 9.3. Production overlay findings

The merged `docker-compose.yml` and `docker-compose.prod.yml` configuration rendered successfully without deploying or recreating containers.

| Item | Result |
|---|---|
| Compose project identity | `songnhat-copilot-production` |
| PostgreSQL image | `postgres:17` |
| Operaton image | Pinned to the locally verified digest |
| DB, DB-init, Backend, Operaton host ports | Not published |
| Frontend binding | `127.0.0.1:8080` |
| Named volume identities | Preserved in rendered configuration |

The inspected production environment file still contained a development-default PostgreSQL password and seed-admin password. HTTPS CORS was not configured, and an external TLS reverse proxy was not verified.

Therefore, the Production overlay validation is a configuration-rendering result only. It is not evidence of a deployed, externally accessible or security-accepted Production environment.

### 9.4. Exit acceptance status

| Acceptance item | CRM-125 status |
|---|---|
| Local OPS-08 export and neutral verification | PASS — technical scope only |
| Populated business-data handover | NOT VERIFIED |
| Supplemental export of out-of-scope data | OPEN |
| Production secret remediation | OPEN |
| HTTPS ingress / TLS | OPEN |
| Actual Production deployment | NOT PERFORMED |
| Production smoke tests | NOT VERIFIED |
| OPS-04 restore rehearsal and measured RTO/RPO | NOT VERIFIED |
| Recipient transfer acknowledgement | OPEN |
| Provider deletion evidence | OPEN |

**CRM-125 conclusion:** local OPS-08 technical verification and Production Compose rendering passed. Full data handover, Production readiness, disaster-recovery objectives and final Exit Acceptance remain open. No exit or provider-deletion claim may be made from these results alone.

## 10. CRM-125 isolated DEMO Exit Export verification — 2026-12-18

This section records the subsequent OPS-08 verification using an isolated DEMO database. It is separate from the historical 2026-12-17 snapshot in Section 9.

### 10.1. Test environment and isolation

- Database: `songnhat_ops08_verify`.
- Environment: isolated DEMO verification environment.
- The existing `songnhat_copilot` application database was not used as the test database.
- The isolated DEMO database was retained after verification.
- The temporary verification Backend container was stopped successfully after testing.

This verification does not establish Production acceptance, full-system recovery, or completion of a real customer-data handover.

### 10.2. Export and verification results

The authenticated admin endpoint `GET /api/v1/admin/exit-export?format=zip` returned the ZIP export successfully.

| Dataset | Exported entries |
|---|---:|
| `cases.json` | 19 |
| `knowledge_references.json` | 38 |
| `mappings.json` | 19 |
| `versions.json` | 1 metadata object |
| `audit_logs.json` | 78 |

The 78 exported audit entries consist of 59 persisted audit records and 19 serialized Copilot package telemetry entries. This is not equivalent to 78 rows in the database `audit_logs` table.

The independent verifier `scripts/verify_exit_export.py` completed with `PASS` and exit code `0`.

Additional checks:

- Unique case, knowledge and package identifiers: passed.
- Ticket and citation references: passed.
- Knowledge version coverage: passed.
- SQLite `PRAGMA integrity_check`: `ok`.
- SQLite `PRAGMA foreign_key_check`: no violations.
- Imported SQLite tables: `audit_logs`, `cases`, `knowledge_references`, `mappings`, `versions`.

The verifier does not assert every reference to tables outside the five exported datasets. Product/category references and polymorphic audit resource references remain outside its asserted foreign-key scope.

### 10.3. Evidence artifacts

Evidence is stored outside the Git repository:

`%USERPROFILE%\songnhat-production\evidence\CRM-125`

| Artifact | SHA-256 |
|---|---|
| `CRM125-DEMO-exit-export-20261218_053021.zip` | `0219DF67424D3B997401E6E0AA35B02E7D3EAA39BBD68DB895A0C1A58406FEBF` |
| `CRM125-DEMO-neutral-20261218_053343.sqlite3` | `E765B5E7E8333AB46B32D3F5F7C34EFD5898CC2DFACED507D6FD69F9574F5C2E` |
| `CRM125-DEMO-verification-20261218_053343.json` | `EBFB7BE7A626076D6D6283C04CBE567DF031483ADF6167081EAA272DA0C7267D` |

### 10.4. Exit acceptance interpretation

The 2026-12-18 test demonstrates that the five OPS-08 datasets could be exported from the isolated DEMO database and independently imported and checked.

It does not demonstrate:

- Production export or Production acceptance.
- Completeness of all customer or business data.
- Transfer of users, revoked tokens, deletion ledgers, products, categories, ticket notes, attachments or external file storage.
- Transfer or restoration of Operaton H2 runtime/process state.
- Full-system disaster recovery or measured RTO/RPO.
- Recipient acceptance, provider access revocation or provider deletion.

The five-dataset ZIP must therefore be treated as a logical Exit Export artifact, not as a complete system backup or a complete exit/handover package.

Final Exit Acceptance remains subject to the approvals, supplemental exports, OPS-04 restore rehearsal, secure transfer, recipient acknowledgement, access revocation and deletion evidence defined in Sections 1–8.

## 11. OPS-04 restore rehearsal evidence update — 2026-12-18

The OPS-04 isolated rehearsal recorded in [CRM-99 verification report](./CRM-99-verification-report.md), Section 12, achieved technical PASS for the tested custom-format PostgreSQL backup/restore and one synthetic `KNOWLEDGE_PASSAGE / WITHDRAW` deletion-ledger replay.

The restore target was the isolated DEMO/test database `songnhat_ops04_test`; neither `songnhat_copilot` nor `songnhat_ops08_verify` was used as a restore target. The same synthetic ledger was replayed twice. After the second replay, the database still contained one completed ledger, one matching revoked entity, and one withdrawn passage. Five FK constraints were validated and five corresponding orphan checks returned zero.

This is technical rehearsal evidence only. It does not close the Exit Acceptance checklist in Section 7, establish Production recovery, prove external cache invalidation, or satisfy recipient acknowledgement, secure transfer, access revocation, provider deletion, full-system recovery or formal RTO/RPO acceptance. Keep the relevant Exit Acceptance items OPEN until their separate evidence and authorized approvals exist.

## 12. CRM-125 Production OPS-08 Exit Export verification — 2026-12-18

This section records the Production export verification. It supplements, and does not replace, the earlier isolated DEMO evidence in Section 10.

**Environment:** Production Docker Compose; database `songnhat_copilot`.

**Endpoint:** `GET /api/v1/admin/exit-export?format=zip`.

### 12.1. Exported dataset counts

| Dataset | Exported records | Result |
|---|---:|---|
| `cases.json` | 19 | PASS |
| `knowledge_references.json` | 38 | PASS |
| `mappings.json` | 19 | PASS |
| `versions.json` | 1 metadata object | PASS |
| `audit_logs.json` | 90 | PASS |

The audit count represents exported entries, including package telemetry where applicable; it is not necessarily the physical PostgreSQL `audit_logs` row count.

### 12.2. Independent verification

| Check | Result |
|---|---|
| Neutral verifier | PASS |
| Process exit code | 0 |
| Case, knowledge and package IDs unique | PASS |
| Ticket links valid | PASS |
| Citation-to-passage links valid | PASS |
| Citation ID lists match | PASS |
| Knowledge versions covered | PASS |
| SQLite `PRAGMA integrity_check` | `ok` |
| SQLite `PRAGMA foreign_key_check` | 0 violations |

### 12.3. Production evidence

Evidence directory: `evidence/CRM-125/`.

| Artifact | File / value |
|---|---|
| Production ZIP | `CRM125-PRODUCTION-exit-export.zip` |
| SHA-256 | `82EF6DD907658E800F1E65B31FE89DD23BE43B54B2AB5D636A8181A677DB5984` |
| Neutral SQLite | `CRM125-PRODUCTION-neutral.sqlite3` |
| Verification report | `CRM125-PRODUCTION-verification.json` |

### 12.4. Interpretation and remaining handover work

**Production OPS-08 technical verification: PASS.** All five required datasets contain records and the independent verifier and SQLite checks passed.

This does not establish a complete system handover. The export does not include every operational table, user/access state, attachments, external files or Operaton runtime state. Product/category references and polymorphic audit resource references also remain outside the verifier's asserted foreign-key scope.

The Exit Acceptance items in Section 7 remain OPEN until their separate evidence and authorized approvals exist, including supplemental data exports, secure transfer, recipient acknowledgement, access revocation, provider deletion and formal recovery acceptance.

### Latest isolated restore execution — 2026-12-18

A separate OPS-04 restore execution was completed using container `crm125-ops04-restore-test`, database `songnhat_copilot`, and PostgreSQL role `postgres`. This was an isolated test container, not Production.

- Backup checksum and `pg_restore --list`: PASS.
- Restore script: PASS, exit code 0; reported duration 2 seconds.
- Restored state: 18 tables, 38 knowledge passages, 19 tickets.
- Synthetic deletion-ledger replay: `SYNCED=1; REPLAYED=1; AFFECTED_TARGETS=1`.
- Passage `050b813f-b10e-59d3-a454-4b366c5c7541` (`SD700-UM-V3`) was withdrawn and its ledger reached `COMPLETED`.
- All five restored FK constraints had `convalidated=true`.

No separate orphan-row scan or second replay was performed in this latest execution. The reported duration is not an end-to-end Production RTO measurement. No Production database was restored or modified.

## 13. CRM-125 startup, SEC-08 and handover status — 2026-12-18

### 13.1. Isolated startup verification

The crm125-smoke Compose project was freshly started with one docker compose up -d --build command using an isolated environment file and override.

- Backend: healthy.
- Frontend: healthy.
- PostgreSQL: healthy.
- Camunda: healthy.
- db-init: exited with code 0, as expected for a one-shot initialization service.

This is isolated startup evidence, not a Production restart test.

### 13.2. SEC-08 isolated Kill-Switch drill

The isolated backend was used to authenticate, read the initial enabled state, disable AI generation, verify that an AI analysis request was blocked with HTTP 503, re-enable AI generation, and confirm the final enabled state.

The blocked response body was not captured, and a separate audit-log export was not inspected. No Production Kill-Switch change was performed.

### 13.3. Handover checklist

- [x] OPS-08 Production Exit Export and neutral verification.
- [x] OPS-04 isolated backup restore and synthetic deletion-ledger replay, subject to documented limitations.
- [x] Fresh isolated Compose startup.
- [x] SEC-08 isolated Kill-Switch disable/block/re-enable drill, subject to documented limitations.
- [ ] Monitoring dashboard and alert ownership confirmed.
- [ ] On-call rota and escalation contacts confirmed.
- [ ] Off-host backup evidence and retention ownership confirmed.
- [ ] Handover receiver identified and access verified.
- [ ] Operational walkthrough completed.
- [ ] Formal handover sign-off recorded.

Handover is not complete until the remaining operational ownership, walkthrough, and sign-off items are evidenced.

### 13.4. Production safety boundary

No Production restart, restore, or Kill-Switch toggle was performed as part of the isolated startup and SEC-08 drill. Local test environment files and credentials must remain uncommitted.
