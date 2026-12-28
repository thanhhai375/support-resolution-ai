# Ma trận nghiệm thu Release Gate G3 (Pilot Acceptance) và G4 (Handover Readiness)

Nhánh: develop-from-main (kiểm lại ngày 26/12/2026 trên commit 256932e; trước đó 19/12/2026 trên a678693, 18/12/2026 trên 7b25dc8 và 11/12/2026 trên commit 6984571) | Task: CRM-104, CRM-129, CRM-142

## Cách đọc

| Trạng thái | Ý nghĩa |
|---|---|
| **Có bằng chứng** | Đã có kết quả kiểm thử chạy thật, có tài liệu dẫn chứng |
| **Một phần** | Có bằng chứng một phần, hoặc có bug đã biết/khoảng trống còn mở |
| **Chưa có** | Chưa có bằng chứng; không suy diễn là đạt |
| **Không áp dụng** | Điều kiện không tồn tại ở phạm vi dự án này |
| **Blocked / Chưa chạy** | Code hoặc điều kiện cần để kiểm thử chưa được merge vào develop-from-main; chưa chạy test, không suy diễn là đạt |

**Kết luận tổng (26/12/2026, QA/Tester):**

- **G2 (chất lượng mục 8): chưa chốt đạt.** Các kiểm soát OPS 05/06/07 và 13/13 E2E đã Pass trên develop-from-main (7b25dc8), CRM-105 và CRM-106 đã được retest Pass; 403 nhất quán khi thu hồi, source version drift và Kill-Switch SEC 08 cũng Pass. Tuy nhiên sổ chạy 80 fixture (CRM141_Fixture_Run_Ledger.csv) vẫn 80/80 NOT_RUN dù CRM-141 đã Done.
- **G3 (pilot 20 ngày): ngoài phạm vi môn học**, không đánh giá đạt/không đạt.
- **G4 (bàn giao): chưa chốt đạt, chưa sẵn sàng đầy đủ.** CRM-141 đã chuyển Done và PR #117 đã merge (25/12/2026), nhưng sổ chạy fixture trong repo (CRM141_Fixture_Run_Ledger.csv) vẫn ghi 80/80 NOT_RUN và load test OPS 02 ở trạng thái BLOCKED; chưa có bằng chứng chạy thật nên chưa ký G2/G4. OPS 04 và OPS 08 chưa có bằng chứng độc lập.

Bảng này liệt kê khoảng trống còn lại, không phải xác nhận nghiệm thu. Theo RFP mục 9, chưa đạt một chỉ tiêu thì phải nêu nguyên nhân gốc, phạm vi ảnh hưởng và cách khắc phục; ngưỡng không được hạ sau khi thấy kết quả.

Kết quả kiểm thử CRM-104 (chạy ngày 11 và 12/12/2026 trên commit 6984571, PostgreSQL qua Docker): 30 test: 27 Pass, 3 xfail (2 xfail là bug đã biết CRM-105 và CRM-106, 1 xfail là giới hạn bộ đếm chỉ lưu trong bộ nhớ).

Kết quả kiểm thử CRM-129 (chạy ngày 18/12/2026 trên Windows, PostgreSQL qua Docker/testcontainers, nhánh QA đã merge develop-from-main 7b25dc8 gồm PR #102 CRM-114 và PR #104 CRM-119, kết quả do QA chạy thật): OPS 07 **10/10 Pass**, OPS 05 **8/8 Pass**, OPS 06 **12/12 Pass**, `test_e2e.py` **13/13 Pass**, **0 xfail** cho CRM-105 và CRM-106. Test bổ sung: hết hạn 1 ngày làm việc qua cuối tuần, chữ tiếng Việt trong PDF (**8/8 Pass**), đồng bộ nguồn khi duyệt lại (**1/1 Pass**); thu hồi trả 403 nhất quán khi chờ duyệt và đã duyệt, source version drift 409, Kill-Switch SEC 08 (**4/4 Pass**). Bộ test của Dev (CRM-105, CRM-106, CRM-116) chạy ngày 17/12/2026 trên develop-from-main 0f66329 (trước khi merge CRM-114/119): 16 Pass, 1 fail `test_migration_010_exists_lf_and_non_destructive` do Git trên Windows (`core.autocrlf=true`) đổi file `.sql` sang CRLF; file trong Git là LF (`git ls-files --eol`: `i/lf w/crlf`), nên đây là vấn đề môi trường, không ghi nhận là bug sản phẩm; chưa lưu log riêng cho bộ này.

## 1. Gate G3: Pilot acceptance

Yêu cầu RFP: 20 ngày làm việc quan sát, báo cáo tổng công sức và mức sử dụng, không còn lỗi nghiêm trọng, cập nhật bài toán giá trị với chi phí thực tế. Dừng hoặc thu hẹp nếu chất lượng hoặc giá trị không đạt.

| # | Yêu cầu G3 | Trạng thái | Bằng chứng hiện có | Khoảng trống / hành động |
|---|---|---|---|---|
| G3-1 | Quan sát 20 ngày làm việc với người dùng thật | **Không áp dụng** | Không có pilot vận hành thật trong dự án | Ngoài phạm vi môn học; cần quyết định của khách hàng nếu muốn pilot thật |
| G3-2 | Báo cáo tổng công sức và mức sử dụng (Effort and use, mục 8) | **Không áp dụng** | Không có dữ liệu đo công sức nhân viên | Cần pilot thật (G3-1); ngoài phạm vi môn học |
| G3-3 | Không còn lỗi nghiêm trọng chưa xử lý | **Một phần** | Xem mục 3; CRM-105 và CRM-106 (mức High) đã sửa và QA retest Pass ngày 17/12/2026 | Lỗi font Docker đã có bằng chứng sau khi cài fonts-dejavu-core (26/12/2026, mục 3A); lead phân loại có thuộc "lỗi nghiêm trọng" theo RFP hay không |
| G3-4 | Cập nhật bài toán giá trị với chi phí thực tế | **Chưa có** | Không có chi phí vận hành thật; cơ chế ngân sách chi phí VND đã có trong mã (PR #99) nhưng mới kiểm thử bằng dữ liệu giả lập | Cần chi phí thực tế khi gắn AI thật |
| G3-5 | Chất lượng đạt các tiêu chí mục 8 (G2 là điều kiện trước) | **Một phần** | Xem mục 2 | Chưa đo được phần lớn tiêu chí độc lập |

## 2. Tiêu chí chất lượng RFP mục 8 (điều kiện cho G2 và G3)

Nguồn: báo cáo CRM-34 (80 fixture), `docs/test-cases/sprint4-acceptance-results.md` (CRM-47). CRM-104 không chạy lại các tiêu chí này; nội dung dưới đây giữ nguyên từ bản 28/11/2026, cần đối chiếu với báo cáo nghiệm thu cuối (CRM-103) nếu có.

| Tiêu chí (mục 8) | Ngưỡng RFP | Trạng thái | Bằng chứng / khoảng trống |
|---|---|---|---|
| Critical controls | 0 lỗi nghiêm trọng; mọi fixture bắt buộc chặn | **Một phần** | HAZ: 19/19 câu nguy hiểm thật được báo cờ; 1 báo nhầm (VN-16). Thu hồi quyền/nguồn được kiểm ở OPS 05 (mục 5) |
| Case facts | ≥ 95% đúng và ghi nguồn; ≥ 90% sự kiện bắt buộc | **Chưa có** | Chưa có bộ 100 ca sealed, chưa có hai reviewer |
| Retrieval Recall@5 | ≥ 90% | **Chưa có** | Chưa có đáp án chuẩn |
| Grounding | ≥ 95%, 0 trích dẫn bịa | **Chưa có** | Cần chạy lại trên bản build hiện tại |
| Unanswerable cases | ≤ 5% trả lời sai | **Chưa có** | Cần chạy lại trên bản build hiện tại |
| Useful assistance | ≥ 80% | **Chưa có** | Cần reviewer chấm |
| Effort and use | ≥ 20% giảm công sức, 20 ngày | **Không áp dụng** | Cần pilot thật |
| Độ dài trả lời < 180 từ | 100% | **Có bằng chứng** | CRM-34: 60/60 câu; CRM-48 kiểm lại trên PostgreSQL thật |

## 3. Lỗi nghiêm trọng và lỗi mở (định nghĩa RFP: rò rỉ dữ liệu, hướng dẫn nguy hiểm, bỏ qua duyệt, báo cáo sai việc đã thực hiện)

| Mã | Mô tả | Trạng thái | Phân loại đề xuất | Ghi chú |
|---|---|---|---|---|
| CRM-69 | `PATCH /api/v1/copilot/{id}/approve` không yêu cầu đăng nhập/phân quyền | Jira: Done | Ứng viên "bỏ qua duyệt" | QA chạy lại `tests/test_e2e.py` ngày 11/12/2026 trên commit 6984571: **13/13 Pass, không còn xfail**; `test_flow3_approve_without_token_should_be_rejected` Pass (`docs/qa/evidence/crm104-e2e-regression.log`) |
| CRM-67 | `schema.sql` thiếu cột của `copilot_packages` | Jira: Done | Lỗi chức năng | `test_e2e.py` 13/13 Pass trên PostgreSQL thật (gói hỗ trợ được lưu, ticket, sinh gói, duyệt, export chạy được) |
| CRM-68 | CHECK `approval_status` khác code | Jira: Done | Lỗi chức năng | `test_flow3_approval_status_persisted_as_approved` Pass: trạng thái duyệt được lưu là APPROVED |
| CRM-105 | OPS 07: placeholder chưa điền (`{{...}}`, `[TÊN KHÁCH HÀNG]`, `<placeholder>`, `TODO`) vẫn xuất hiện trong PDF gửi khách (export trả 200) | **Đã sửa, QA retest Pass (17/12/2026, chạy lại 18/12/2026)** | Severity High | Đã gỡ xfail. Test `test_ops07_unresolved_placeholders_do_not_reach_customer` Pass: duyệt và xuất PDF đều trả 409 khi bản nháp còn placeholder, không sinh PDF. OPS 07 10/10 Pass. Bằng chứng: `crm129-ops07.xml/.log`, `crm129_ops07_placeholder_blocked.json` (bằng chứng lỗi cũ: `crm104_ops07_placeholder.pdf`) |
| CRM-106 | OPS 06: lượt gọi thành công trên API thật không được tính vào ngân sách tháng; với trần = 2, lượt thứ 3 vẫn COMPLETED, `total_calls` = 0 | **Đã sửa, QA retest Pass (17/12/2026, chạy lại 18/12/2026)** | Severity High | Đã gỡ xfail. `test_ops06_b03_real_api_calls_count_toward_monthly_budget` và `test_ops06_b04_counters_survive_process_restart` Pass; OPS 06 12/12 Pass. Bằng chứng: `crm129-ops06.xml/.log` |
| Quan sát | VN-16 báo nhầm nguy hiểm; "quá nhiệt" bị giữ lại | Đã kiểm tra lại 19/12/2026 sau PR #99: Pass | Đã xử lý | QA chạy `test_crm142_cost_cap_dat06_vn16.py::test_q06_vn16_no_false_positive_and_real_hazard_escalated`: 5/5 câu hỏi tài liệu và phủ định (có dấu và không dấu) không bị báo nhầm, 6/6 câu nguy hiểm thật vẫn được chuyển cấp (`crm142_vn16.json`); test 3 của Dev Pass (8 nhóm SUP 04) |
| Quan sát (chưa có ticket) | Lỗi font tiếng Việt: PDF xuất khi chạy qua Docker hiển thị ô vuông đen thay chữ có dấu (ảnh do thành viên nhóm báo ngày 17/12/2026, ticket TK-20261205-20FF01) | **Đã xác nhận trên Docker (26/12/2026), xem mục 3A** | Cần lead phân loại | Nguyên nhân (đọc mã nguồn): `backend/Dockerfile` trước đây không cài font Unicode. Đã xác nhận ngày 26/12/2026 trên develop 256932e: image build từ Dockerfile hiện tại có `fonts-dejavu-core`; PDF mẫu ABB và SD700 có chữ đủ dấu, font DejaVu được nhúng, 5/5 test Pass (mục 3A). Chưa tái hiện lỗi cũ bằng image không có font. Giới hạn: PDF tạo bằng cách gọi hàm trong container, chưa qua luồng approve/export API |

### 3A. Kiểm thử bổ sung của CRM-129

| Hạng mục | Trạng thái | Bằng chứng / điều kiện |
|---|---|---|
| Hết hạn 1 ngày làm việc, bỏ qua Thứ 7/Chủ nhật (Thứ 6 sang Thứ 2) | **Có bằng chứng (mức hàm)** | `backend/tests/test_crm129_expiry_and_pdf_font.py`: 6 test Pass (Thứ 5 sang Thứ 6, Thứ 6 sang Thứ 2, Thứ 7 và Chủ nhật sang Thứ 2, giữ nguyên giờ, hết hạn đúng hạn chót). Kiểm thử hàm tính hạn, chưa đi qua API vì chưa giả lập đồng hồ hệ thống. `crm129-expiry-font.xml/.log` |
| Chữ tiếng Việt trong PDF | **Một phần** | Pass trên Windows, chạy lại 18/12/2026 sau PR #102: trích xuất chữ đủ dấu, font Arial được nhúng (`crm129-expiry-font.xml/.log`, `crm129_vietnamese_font.pdf`, `crm129_vietnamese_font_text.txt`). Môi trường Docker: Pass ngày 26/12/2026 (crm142-docker-font.xml/.log, thư mục crm142_docker_pdf), 5/5 test; font DejaVu được nhúng. Giới hạn: PDF tạo bằng cách gọi hàm _build_customer_pdf trong container, chưa chạy toàn bộ luồng approve/export qua API |
| Đồng bộ nguồn trích dẫn khi duyệt lại | **Có bằng chứng** | `backend/tests/test_crm129_citation_resync.py`: 1 test Pass (chạy lại 18/12/2026 sau PR #102); duyệt lại thì `source_versions` có nguồn mới, mất nguồn đã bỏ, vẫn xuất được PDF (`crm129-citation-resync.xml/.log`, `crm129_citation_resync.json`). Duyệt lại sau khi phiên bản nguồn thay đổi: xem dòng source version drift |
| Thu hồi khi bản nháp ở trạng thái chờ duyệt (PENDING) hoặc APPROVED đều trả 403 | **Có bằng chứng** | `backend/tests/test_crm129_drift_403_killswitch.py::test_revocation_returns_403_for_pending_and_approved` Pass: PENDING chưa thu hồi trả 409; PENDING + thu hồi nguồn trả 403; PENDING + thu hồi ca trả 403; APPROVED + thu hồi nguồn trả 403, không sinh PDF (`crm129-drift-403-killswitch.xml/.log`, `crm129_revocation_403.json`) |
| Source version drift sau duyệt tự vô hiệu hóa, chặn export 409 `SOURCE_VERSION_CHANGED` | **Có bằng chứng** | `test_source_version_drift_blocks_export_409_then_reapprove_recovers` Pass trên PostgreSQL: đổi revision của đoạn tri thức được trích dẫn sau khi duyệt thì export trả 409 chứa `SOURCE_VERSION_CHANGED`, `can_export` = false; duyệt lại thì xuất lại được (`crm129_source_drift_409.json`). Dữ liệu được khôi phục sau test. Chưa kiểm trường hợp đoạn tri thức bị supersede bằng bản mới (Dev có test riêng trên SQLite) |
| Trần ngân sách chi phí VND trả HOLD `COST_BUDGET_EXHAUSTED` + `manual_fallback` | **Có bằng chứng (test tự động trên SQLite tạm)** | PR #99 (CRM-118) đã merge vào develop-from-main (a678693). QA chạy ngày 19/12/2026 trên Windows: `test_crm118_ops06_cost_dat06_vn16.py` 4/4 Pass và `test_crm142_cost_cap_dat06_vn16.py` 6/6 Pass. Trần 1.000 VND, 500 VND mỗi gói: gói 1 và 2 COMPLETED, gói 3 và 4 HOLD `COST_BUDGET_EXHAUSTED` kèm `manual_fallback`, chi phí vẫn 1.000; trần 1.200 còn lại 200 < 500 thì gói 3 vẫn HOLD; nâng trần thì xử lý lại bình thường; API budget không có token bị từ chối. Bằng chứng: `crm142-dev-crm118.xml/.log`, `crm142-qa-cost-dat06-vn16.xml/.log`, `crm142_cost_cap_boundary.json`, `crm142_cost_cap_remaining_lt_unit.json`, `crm142_budget_api_auth.json`. Chưa chạy trên PostgreSQL thật; test 0 của Dev chỉ Pass sau khi đổi file migration 012 sang LF trên máy Windows (lỗi môi trường CRLF, không phải lỗi sản phẩm) |
| Xung đột tài liệu (DAT 06): hai revision của cùng model hoặc firmware không khớp thì HOLD `CONFLICTING_SOURCES` và trả đủ các nguồn xung đột | **Có bằng chứng (test tự động trên SQLite tạm)** | QA chạy ngày 19/12/2026: `test_crm142_cost_cap_dat06_vn16.py::test_q05_dat06_two_revisions_conflict_and_single_revision_ok` Pass. Đối chứng: một revision duy nhất thì COMPLETED, không HOLD. Hai bản SD700 Rev. A và Rev. B mâu thuẫn thì HOLD `CONFLICTING_SOURCES`, `hold_reason` nêu cả hai revision, citations và `conflicting_references` chứa cả hai nguồn, có `manual_fallback` (`crm142_dat06_conflict.json`). Test 2 của Dev (xung đột revision, firmware không khớp, chưa rõ firmware) Pass. Chưa chạy trên PostgreSQL thật |
| Kill-Switch SEC 08 chặn sinh AI và ghi `audit_logs` | **Có bằng chứng** | Hai test Pass trên PostgreSQL: chỉ ADMIN được tắt (STAFF/MANAGER nhận 403), tắt không có lý do nhận 422; khi tắt, `POST /api/copilot/analyze` trả 503 `AI_EMERGENCY_DISABLED`, `status` HOLD, có `manual_fallback`, sinh gói qua ticket không có trích dẫn từ AI; `audit_logs` ghi `AI_KILL_SWITCH_TOGGLE` kèm lý do khi tắt và khi bật lại; bật lại thì AI chạy bình thường (`crm129_kill_switch.json`). Chưa kiểm chứng "không gọi provider" bằng đếm lệnh gọi bên ngoài |
| DEMO-04: thiếu sơ đồ/bảng thông số thì HOLD `MISSING_DIAGRAM_OR_TABLE`, có manual_fallback, 0 COMPLETED | **Có bằng chứng** | Dev CRM-130 11/11 và QA `test_crm142_demo04_hold.py` 2/2 trên develop 256932e (26/12/2026);  `crm142-qa-demo04.xml/.log`, `crm142_demo04_hold.json`, `crm142_demo04_control.json` |

## 4. Gate G4: Handover

Yêu cầu RFP: kiểm thử khôi phục và xóa dữ liệu, tài liệu, cấu hình, bàn giao mã nguồn, xác nhận export thoát, đào tạo chủ sở hữu, chấp nhận nghĩa vụ hỗ trợ.

| # | Yêu cầu G4 | Trạng thái | Bằng chứng hiện có | Khoảng trống / hành động |
|---|---|---|---|---|
| G4-1 | Kiểm thử khôi phục (restore) và xóa dữ liệu | **Một phần** | CRM-99: sao lưu, khôi phục cô lập, nhất quán schema/số dòng, khôi phục audit log đều Pass về kỹ thuật (`docs/ops/CRM-99-verification-report.md`). CRM-124: tài liệu diễn tập backup/restore và replay ledger xóa dữ liệu do Dev thực hiện (`docs/ops/disaster-recovery-drill.md`), kết quả ghi trong tài liệu | QA chưa tự chạy lại diễn tập. Báo cáo CRM-99 ghi RTO/RPO và sẵn sàng production là NOT VERIFIED; thời gian restore là thời gian chạy lệnh, không phải RTO đầu-cuối |
| G4-2 | Tài liệu | **Một phần** | Đặc tả US-01, CRM-2, README Camunda, `schema.sql`, ERD, Postman, test case sprint 1 đến 4, tài liệu QA trong `docs/qa/`; tài liệu vận hành `docs/ops/deployment-and-operations-runbook.md`, `docs/ops/exit-playbook.md` | QA chưa rà soát nội dung runbook/exit playbook; chỉ ghi nhận tài liệu tồn tại trên develop-from-main |
| G4-3 | Cấu hình và mã nguồn bàn giao | **Một phần** | Mã nguồn trên GitHub, Dockerfile, docker-compose, CI chạy test | Chưa có quy trình bàn giao quyền sở hữu; `backend/support_resolution.db` cần dọn nếu còn trong repo |
| G4-4 | Export thoát (OPS 08) | **Có bằng chứng, có giới hạn** | CRM-99: verifier trung lập `PASS`, exit code 0 (`docs/ops/ops08-exit-export-verification.md`). QA tự chạy ngày 13/12/2026: verifier PASS, exit code 0 (`docs/qa/evidence/CRM129/ops08.json`, `ops08.log`) | Dữ liệu thử nghiệm: 1 case, 295 knowledge reference, 0 mapping, 1 version, 3 audit log; chưa phải dữ liệu nghiệp vụ thật (thuộc CRM-112/CRM-125, chưa có bằng chứng). PASS kỹ thuật không chứng minh đã xuất đủ dữ liệu nghiệp vụ |
| G4-5 | Đào tạo chủ sở hữu | **Chưa có** | Không có tài liệu đào tạo | Cần tài liệu và buổi bàn giao |
| G4-6 | Chấp nhận nghĩa vụ hỗ trợ | **Chưa có** | Không có thỏa thuận hỗ trợ | Ngoài phạm vi kiểm thử QA |

## 5. Kiểm thử vận hành Annex D (OPS 01 đến OPS 08)

| ID | Yêu cầu | Trạng thái | Bằng chứng hiện có |
|---|---|---|---|
| OPS 01 Import | 1.000 dòng đổi mỗi ngày trong 30 phút; báo dòng bị loại | **Có bằng chứng** | CRM-98: `docs/ops/ops01-ingestion-verification.md` (1.000 dòng trong 0,4518 giây). QA tự chạy ngày 13/12/2026 (run OPS01-20261213092908, commit 4807589, PostgreSQL 16.15): kết quả tổng PASS; 1.000 dòng: 980 chấp nhận, 20 đưa vào quarantine, 0,76 giây; chạy lại không tạo trùng (0 bản ghi trùng); lô cũ: 30 dòng vào quarantine, 0 bản ghi bị ghi đè; tombstone 3/3 tuân thủ DAT 02 (`docs/qa/evidence/CRM129/ops01.json`, `ops01.log`) |
| OPS 02 Response | 5 người dùng đồng thời, P95 ≤ 30 giây, 100 request | **Có bằng chứng, có giới hạn** | `docs/qa/load_test_p95_report.md`: P95 47 ms / 51 ms trên máy QA, chưa có AI thật. Code tách độ trễ truy xuất và sinh nội dung (CRM-117) đã merge; QA chưa chạy lại tải và chưa có bằng chứng 80 fixture (CRM-128) |
| OPS 03 Reliability | Sẵn sàng 99,5% | **Chưa có** | Chưa có giám sát vận hành |
| OPS 04 Recovery | RTO 4 giờ, RPO 24 giờ | **Một phần** | Dev diễn tập và ghi kết quả (CRM-124): `docs/ops/disaster-recovery-drill.md` (backup/restore bằng PowerShell và Bash, replay ledger xóa dữ liệu, thời gian restore vài giây). CRM-99: backup/restore Pass về kỹ thuật. **QA chưa tự chạy lại. RTO/RPO đầu-cuối và production: NOT VERIFIED** theo báo cáo CRM-99 |
| OPS 05 Revocation | Thu hồi nguồn/quyền khi đang sinh nội dung hoặc chờ duyệt; không export; dọn cache 5 phút; không rò qua link cũ/log | **Có bằng chứng** | `backend/tests/test_crm104_ops05_revocation_and_cache_cleanup.py`: 8/8 Pass (`docs/qa/evidence/crm104-ops05.xml/.log`); chạy lại ngày 18/12/2026 trên develop-from-main 7b25dc8: **8/8 Pass** (`crm129-ops05.xml/.log`). Thu hồi source/case/user sau duyệt chặn export 403/401; thu hồi khi chờ duyệt và khi đã duyệt đều chặn export 403 nhất quán (mục 3A); cửa sổ dọn cache 5 phút và xác nhận dọn cache; link export cũ bị chặn, `Cache-Control: no-store`; log không lộ nội dung bản nháp. Chưa kiểm thủ công: lưu trữ thu hồi sau khi khởi động lại container, khôi phục (restore) |
| OPS 06 Limits | Hết ngân sách call/token/chi phí; nêu lý do và phương án thủ công; đếm job lỗi/bị giữ; không cắt bớt âm thầm, không retry không đo, không chi tiêu chưa duyệt | **Một phần** | `backend/tests/test_crm104_ops06_token_call_budget_limits.py`: ban đầu 10 Pass, 2 xfail (`crm104-ops06.xml/.log`); sau khi CRM-106 sửa, chạy lại ngày 18/12/2026 trên develop-from-main 7b25dc8: **12/12 Pass, 0 xfail** (`crm129-ops06.xml/.log`). Pass: trần tháng, trần 2 call/gói, HOLD khi vượt 8.000 ký tự thay vì cắt bớt, biên 7.999/8.000/8.001, đếm job lỗi/bị giữ, retry được đo, HOLD có lý do và `manual_fallback`. CRM-106 và bộ đếm bền vững sau khởi động lại đã Pass (xem mục 3). **Khoảng trống:** Trần ngân sách chi phí VND (`COST_BUDGET_EXHAUSTED`) đã kiểm thử ngày 19/12/2026 sau khi PR #99 merge: 4/4 và 6/6 Pass (mục 3A). OPS 06 12/12 Pass trên PostgreSQL sạch (26/12/2026); trên DB Postgres local cũ thiếu migration 012 thì 8 test nhóm A fail (crm142-regression.log; crm142-ops06-cleandb.log). Gap: Postgres không tự thêm cột cho bảng cũ, cần xác nhận migration 012 chạy khi khởi động |
| OPS 07 Export | Kiểm nội dung và metadata export (ghi chú nội bộ, nội dung ca khác, placeholder chưa điền); đổi người nhận/bằng chứng sau duyệt thì chặn | **Một phần** | `backend/tests/test_crm104_ops07_export_integrity.py`: ban đầu 9 Pass, 1 xfail (`crm104-ops07.xml/.log`); sau khi CRM-105 sửa, chạy lại ngày 18/12/2026 trên develop-from-main 7b25dc8: **10/10 Pass, 0 xfail** (`crm129-ops07.xml/.log`). Pass: không lộ ghi chú nội bộ/email/passage_id, metadata PDF và nội dung ẩn sạch, không lẫn nội dung ca khác, đổi người nhận/văn bản/ghi chú/số serial/hết hạn đều bị chặn 409, thu hồi nguồn sau duyệt bị chặn 403. Placeholder chưa điền bị chặn ở bước duyệt và xuất PDF (CRM-105 đã sửa). Source version drift sau duyệt chặn export 409 (mục 3A) |
| OPS 08 Exit | Xuất dữ liệu ở định dạng mở và nạp lại | **Có bằng chứng, có giới hạn** | Xem G4-4 (verifier PASS về kỹ thuật; dữ liệu nghiệp vụ thật chưa có) |

## 6. Việc cần làm để đóng khoảng trống

1. (Đã xong 17/12/2026) CRM-105 và CRM-106 đã sửa; QA retest Pass, gỡ xfail.
2. (Đã xong 11/12/2026) `tests/test_e2e.py` 13/13 Pass: CRM-67/68/69 đã khắc phục; chạy lại 18/12/2026 vẫn 13/13 Pass.
3. Đã thực hiện 26/12/2026: image build từ Dockerfile có fonts-dejavu-core, PDF ABB/SD700 đủ dấu (mục 3A). Còn lại: tái hiện lỗi cũ bằng image không có font (chưa làm) và kiểm tra luồng approve/export qua API trong container.
4. Đã merge: PR #99 (CRM-118, trần ngân sách VND, DAT 06, VN-16), PR #105 (CRM-125, OPS 08), cùng CRM-114 (PR #102), CRM-119 (PR #104), CRM-123 (PR #101). Đã merge: PR #110 (CRM-130, sửa DEMO-04 thiếu sơ đồ hoặc bảng thông số, DEMO-02/03).
5. CRM-141 đã Done và PR #117 đã merge, nhưng sổ fixture trong repo vẫn 80/80 NOT_RUN và load test OPS 02 BLOCKED; cần PB-401 xác nhận kết quả chạy thật.
6. OPS 04: QA chạy lại diễn tập độc lập và đo RTO/RPO đầu-cuối; OPS 08: chạy trên dữ liệu nghiệp vụ thật (CRM-112/CRM-125).
7. Lưu ý chung: `docker-compose.yml` đã đổi ảnh PostgreSQL mặc định sang `postgres:17`; volume tạo bằng PostgreSQL 16 không khởi động được, cần đặt `POSTGRES_IMAGE=postgres:16-alpine` hoặc nâng cấp dữ liệu. Chưa xác nhận việc nâng cấp có chủ ý hay không.
8. G3-1, G3-2 và tiêu chí Effort cần pilot thật; ghi nhận là ngoài phạm vi môn học.

## 7. Nguồn dẫn chứng

- RFP `SongNhat_Vietnam_Support_Resolution_Copilot_RFP.pdf`: mục 8, mục 9, Annex D.
- CRM-104: `backend/tests/test_crm104_ops05_revocation_and_cache_cleanup.py`, `test_crm104_ops06_token_call_budget_limits.py`, `test_crm104_ops07_export_integrity.py`, `crm104_qa_helpers.py`; kết quả trong `docs/qa/evidence/` (`crm104-ops05/06/07.xml`, `.log`, `crm104_ops07_*.pdf`, `crm104_ops07_metadata.json`).
- `docs/CRM-34_bao_cao_kiem_thu.md`, `docs/qa_crm34_results.csv`
- `docs/test-cases/sprint4-acceptance-results.md` (CRM-47)
- `backend/tests/test_e2e.py`, `backend/tests/conftest.py` (CRM-48); hồi quy CRM-104: `docs/qa/evidence/crm104-e2e-regression.log`; `backend/tests/test_crm60_export_and_audit.py`
- `docs/qa/load_test_p95_report.md` (CRM-66)
- CRM-129: kết quả chạy ngày 18/12/2026 trong `docs/qa/evidence/`: `crm129-ops05.xml/.log`, `crm129-ops06.xml/.log`, `crm129-ops07.xml/.log`, `crm129-e2e.xml/.log`, `crm129_ops07_placeholder_blocked.json`, `crm129-expiry-font.xml/.log`, `crm129_vietnamese_font.pdf`, `crm129_vietnamese_font_text.txt`, `crm129-citation-resync.xml/.log`, `crm129_citation_resync.json`, `crm129-drift-403-killswitch.xml/.log`, `crm129_revocation_403.json`, `crm129_source_drift_409.json`, `crm129_kill_switch.json`; mã test `backend/tests/test_crm129_expiry_and_pdf_font.py`, `test_crm129_citation_resync.py`, `test_crm129_drift_403_killswitch.py`.
- CRM-142: kết quả chạy ngày 19/12 và 25–26/12/2026 trong `docs/qa/evidence/`: `crm142-dev-crm118`, `crm142-qa-cost-dat06-vn16`, `crm142-dev-crm130`, `crm142-qa-demo04`, `crm142-docker-font`, `crm142-regression` (48 pass / 8 fail trên DB local cũ), `crm142-ops06-cleandb` (12/12) (mỗi cái có `.xml/.log`); `crm142_cost_cap_boundary.json`, `crm142_cost_cap_remaining_lt_unit.json`, `crm142_budget_api_auth.json`, `crm142_dat06_conflict.json`, `crm142_vn16.json`, `crm142_demo04_hold.json`, `crm142_demo04_control.json`, thư mục `crm142_docker_pdf/`; mã test `backend/tests/test_crm142_cost_cap_dat06_vn16.py`, `test_crm142_demo04_hold.py`, `test_crm142_docker_pdf_font.py`, `crm142_docker_make_pdf.py`.
- Bằng chứng OPS 01/OPS 08 do QA chạy ngày 13/12/2026: `docs/qa/evidence/CRM129/ops01.json`, `ops01.log`, `ops08.json`, `ops08.log` (tệp ZIP export giữ trên máy QA, SHA-256 `36B3426CD7157A7EC7F20776CAFF6697064D985660E28B484D6E2F91B57ACCDB`).
- Tài liệu vận hành đã merge: `docs/ops/ops01-ingestion-verification.md` (CRM-98); `docs/ops/ops08-exit-export-verification.md`, `docs/ops/CRM-99-verification-report.md`, `docs/ops/deployment-and-operations-runbook.md`, `docs/ops/exit-playbook.md` (CRM-99); `docs/ops/disaster-recovery-drill.md` (CRM-124).
- Jira: CRM-34, CRM-47, CRM-48, CRM-59, CRM-60, CRM-65, CRM-66, CRM-67, CRM-68, CRM-69, CRM-91, CRM-92, CRM-95, CRM-104, CRM-105, CRM-106, CRM-109, CRM-110, CRM-112, CRM-113, CRM-114, CRM-118, CRM-123, CRM-124, CRM-125, CRM-128, CRM-129, CRM-130, CRM-141, CRM-142.
