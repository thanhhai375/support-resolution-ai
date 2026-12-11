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
