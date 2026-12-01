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
