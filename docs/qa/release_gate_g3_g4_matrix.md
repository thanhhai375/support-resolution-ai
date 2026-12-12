# Ma trận nghiệm thu Release Gate G3 (Pilot Acceptance) và G4 (Handover Readiness)

Ngày cập nhật: 11/12/2026 | QA/Tester | Căn cứ: RFP mục 9 (Release gates), mục 8 (tiêu chí chất lượng), Annex D (OPS 01 đến OPS 08)
Nhánh: develop-from-main (commit 6984571) | Task: CRM-104

## Cách đọc

| Trạng thái | Ý nghĩa |
|---|---|
| **Có bằng chứng** | Đã có kết quả kiểm thử chạy thật, có tài liệu dẫn chứng |
| **Một phần** | Có bằng chứng một phần, hoặc có bug đã biết/khoảng trống còn mở |
| **Chưa có** | Chưa có bằng chứng; không suy diễn là đạt |
| **Không áp dụng** | Điều kiện không tồn tại ở phạm vi dự án này |

**Kết luận tổng (11/12/2026):** G3 **chưa đạt**; G4 **chưa sẵn sàng đầy đủ (đạt có điều kiện nếu các lỗi mở bên dưới được xử lý và OPS 01/04/08 có bằng chứng)**. Bảng này liệt kê khoảng trống còn lại, không phải xác nhận nghiệm thu. Theo RFP mục 9, chưa đạt một chỉ tiêu thì phải nêu nguyên nhân gốc, phạm vi ảnh hưởng và cách khắc phục; ngưỡng không được hạ sau khi thấy kết quả.

Kết quả kiểm thử CRM-104 (chạy ngày 11 và 12/12/2026 trên commit 6984571, PostgreSQL qua Docker): 30 test: 27 Pass, 3 xfail (2 xfail là bug đã biết CRM-105 và CRM-106, 1 xfail là giới hạn bộ đếm chỉ lưu trong bộ nhớ).

## 1. Gate G3: Pilot acceptance

Yêu cầu RFP: 20 ngày làm việc quan sát, báo cáo tổng công sức và mức sử dụng, không còn lỗi nghiêm trọng, cập nhật bài toán giá trị với chi phí thực tế. Dừng hoặc thu hẹp nếu chất lượng hoặc giá trị không đạt.

| # | Yêu cầu G3 | Trạng thái | Bằng chứng hiện có | Khoảng trống / hành động |
|---|---|---|---|---|
| G3-1 | Quan sát 20 ngày làm việc với người dùng thật | **Không áp dụng** | Không có pilot vận hành thật trong dự án | Ngoài phạm vi môn học; cần quyết định của khách hàng nếu muốn pilot thật |
| G3-2 | Báo cáo tổng công sức và mức sử dụng (Effort and use, mục 8) | **Không áp dụng** | Không có dữ liệu đo công sức nhân viên | Cần pilot thật (G3-1); ngoài phạm vi môn học |
| G3-3 | Không còn lỗi nghiêm trọng chưa xử lý | **Một phần** | Xem mục 3; CRM-104 phát hiện 2 lỗi mức High còn mở | Cần Dev sửa và QA retest; lead phân loại có thuộc "lỗi nghiêm trọng" theo RFP hay không |
| G3-4 | Cập nhật bài toán giá trị với chi phí thực tế | **Chưa có** | Không có chi phí vận hành thật; chưa có cơ chế ngân sách chi phí (cost budget) | Cần chi phí thực tế khi gắn AI thật |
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
| CRM-105 | OPS 07: placeholder chưa điền (`{{...}}`, `[TÊN KHÁCH HÀNG]`, `<placeholder>`, `TODO`) vẫn xuất hiện trong PDF gửi khách (export trả 200) | **Mở** | Severity High | Test `test_ops07_unresolved_placeholders_do_not_reach_customer` xfail (strict), chờ CRM-105 sửa; bằng chứng `crm104_ops07_placeholder.pdf` |
| CRM-106 | OPS 06: lượt gọi thành công trên API thật không được tính vào ngân sách tháng; với trần = 2, lượt thứ 3 vẫn COMPLETED, `total_calls` = 0 | **Mở** | Severity High | Test `test_ops06_b03_real_api_calls_count_toward_monthly_budget` xfail (strict), chờ CRM-106 sửa |
| Quan sát | VN-16 báo nhầm nguy hiểm; "quá nhiệt" bị giữ lại | Chưa tạo ticket | Cần xác nhận | Xem CRM-34 |

## 4. Gate G4: Handover

Yêu cầu RFP: kiểm thử khôi phục và xóa dữ liệu, tài liệu, cấu hình, bàn giao mã nguồn, xác nhận export thoát, đào tạo chủ sở hữu, chấp nhận nghĩa vụ hỗ trợ.

| # | Yêu cầu G4 | Trạng thái | Bằng chứng hiện có | Khoảng trống / hành động |
|---|---|---|---|---|
| G4-1 | Kiểm thử khôi phục (restore) và xóa dữ liệu | **Chưa có** | **[CẦN XÁC NHẬN]** theo CRM-98/CRM-99 | Cần kịch bản restore trên bản sao lưu thật, RTO 4 giờ / RPO 24 giờ |
| G4-2 | Tài liệu | **Một phần** | Đặc tả US-01, CRM-2, README Camunda, `schema.sql`, ERD, Postman, test case sprint 1 đến 4, tài liệu QA trong `docs/qa/` | Cần đối chiếu runbook/tài liệu vận hành mới trên develop-from-main |
| G4-3 | Cấu hình và mã nguồn bàn giao | **Một phần** | Mã nguồn trên GitHub, Dockerfile, docker-compose, CI chạy test | Chưa có quy trình bàn giao quyền sở hữu; `backend/support_resolution.db` cần dọn nếu còn trong repo |
| G4-4 | Export thoát (OPS 08) | **Chưa có** | Chỉ có export PDF phản hồi đã duyệt | **[CẦN XÁC NHẬN]** theo CRM-99 |
| G4-5 | Đào tạo chủ sở hữu | **Chưa có** | Không có tài liệu đào tạo | Cần tài liệu và buổi bàn giao |
| G4-6 | Chấp nhận nghĩa vụ hỗ trợ | **Chưa có** | Không có thỏa thuận hỗ trợ | Ngoài phạm vi kiểm thử QA |

## 5. Kiểm thử vận hành Annex D (OPS 01 đến OPS 08)

| ID | Yêu cầu | Trạng thái | Bằng chứng hiện có |
|---|---|---|---|
| OPS 01 Import | 1.000 dòng đổi mỗi ngày trong 30 phút; báo dòng bị loại | **Một phần** | Ingestion CSV chạy trên PostgreSQL thật (CRM-42, CRM-48); chưa thử 1.000 dòng, trùng lặp, lô trễ, tombstone. **[CẦN XÁC NHẬN]** theo CRM-98 |
| OPS 02 Response | 5 người dùng đồng thời, P95 ≤ 30 giây, 100 request | **Có bằng chứng, có giới hạn** | `docs/qa/load_test_p95_report.md`: P95 47 ms / 51 ms trên máy QA, chưa có AI thật |
| OPS 03 Reliability | Sẵn sàng 99,5% | **Chưa có** | Chưa có giám sát vận hành |
| OPS 04 Recovery | RTO 4 giờ, RPO 24 giờ | **Chưa có** | Chưa kiểm khôi phục |
| OPS 05 Revocation | Thu hồi nguồn/quyền khi đang sinh nội dung hoặc chờ duyệt; không export; dọn cache 5 phút; không rò qua link cũ/log | **Có bằng chứng** | `backend/tests/test_crm104_ops05_revocation_and_cache_cleanup.py`: 8/8 Pass (`docs/qa/evidence/crm104-ops05.xml/.log`). Thu hồi source/case/user sau duyệt chặn export 403/401; thu hồi khi chờ duyệt chặn export (thực tế 409, Jira ghi 403, chờ lead xác nhận); cửa sổ dọn cache 5 phút và xác nhận dọn cache; link export cũ bị chặn, `Cache-Control: no-store`; log không lộ nội dung bản nháp. Chưa kiểm thủ công: lưu trữ thu hồi sau khi khởi động lại container, khôi phục (restore) |
| OPS 06 Limits | Hết ngân sách call/token/chi phí; nêu lý do và phương án thủ công; đếm job lỗi/bị giữ; không cắt bớt âm thầm, không retry không đo, không chi tiêu chưa duyệt | **Một phần (có bug đã biết)** | `backend/tests/test_crm104_ops06_token_call_budget_limits.py`: 10 Pass, **2 xfail** (`crm104-ops06.xml/.log`). Pass: trần tháng, trần 2 call/gói, HOLD khi vượt 8.000 ký tự thay vì cắt bớt, biên 7.999/8.000/8.001, đếm job lỗi/bị giữ, retry được đo, HOLD có lý do và `manual_fallback`. **xfail (bug đã biết):** CRM-106 (xem mục 3). xfail: bộ đếm chỉ lưu trong bộ nhớ, mất khi khởi động lại. **Khoảng trống:** chưa có cơ chế ngân sách chi phí (cost budget) mà RFP yêu cầu |
| OPS 07 Export | Kiểm nội dung và metadata export (ghi chú nội bộ, nội dung ca khác, placeholder chưa điền); đổi người nhận/bằng chứng sau duyệt thì chặn | **Một phần (có bug đã biết)** | `backend/tests/test_crm104_ops07_export_integrity.py`: 9 Pass, **1 xfail** (`crm104-ops07.xml/.log`). Pass: không lộ ghi chú nội bộ/email/passage_id, metadata PDF và nội dung ẩn sạch, không lẫn nội dung ca khác, đổi người nhận/văn bản/ghi chú/số serial/hết hạn đều bị chặn 409, thu hồi nguồn sau duyệt bị chặn 403. **xfail (bug đã biết):** placeholder lọt vào PDF (CRM-105). Chưa tự động hóa: thay đổi phiên bản nguồn (source version drift) |
| OPS 08 Exit | Xuất dữ liệu ở định dạng mở và nạp lại | **Chưa có** | Xem G4-4 |

## 6. Việc cần làm để đóng khoảng trống

1. Dev sửa CRM-105 (chặn hoặc xử lý placeholder trước khi xuất PDF) và CRM-106 (ghi nhận lượt gọi thành công vào bộ đếm ngân sách); QA retest các test `...unresolved_placeholders...` và `...b03...`.
2. (Đã xong 11/12/2026) `tests/test_e2e.py` 13/13 Pass: CRM-67/68/69 đã khắc phục.
3. Lead xác nhận: mã lỗi 409 hay 403 cho thu hồi khi chờ duyệt; có đưa ngân sách chi phí và kiểm tra metadata/bình luận ẩn vào phạm vi hay không.
4. Lưu bộ đếm sử dụng AI vào DB hoặc nơi bền vững (hiện chỉ trong bộ nhớ).
5. Chạy lại 80 challenge fixture trên bản build hiện tại và các kiểm thử tải khi có AI thật.
6. Bổ sung kịch bản restore (OPS 04), import 1.000 dòng (OPS 01) và export thoát (OPS 08) nếu đưa vào hồ sơ G4.
7. G3-1, G3-2 và tiêu chí Effort cần pilot thật; ghi nhận là ngoài phạm vi môn học.

## 7. Nguồn dẫn chứng

- RFP `SongNhat_Vietnam_Support_Resolution_Copilot_RFP.pdf`: mục 8, mục 9, Annex D.
- CRM-104: `backend/tests/test_crm104_ops05_revocation_and_cache_cleanup.py`, `test_crm104_ops06_token_call_budget_limits.py`, `test_crm104_ops07_export_integrity.py`, `crm104_qa_helpers.py`; kết quả trong `docs/qa/evidence/` (`crm104-ops05/06/07.xml`, `.log`, `crm104_ops07_*.pdf`, `crm104_ops07_metadata.json`).
- `docs/CRM-34_bao_cao_kiem_thu.md`, `docs/qa_crm34_results.csv`
- `docs/test-cases/sprint4-acceptance-results.md` (CRM-47)
- `backend/tests/test_e2e.py`, `backend/tests/conftest.py` (CRM-48); hồi quy CRM-104: `docs/qa/evidence/crm104-e2e-regression.log`; `backend/tests/test_crm60_export_and_audit.py`
- `docs/qa/load_test_p95_report.md` (CRM-66)
- Jira: CRM-34, CRM-47, CRM-48, CRM-59, CRM-60, CRM-65, CRM-66, CRM-67, CRM-68, CRM-69, CRM-91, CRM-92, CRM-95, CRM-104
