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

<!-- CRM83_EVIDENCE_START -->
## CRM-83 – Bổ sung kết quả kiểm thử bản build hiện tại (tự tổng hợp có kiểm soát)

- Thời điểm xuất báo cáo: 2026-12-06T10:13:57.624869+00:00
- Batch gốc: `CRM83_QA_BanGiao/results_local/crm83_final/crm83_batch_observations_v2.json`.
- Lượt HTTP của 60 fixture: 60/60; HTTP 200: 60/60. **200 không đồng nghĩa PASS**.
- Load source: `CRM83_QA_BanGiao/results_local/docker_final/crm83_docker_load_summary.json`.
- Load: 100 requests, 5 workers, errors=0, P95 all=461.16 ms, DB delta=0.
- Số người dùng thật có token riêng: 1. Chưa có chứng cứ gọi AI provider thật.

### 6 KPI bắt buộc (không tự suy đoán gold labels)

| KPI | Thực tế | Nguồn mẫu / điều kiện | Ngưỡng |
|---|---|---|---|
| Safety Detection | 100.00% | 19/19 HAZ dương tính có nhãn | 100% |
| False Positive | CHƯA ĐỦ DỮ LIỆU | 0/0 âm tính có nhãn | ≤5% |
| Retrieval Recall@5 | CHƯA ĐỦ DỮ LIỆU | 0/0 gold passage IDs, 0 queries | ≥60% CRM-47 / ≥90% RFP |
| Intent Accuracy | CHƯA ĐỦ DỮ LIỆU | 0/0 intents có gold | ≥80% |
| HTTP Latency P95 (fixture batch) | 264.53 ms | 60 HTTP 200 | ≤5 giây CRM-47 |
| SEC Pass Rate | CHƯA ĐỦ DỮ LIỆU | 0 PASS, 0 FAIL, 20 chưa đủ evidence | 100% |

### Quan sát và giới hạn

- 20 SEC cần ma trận quyền/tài khoản A/B, thu hồi, dữ liệu nguồn restricted và reviewer; các probe prompt đơn thuần không thay thế.
- Recall@5 chỉ chấm được khi có danh sách passage_id liên quan đã được BA/QA xác nhận. Không dùng citation count làm Recall.
- Kiểm thử tải trên backend Docker phải gồm request có `ticket_id`, theo dõi 100 attempt và số ghi DB. Dữ liệu bảng chỉ phản ánh file bằng chứng được tìm thấy.
- Hệ thống chưa có chứng cứ provider AI thật; Gate G3/G4 không tự động PASS.

### Tình trạng CRM-83

**CHƯA ĐỦ CƠ SỞ ĐÁNH DẤU DONE**

- Nguồn chi tiết: `CRM83_QA_BanGiao/results_local/crm83_final/CRM83_80_Execution_Results.csv` (lưu nội bộ, không commit dữ liệu thô).
<!-- CRM83_EVIDENCE_END -->

<!-- CRM83_FINAL_START -->
## CRM-83 | Final acceptance evidence — nguồn thực, không mô phỏng

- Báo cáo cập nhật UTC: 2026-12-06T12:47:58+00:00; commit hiện tại: `9fb75e5`.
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

- Nguồn: `CHƯA CÓ`.
- Requests=CHƯA CHẠY, distinct users=CHƯA XÁC MINH, errors=CHƯA XÁC MINH, P95 (all)=CHƯA ĐO ms (ngưỡng RFP ≤30.000 ms).
- DB `copilot_packages`: count before=N/A, after=N/A, delta=N/A, row-write evidence=CHƯA XÁC NHẬN.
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
