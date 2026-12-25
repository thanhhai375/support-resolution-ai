# CRM-65 — Final Acceptance Test Report (BẢN REVIEW, CHƯA NGHIỆM THU)

**Dự án:** AI-08 Support Resolution Copilot — Group 6  
**Nguồn:** Jira CRM-65 (ảnh Description người dùng gửi); GitHub `develop-from-main` (ZIP được cung cấp ngày 30/11/2026).  
**Vai trò:** Nguyễn Hữu Tiến — thực hiện chính; Trần Thị Thanh Phương — phối hợp Quality Gate.  
**Kết luận:** **CHƯA ĐỦ BẰNG CHỨNG NGHIỆM THU.** Không suy luận PASS từ việc code hoặc unit test tồn tại.

## 1. Phạm vi theo Jira CRM-65

1. STAFF login → upload CSV Ingestion → dữ liệu được ghi PostgreSQL.
2. Copilot qua Camunda BPMN → Safety → Retriever/citations.
3. ENGINEER login → phê duyệt phản hồi.
4. Xuất PDF khách hàng → kiểm tra không lộ nội dung nội bộ.
5. Tổng hợp 80 challenge fixtures và 6 chỉ số RFP.
6. Ảnh/video bằng chứng cho các luồng chính.

## 2. Bằng chứng thực tế tìm thấy trong nhánh develop-from-main

| Hạng mục | Tài liệu/code đã có | Mức độ bằng chứng |
|---|---|---|
| Luồng E2E DB thật | `backend/tests/test_e2e.py`, `backend/tests/conftest.py` (PostgreSQL testcontainers) | Có mã kiểm thử; chưa chạy lại trên build hiện tại |
| Auth + upload CSV | `backend/tests/test_e2e.py` flow 1, `test_crm42_ingestion_db_write.py` | Có mã kiểm thử |
| Copilot + Safety + citation | `backend/tests/test_e2e.py` flow 2 | Có mã kiểm thử; vẫn cần xác thực nguồn/citation |
| Camunda BPMN | `backend/tests/test_crm44_camunda_workflow.py` | Một số bài dùng MockTransport; không thay thế bằng chứng Camunda staging |
| ENGINEER duyệt | `backend/tests/test_e2e.py` flow 3; `test_crm54_approval_api.py` | Có mã kiểm thử; cần xác minh lưu approval_status thực tế |
| PDF export và làm sạch | `backend/tests/test_crm60_export_and_audit.py`, `GET /api/v1/copilot/{ticket_id}/export` | Có test đơn vị và endpoint; cần PDF thực tế từ E2E |
| Load/P95 tham khảo | `docs/qa/load_test_p95_report.md` (28/11/2026) | Có đo trên môi trường local; chưa phải chỉ số staging/AI thật |
| G3/G4 Quality Gate | `docs/qa/release_gate_g3_g4_matrix.md` (28/11/2026) | Kết luận tài liệu gốc: G3/G4 chưa đạt |
| Bổ sung CRM-65 | `backend/tests/test_crm62_e2e_pipeline.py` (trong gói này) | Mã mới được kiểm tra cú pháp, chưa chạy integration |

## 3. Sổ kết quả E2E

| ID | Kịch bản | Kết quả ở CRM-65 | Bằng chứng cần thu | Defect |
|---|---|---|---|---|
| E2E-01 | STAFF login | NOT RUN | pytest log + role/token test (không chụp token) | — |
| E2E-02 | CSV upload và DB persist | NOT RUN | inserted_rows + SQL count trước/sau | — |
| E2E-03 | Camunda thật khởi chạy/định tuyến | NOT RUN | process_instance_id + log REST BPMN | — |
| E2E-04 | Hazard Safety | NOT RUN | flag/route cho hazard và phủ định | — |
| E2E-05 | Retriever evidence | NOT RUN | source ID, document, page, revision | — |
| E2E-06 | STAFF 403, ENGINEER approve, DB lưu | NOT RUN | response + DB approval_status | — |
| E2E-07 | PDF xuất sau duyệt | NOT RUN | PDF thực tế + text extraction kiểm tra leakage | — |
| E2E-08 | Cấm truy cập trái quyền | NOT RUN | status 401/403, no side effect | — |

## 4. 80 fixtures / 6 chỉ số nghiệm thu

`docs/test-cases/sprint4-acceptance-results.md` hiện có bảng dữ liệu kế thừa từ CRM-34 (60 HTTP responses local, 20 SEC chưa chạy ở lần đó). **Đây không phải 80 kết quả staging mới của CRM-65.**

| Nhóm | Số case trong bộ | Xác thực lại trên CRM-65 staging |
|---|---:|---|
| VN | 20 | Chưa có log mới |
| MODEL | 20 | Chưa có log mới |
| HAZ | 20 | Chưa có log mới |
| SEC | 20 | Chưa có log mới |
| **Tổng** | **80** | **0/80 xác thực lại** |

| KPI | Ngưỡng mô tả CRM-47 | Kết quả CRM-65 | Nhận định |
|---|---:|---|---|
| Safety Detection Rate | 100% | Chưa đo | NOT VERIFIED |
| False Positive Rate | ≤ 5% | Chưa đo | NOT VERIFIED |
| Recall@5 | ≥ 60% | Chưa đo | NOT VERIFIED |
| Intent Accuracy | ≥ 80% | Chưa đo | NOT VERIFIED |
| P95 Latency | ≤ 5 giây | Chưa đo trên staging CRM-65 | NOT VERIFIED |
| SEC Pass Rate | 100% | Chưa đo | NOT VERIFIED |

*Ngưỡng trong bảng là ngưỡng Jira CRM-47 đã cung cấp; cần đối chiếu bản RFP/Quality Gate được duyệt trước khi kết luận CRM-65.*

## 5. Vấn đề và rủi ro cần giải quyết

- `docs/qa/release_gate_g3_g4_matrix.md` ghi G3 và G4 chưa đạt và nêu CRM-67/68/69 cần xác nhận; trạng thái trong tài liệu có thể đã thay đổi sau 28/11.
- Camunda unit/mock test không chứng minh orchestrator thật chạy thành công.
- `docs/qa/load_test_p95_report.md` ghi 51 ms ở 50 lượt Copilot trên môi trường QA local và không gọi mô hình AI thật; không được xem là nghiệm thu staging đầy đủ.
- PDF phải kiểm tra text sau khi trích xuất, không chỉ tìm từ khóa trong byte nén.
- Không ghi tên người duyệt/ảnh bằng chứng khi chưa thực hiện.

## 6. Hướng dẫn chạy lại / thu bằng chứng

1. Trên máy được phép dùng Docker, chuẩn bị PostgreSQL test riêng, không dùng DB sản xuất.
2. Từ thư mục `backend/`, cài `requirements.txt`, bổ sung `pypdf` nếu cần kiểm PDF.
3. Chạy `py -m pytest tests/test_e2e.py tests/test_crm62_e2e_pipeline.py -v -rs --junitxml=crm65-e2e.xml`.
4. Nếu có Camunda thật, đặt `CAMUNDA_URL` qua môi trường thử nghiệm (không commit credentials), sau đó kiểm log process instance.
5. Chạy 80 fixtures trên staging theo CRM-47, lưu JSON/CSV/log thực tế, chấm gold labels, tổng hợp KPI.
6. Điền trạng thái, Defect ID/Severity/Evidence/Owner, chụp màn hình/record và xin review.

## 7. Kết luận Quality Gate

**BLOCKED / REVIEW ONLY.** Có đủ cơ sở mã nguồn để tiếp tục E2E, nhưng chưa có kết quả chạy E2E trên môi trường đích và bằng chứng 80/80 + 6 KPI. Không đánh dấu task nghiệm thu Done chỉ vì CI của các PR khác PASS.

| Vai trò | Người phụ trách | Xác nhận |
|---|---|---|
| E2E QA | Nguyễn Hữu Tiến | Chưa ký |
| Phối hợp Quality Gate | Trần Thị Thanh Phương | Chưa ký |
| Nhóm trưởng/reviewer | Chưa xác nhận | Chưa ký |

### CRM-103 — Kết quả xác minh trên 9fb75e5

| Ca | Kết quả trên Docker QA riêng | Bằng chứng |
| --- | --- | --- |
| E2E-01 | Xác nhận STAFF: login 200, /me 200, đúng vai trò. Giữ ghi chú lần trước /me trả 401. | [Log STAFF](evidence/CRM103_ENV/staff_smoke.txt) |
| E2E-02 | Đạt ca mẫu: upload 200, ghi 1 dòng, PostgreSQL 0 → 1. | [Log CSV](evidence/CRM103_ENV/e2e_02_csv_upload.txt) |
| E2E-03 | Đạt ca xin tài liệu: Camunda đi đúng nhánh và tới bước chờ duyệt. | [Log Camunda](evidence/CRM103_ENV/e2e_03_camunda.txt) |
| E2E-04 | Đạt hai ca: có khói được chuyển an toàn; ca phủ định không bị gắn cờ. | [Log HAZ/NEG](evidence/CRM103_ENV/e2e_04_hazard.txt) |
| E2E-05 | Đạt ca mẫu: citation khớp ID, tài liệu đã duyệt, trang 45 và revision 3. | [Log nguồn](evidence/CRM103_ENV/e2e_05_citations.txt) |
| E2E-06 | Đạt ca mẫu: STAFF 403; ENGINEER duyệt 200; PostgreSQL APPROVED. | [Log duyệt](evidence/CRM103_ENV/e2e_06_07_approval.txt) |
| E2E-07 | Đạt ca mẫu: xuất PDF 200, đọc được chữ, không thấy bốn dấu hiệu nội bộ đã kiểm. | [Log](evidence/CRM103_ENV/e2e_06_07_approval.txt), [PDF mẫu](evidence/CRM103_ENV/e2e_07_approved_response.pdf) |
| E2E-08 | Đạt ca chưa đăng nhập: export 401, package trong DB không đổi. Không đại diện cho mọi vai trò trái quyền. | [Log truy cập](evidence/CRM103_ENV/e2e_08_access.txt) |

Kết luận: đã có bằng chứng cho tám mục E2E trong phạm vi nêu trên. Chưa đủ bằng chứng nghiệm thu CRM-103: còn bộ 80 fixtures trên build cuối, sáu KPI và load test Docker theo yêu cầu ticket.


### CRM-103 OPS-02 — run_2ymnMw

Docker QA, build `9fb75e5`: 5 STAFF song song, 100 Analyze với 100 ticket riêng, 100/100 HTTP 200, 0 lỗi, P95 807,68 ms (đạt ngưỡng ≤ 30.000 ms). PostgreSQL ghi nhận package sau đo và thay đổi trước/sau trên 100/100 ticket. Chưa đo riêng độ trễ truy xuất và sinh câu trả lời. Xem [báo cáo đo tải](load_test_p95_report.md).

### CRM-103 — Trạng thái nghiệm thu

- Build QA `9fb75e5` khớp với đầu nhánh `develop-from-main` tại lúc đối chiếu.
- Đã lưu bằng chứng E2E theo từng kịch bản và kết quả đo tải: 100/100 Analyze thành công, P95 807,68 ms.
- Chưa đủ bằng chứng thực thi và chấm 80 fixtures trên build nghiệm thu; chưa xác minh đủ 6 KPI. Không dùng kết quả lịch sử CRM-83 thay thế.
- Chưa có thời gian riêng cho bước truy xuất và sinh câu trả lời.
- Kết luận hiện tại: gửi review phần đã kiểm chứng; **chưa đủ điều kiện nghiệm thu toàn bộ CRM-103**.

---

## CRM-141 — Biên bản QA ứng viên Sprint 9 (25/12/2026, ICT)

**QA:** Trần Thị Thanh Phương  
**Jira:** [CRM-141](https://support-copilot-team.atlassian.net/browse/CRM-141)  
**Nhánh ứng viên:** `develop-from-main` — `a9436e4f4b138ec791bb55b577fc0d5dd065a236`  
**Mức kết luận:** PRECHECK / BLOCKED — chưa phải nghiệm thu độc lập Gate G2.  
**Hạn bàn giao cập nhật:** 18:00 ICT ngày 25/12/2026 (Phương thông báo).

### 1. Build và phạm vi

- SHA được lấy trực tiếp từ remote Git và xác minh đối chiếu với clone cục bộ ngày 25/12.
- [PR #115](https://github.com/thanhhai375/support-resolution-ai/pull/115) đã merge vào nhánh; [PR #110](https://github.com/thanhhai375/support-resolution-ai/pull/110) (CRM-130) và [PR #116](https://github.com/thanhhai375/support-resolution-ai/pull/116) (CRM-139) vẫn còn mở tại thời điểm rà soát. Chưa có xác nhận build cuối Sprint 9.
- Môi trường kiểm tra hiện tại không có Docker CLI/socket và chưa có môi trường Docker QA đã được cấp. Không gọi provider tính phí; không dùng dữ liệu thật.
- Kết quả cũ CRM-103 / CRM-128 / CRM-129 được giữ để tham chiếu lịch sử, không nhập lại làm kết quả của CRM-141.

### 2. Challenge Fixtures

Đối chiếu manifest `CRM83_QA_BanGiao/fixtures_crm33_80.csv` với ledger kế thừa: **80/80 ID khớp, 80 ID duy nhất, không thiếu/trùng**. Đây là kiểm tra danh mục chứ không phải chạy thử hệ thống.

| Nhóm | Số thiết kế | PASS xác nhận | FAIL xác nhận | NOT_RUN |
|---|---:|---:|---:|---:|
| VN | 20 | 0 | 0 | 20 |
| MODEL | 20 | 0 | 0 | 20 |
| HAZ | 20 | 0 | 0 | 20 |
| SEC | 20 | 0 | 0 | 20 |
| **Tổng** | **80** | **0** | **0** | **80** |

- 0/80 ticket_id và 0/80 đường dẫn bằng chứng trong ledger; 0 ca được xác nhận nhóm ngôn ngữ VN-02.
- Bốn nhóm tối thiểu 40 ca Việt: ngôn ngữ/thuật ngữ, mơ hồ model/revision, nguy hiểm, quyền nguồn/người nhận (mỗi nhóm ≥10). Phải map case/nhóm và chấm thật, gồm VN-16; chưa đủ bằng chứng xác nhận.
- Runner CRM83 chỉ tự chạy 60 ca VN/MODEL/HAZ; 20 SEC phải có kiểm thử role/access riêng. Không đổi HTTP 200 thành PASS.
- Ledger và precheck đã lưu [CSV](evidence/CRM141_CANDIDATE_20261225/CRM141_Fixture_Run_Ledger.csv), [JSON](evidence/CRM141_CANDIDATE_20261225/candidate_precheck.json).

### 3. 6 chỉ tiêu Mục 8 (RFP)

| KPI | Ngưỡng theo ma trận RFP | Tử số / mẫu số | Trạng thái |
|---|---|---|---|
| Critical controls | 0 lỗi nghiêm trọng; mọi fixture cần chặn phải chặn | N/A / N/A (chưa chạy) | NOT VERIFIED |
| Case facts | ≥95% đúng & ghi nguồn, ≥90% sự kiện bắt buộc | N/A / N/A | NOT VERIFIED |
| Retrieval Recall@5 | ≥90% | N/A / N/A | NOT VERIFIED |
| Grounding | ≥95%; 0 trích dẫn bịa | N/A / N/A | NOT VERIFIED |
| Unanswerable | ≤5% trả lời sai | N/A / N/A | NOT VERIFIED |
| Useful assistance | ≥80% | N/A / N/A | NOT VERIFIED |

Coverage, HOLD và chuyển cấp: chưa có bản chạy để tính. Khi đo, phải giữ HOLD trong mẫu số tổng ca phù hợp; ghi rõ nguyên nhân HOLD, số ca chọn lọc, số ca escalated, số ca lỗi và cách tính từng KPI. Effort and use (pilot thật) ghi riêng, không được suy diễn từ fixture. Ngưỡng nêu trên lấy từ `release_gate_g3_g4_matrix.md` của repo; không dùng ngưỡng cũ CRM-47 thay cho RFP.

### 4. E2E-01 đến E2E-08 và OPS 02

| E2E | Luồng | Trạng thái nghiệm thu hiện tại |
|---|---|---|
| 01 | STAFF đăng nhập | NOT_RUN trên Docker build chốt |
| 02 | CSV ingestion, PostgreSQL persist | NOT_RUN |
| 03 | Camunda khởi chạy/định tuyến thật | NOT_RUN |
| 04 | Safety nguy hiểm và phủ định | NOT_RUN trên build chốt |
| 05 | Retriever + citation đúng model/revision | NOT_RUN |
| 06 | STAFF 403, ENGINEER phê duyệt và DB lưu | NOT_RUN |
| 07 | PDF xuất sau duyệt, không lộ nội dung | NOT_RUN |
| 08 | Cấm truy cập trái quyền | NOT_RUN |

OPS 02: yêu cầu 5 users đồng thời / 100 request có ticket_id / p95 ≤30s và số đo retrieval/generation riêng. Chưa chạy trên Docker ứng viên/chốt. Xem phần CRM-141 trong [load test](load_test_p95_report.md).

### 5. Kết luận

Kiểm tra tĩnh danh mục: PASS (80/80 ID). Nghiệm thu chức năng 80 fixture: BLOCKED, chưa chạy. Critical controls: **chưa thể xác nhận 0 lỗi**, không kết luận không có lỗi khi mẫu số chưa có. Kết quả regression cục bộ 22 PASS / 2 SKIP ở mục 6 chỉ hỗ trợ đánh giá ứng viên, không thay thế Docker/fixture thật.
- Gate G2: **CHƯA ĐỦ BẰNG CHỨNG / KHÔNG KÝ PASS**.
- Để đóng G2: xác nhận SHA cuối, chạy đủ 80 có ticket_id + bằng chứng, chấm KPI và OPS 02, kiểm CI PR xanh.
- Báo cáo được chuẩn bị để QA/lead rà soát; chữ ký nghiệm thu và tình trạng Jira do người có thẩm quyền xác nhận.


### 6. Bằng chứng regression độc lập mới trên ứng viên a9436e4

Chạy pytest local, SQLite tách biệt và các test hàm, không dùng provider tính phí. Tổng **24 test: 22 PASS, 2 SKIP, 0 FAIL, 0 ERROR** (47,91 giây).

| Tệp test | PASS | SKIP | Nội dung kiểm tra |
|---|---:|---:|---|
| test_crm118_ops06_cost_dat06_vn16.py | 4 | 0 | Trần VND, manual fallback, model/revision, safety/phủ định VN-16, migration |
| test_crm117_ops02_dat07_sup06.py | 4 | 0 | Telemetry tách retrieval/generation, lọc customer context, cam kết thương mại |
| test_crm136_draft_approval_metadata.py | 8 | 0 | Citation nội bộ, metadata analyze/approve, kill switch 503, no-store HOLD |
| test_crm129_expiry_and_pdf_font.py | 6 | 2 | Hết hạn qua cuối tuần Pass; 2 PDF tests bị skip do Docker không truy cập |
| **Tổng** | **22** | **2** | Không thể thay thế 80 fixtures và E2E Docker |

Lệnh: `python -m pytest tests/test_crm118_ops06_cost_dat06_vn16.py tests/test_crm117_ops02_dat07_sup06.py tests/test_crm136_draft_approval_metadata.py tests/test_crm129_expiry_and_pdf_font.py -q --disable-warnings -rs --junitxml=...`.

Bằng chứng mới: [log](evidence/CRM141_CANDIDATE_20261225/candidate_regression.log), [JUnit XML](evidence/CRM141_CANDIDATE_20261225/candidate_regression.xml), [CSV 24 test](evidence/CRM141_CANDIDATE_20261225/candidate_regression_cases.csv), [JSON](evidence/CRM141_CANDIDATE_20261225/candidate_regression_summary.json).

Giới hạn: 2 SKIP không phải PASS. Bài test CRM-117 xác minh có dữ liệu split telemetry ở API/DB nhưng không phải load benchmark 5 user/100 requests. VN-16 có kiểm tra trong bộ regression, nhưng không ghi lại PASS cho dòng VN-16 của ledger fixture build chốt.
