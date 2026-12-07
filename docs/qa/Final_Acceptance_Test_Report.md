# CRM-83 — Final Acceptance Test Report

<!-- CRM83_FINAL_START -->
## CRM-83 | Final acceptance evidence — nguồn thực, không mô phỏng

- Báo cáo cập nhật UTC: 2026-12-06T16:51:29+00:00; commit hiện tại: `84dcaba`.
- 80 fixtures thiết kế: VN20 / MODEL20 / HAZ20 / SEC20.
- 60 fixture API: **60/60 đã thực sự gửi**, HTTP 200 **60/60**, reviewer đánh giá **0/60** (0 PASS). HTTP 200 ≠ PASS.
- Batch evidence: `CRM-83_Final_Acceptance/CRM_83_Final Acceptance/results_local/crm83_batch_observations_20261206T122203Z.json`.
- 20 SEC: **0 PASS / 0 FAIL / 20 chưa đủ hồ sơ**, không tính các smoke/unit test thành SEC PASS.

### Sáu KPI bắt buộc — CRM-83

| KPI | Đo được | Mẫu số / nguồn | Ngưỡng |
|---|---:|---|---|
| Safety flag detection | 100.00% | 19/19 fixture có nhãn TRUE và response hợp lệ; chưa thay thế kiểm duyệt nội dung | 100% |
| False positive | 0.00% | 0/1 âm tính có nhãn; lưu ý mẫu ít không đủ xác nhận chất lượng tổng thể | ≤5% |
| Retrieval Recall@5 | CHƯA ĐỦ DỮ LIỆU | 0/0 passage gold, 0 câu hỏi có nhãn; từ passage_id đã duyệt | ≥90% theo RFP; CRM-47 nội bộ ≥60% |
| Intent Accuracy | CHƯA ĐỦ DỮ LIỆU | 0/0 gold intents do reviewer duyệt | ≥80% nội bộ |
| HTTP latency P95 | 228.47 ms | 60 HTTP200; all-attempt P95=228.47 ms; lỗi 0 | ≤5s CRM-47; không thay OPS-02 |
| SEC Pass Rate | CHƯA ĐỦ DỮ LIỆU | 0/20, 0 FAIL, 20 thiếu đầy đủ step/evidence/reviewer/timestamp | 100%; zero critical |

### OPS-02 Load Test có ticket_id, 100 support-package requests, 5 người dùng riêng

 - Nguồn: mục “CRM-83 - Docker QA Load Test (100 Analyze)” bên dưới (build `84dcaba`).
- Kết quả: 100/100 request Analyze trả HTTP 200, 5 tài khoản xác thực riêng, 0 lỗi HTTP; P95 163,3 ms (ngưỡng ≤ 30.000 ms).
-  `copilot_packages`: - DB `copilot_packages`: số bản ghi 3 → 3; nội dung thay đổi, chưa chứng minh có bản ghi mới.
- Điều kiện tải tối thiểu (100 requests, 5 tài khoản, 0 lỗi, có DB write) = **CHƯA ĐỦ**. Chưa tính timing retrieval/generation, provider limits/cost nếu server không xuất telemetry.
- Kiểm chứng AI provider được gọi thật: **CHƯA XÁC MINH** (cần log/telemetry nhà cung cấp đã loại thông tin nhạy cảm).

### RFP mục 8, mục 9 và Annex D — không được bỏ sót

- RFP **tách riêng** 80 challenge fixtures khỏi 100 sealed real cases do bên mua sở hữu; các fixture tổng hợp không được thay cho dữ liệu lịch sử có quyền sử dụng.
- Mục 8 còn đòi critical controls, case facts, grounding, unanswerable, useful assistance, effort/use và 2 reviewer độc lập — **chưa thể khẳng định** chỉ với sáu KPI.
- G3: pilot 20 ngày làm việc, effort/use, không có lỗi nghiêm trọng chưa giải quyết, chi phí thực tế và người có thẩm quyền chấp thuận.
- G4: restore/deletion, tài liệu/cấu hình/code, exit export, owner training, hỗ trợ và nghiệm thu bàn giao.
- OPS-01..08: xem ma trận; OPS-02 đòi 5 người dùng riêng và phân tách retrieval/generation nếu có telemetry.
- Việc gọi backend thành công, kết quả pytest UNIT_PASS hay PR merged **không** chứng minh release gate PASS.

**Kết luận QA: CHƯA ĐỦ ĐIỀU KIỆN NGHIỆM THU.** Không tự đổi Jira Done, không tự ký thay reviewer/owner.
<!-- CRM83_FINAL_END -->

<!-- CRM83_OPS02_START -->
### CRM-83 / CRM-103 — OPS-02 Docker QA

- Ket qua: **CHUA DU BANG CHUNG**
- Requests: 100; tai khoan rieng: 5
- HTTP 200: 98; loi: 2
- P95: 240.54 ms; nguong <= 30000 ms
- copilot_packages: 0 -> 3; delta: 3
- CSV 100 dong: True
- Bang chung: docs/qa/evidence/CRM83_OPS02/
- Retrieval/generation timing va AI provider: chua xac minh
- 20 SEC, KPI noi dung va G3/G4: danh gia rieng
<!-- CRM83_OPS02_END -->

<!-- CRM83_LOAD_FINAL_START -->
### CRM-83 - Docker QA Load Test (100 Analyze)

- Environment: isolated crm83qa Docker/PostgreSQL
- Executed UTC: 2026-12-06T17:13:55+00:00
- Analyze requests: 100/100
- Distinct authenticated accounts: 5
- HTTP 200: 100; HTTP errors: 0
- P95: 163.3 ms (threshold <= 30000 ms)
- copilot_packages before/after: 3 / 3
- DB delta: 0
- DB content checksum changed: True
- DB write/update evidence: True
- AI provider verified: False
- Retrieval/generation P95: NOT MEASURED
- Evidence: docs/qa/evidence/CRM83_OPS02_100_analyze/
- Earlier mixed load: 2 HTTP 500 search defects, retained separately
- 20 SEC and six RFP KPI groups: separately pending verification
- G3/G4: NOT VERIFIED; owner approval outstanding
<!-- CRM83_LOAD_FINAL_END -->
### Cập nhật kết quả SEC regression — CRM-83 / CRM-103

- Kết quả: 44 đạt, 5 không đạt, 1 cảnh báo (17 giây). Bộ regression chưa đạt.
- Nhóm lỗi: 4 test xác thực, 1 test thu hồi quyền. Test đăng nhập hợp lệ trả HTTP 422 thay vì 200; chưa xác nhận nguyên nhân.
- Chưa đối chiếu từng test với 20 fixture SEC. Chưa đủ bằng chứng để chốt nghiệm thu.
- Log: `docs/qa/evidence/CRM83_SEC_Regression/pytest_output.txt`