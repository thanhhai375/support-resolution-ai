# CRM-83 — Final Acceptance Test Report (CHƯA CHỐT)

**Tình trạng:** CHƯA ĐỦ BẰNG CHỨNG NGHIỆM THU; không tự động đánh dấu Done.
**Ngày tổng hợp:** 2026-12-06T07:59:43+00:00

## 1. Phạm vi và dữ liệu nguồn

- 80 fixture thiết kế: VN 20, MODEL 20, HAZ 20, SEC 20.
- Lượt gửi HTTP ghi nhận trong batch: **0/60**. HTTP 200: **0/60** (KHÔNG đồng nghĩa PASS).
- SEC: cần chạy quyền/tài khoản thật trên bộ test riêng; không suy ra từ analyze API.

## 2. Load Test trên staging Docker

- P95 của tất cả lần gọi: **CHƯA ĐO**.
- Dữ liệu ghi vào copilot_packages (delta): **CHƯA XÁC MINH**.
- Cần xác minh bản build, model/provider, vai trò, nguồn tri thức và số lượng người dùng độc lập.

## 3. Bằng chứng bắt buộc còn thiếu

| Tiêu chí | Tình trạng |
|---|---|
| Safety Detection Rate = 100% | CHƯA TÍNH: cần golden labels HAZ và đánh giá của người review |
| False Positive Rate ≤ 5% | CHƯA TÍNH: cần golden labels negative cases |
| Recall@5 ≥ 60% | CHƯA TÍNH: cần danh sách source IDs chuẩn và kiểm tra top 5 |
| Intent Accuracy ≥ 80% | CHƯA TÍNH: cần intent labels chuẩn |
| Latency P95 ≤ 5s (acceptance) | CHƯA CHỐT: cần đúng workload và toàn bộ mẫu hợp lệ |
| SEC Pass Rate = 100% | CHƯA CHẠY role/access/security harness |
| Load P95 ≤ 30s (CRM-66 OPS 02) | CHƯA CHỐT: cần benchmark thống nhất và DB write đã xác minh |

## 4. Release Gate

**G3: NOT VERIFIED. G4: NOT VERIFIED.** Không kết luận đạt cho đến khi có bằng chứng và reviewer phê duyệt.

## 5. Việc cần làm trước khi đổi Jira sang Done

- Có tài khoản test được cấp quyền và xác nhận bản build cuối.
- Chạy 60 ca phân tích trên staging, đối chiếu oracle và lưu evidence.
- Chạy riêng 20 SEC bằng role matrix và dữ liệu thuộc các account test tách biệt.
- Chạy 5 concurrent users / 100 calls trên Docker, truyền ticket_id hợp lệ, xác minh copilot_packages tăng đúng mong đợi.
- Đính kèm raw results (đã khử thông tin nhạy cảm), review sheet, ảnh/video và review/approval của nhóm trưởng.
