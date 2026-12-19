# CRM-128 | Biên bản chạy thử Docker

Ngày 18/12/2026, build ứng viên `7b25dc88b1db0126d4d34da7de95657a574b48cd`.
Docker riêng: backend, PostgreSQL và Camunda healthy; db-init thoát mã 0.
Một ticket giả lập: login HTTP 200, tạo ticket HTTP 201, Copilot HTTP 200 COMPLETED.
Ticket `f1c52205-a61f-42f5-8d03-08576e656789`: PostgreSQL lưu ticket và 1 package.
API trả retrieval 18 ms, generation dự phòng 33 ms, tổng hai bước 51 ms.
Gemini tắt. Đây là kết quả của một ca chạy thử, không phải P95 hoặc nghiệm thu.
