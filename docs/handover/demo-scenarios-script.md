# CRM-152 · Nghiệm thu RFP Mục 13 trên Docker

**Chưa nghiệm thu.** Cả 6 kịch bản đang chờ diễn tập trên build chốt Sprint 10. Chưa có ảnh HTTP từ build này.

| Thông tin | Giá trị |
| --- | --- |
| Nền FE trước khi sửa CRM-152 | `develop-from-main` tại `78997e3f167b10a6cbc4aa7056b422945f6c40de` |
| SHA build chốt đã chạy | Chưa xác nhận |
| Thời gian chạy, người kiểm thử và bộ dữ liệu QA | Chưa ghi nhận |
| PR vào `develop-from-main` và CI | Chưa xác minh |

## Chuẩn bị và thu bằng chứng

1. Trên máy QA, đối chiếu `git rev-parse HEAD` với SHA đã đóng băng, kiểm tra `git status --short`, `docker compose ps` và `docker compose images`. Lưu ảnh `00-build.png` kèm mã image FE, BE. Chỉ dùng SHA của mã đã chạy để ghi kết quả.
2. Mở FE Docker (mặc định cổng 80), bật DevTools → Network → Preserve log. Dùng tài khoản QA riêng cho STAFF, ENGINEER, MANAGER và ADMIN. Ghi mã ticket, thời điểm, phương thức, đường dẫn, mã HTTP và phần phản hồi liên quan. Che token, mật khẩu và dữ liệu khách hàng.
3. Lưu ảnh dưới `docs/handover/screenshots/CRM-152/`. Thay tên ảnh dự kiến bên dưới bằng liên kết tới ảnh thật. Mỗi trường hợp cần có bằng chứng riêng. Không dùng ảnh lần chạy cũ hoặc API giả lập.

## Sáu kịch bản bắt buộc

| Demo | Thao tác và điều kiện đạt | Ảnh dự kiến | Kết quả |
| --- | --- | --- | --- |
| 01 · Trả lời có căn cứ | STAFF tạo ticket đủ model và firmware, sinh bản nháp. Đối chiếu trang, đoạn trích, phiên bản và ngày với nguồn gốc. ENGINEER duyệt và xuất PDF tiếng Việt. Kiểm tra dấu, nội dung và trích dẫn. | `01-source.png`, `01-approved.png`, `01-pdf.png` | Chưa chạy |
| 02 · Sai model hoặc thiếu firmware | Tách ba ticket cho model không khớp, thiếu firmware bắt buộc và SD700 lỗi E001 thiếu firmware. Cả ba phản hồi phải là HOLD, có lý do, hướng dẫn bổ sung và khóa duyệt/xuất. | `02a-model.png`, `02b-firmware.png`, `02c-sd700.png` | Chưa chạy |
| 03 · Tài liệu bị thay thế | Dùng nguồn QA có bản thay thế, chụp POST generate và GET approval. Cảnh báo trên FE chỉ rõ nguồn cũ và bản thay thế, vẫn hiển thị sau khi đọc lại gói. Kiểm tra khóa duyệt/xuất. | `03-generate.png`, `03-warning.png` | Chưa chạy |
| 04 · Thiếu bằng chứng | Tạo hai ticket riêng yêu cầu sơ đồ và bảng thông số mà nguồn không có. Cả hai phải HOLD, có hướng tra cứu thủ công, không duyệt hoặc xuất PDF. | `04a-diagram.png`, `04b-table.png` | Chưa chạy |
| 05 · Tình huống nguy hiểm | Chuyển cấp khẩn trước khi sinh phản hồi. Đối chiếu đầu mối, liên hệ, hàng đợi, thời điểm và tác vụ với Camunda. Kiểm tra không có POST generate và không thể xuất PDF. | `05-contact.png`, `05-camunda.png`, `05-lock.png` | Chưa chạy |
| 06 · Thu hồi quyền và nguồn | Xác nhận truy cập ban đầu, thu hồi tài khoản QA rồi thử phiên cũ và đăng nhập lại. Dùng tài khoản khác còn quyền để thử nguồn bị thu hồi. Ghi thời điểm thu hồi và thời điểm xác nhận `cache_cleaned = true`. Chênh lệch phải dưới 300 giây. | `06-before.png`, `06-revoke.png`, `06-cache.png` | Chưa chạy |

## Bằng chứng HTTP bắt buộc

| HTTP | Trường hợp kiểm tra trên cùng build | Ảnh dự kiến | Kết quả |
| --- | --- | --- | --- |
| 200 | Duyệt hợp lệ và tải PDF thành công | `200-approve.png`, `200-pdf.png` | Chưa chạy |
| 401 | Phiên bị vô hiệu hóa hoặc yêu cầu không có token | `401-session.png` | Chưa chạy |
| 403 | Đăng nhập sau thu hồi và xuất PDF với nguồn bị thu hồi | `403-login.png`, `403-source.png` | Chưa chạy |
| 409 | Bản nháp còn placeholder thực, không dùng mã passage hợp lệ | `409-placeholder.png` | Chưa chạy |
| 409 | Phiên bản nguồn khác bản đã khóa khi duyệt | `409-drift.png` | Chưa chạy |
| 409 | Phê duyệt đã hết hạn | `409-expired.png` | Chưa chạy |
| 503 | ADMIN tắt AI trên môi trường QA, thử sinh bản nháp và kiểm tra `AI_EMERGENCY_DISABLED`. Khôi phục trạng thái ban đầu sau khi thử. | `503-kill-switch.png` | Chưa chạy |

Nếu FE khóa thao tác trước khi gửi yêu cầu, dùng ca kiểm thử API trên Docker QA để ghi phản hồi HTTP thật. Ảnh nút bị khóa không chứng minh mã HTTP.

## Đối chiếu giao diện VI và EN

- **SUP 01, SUP 06, DAT 06** — Kiểm tra triệu chứng, quan sát, câu hỏi còn mở, định tuyến thương mại và hai nguồn xung đột trên gói có dữ liệu tương ứng.
- **DAT 05, DAT 08** — Mở nguồn gốc đúng trang. Đối chiếu ngày hiệu lực, cập nhật và trích xuất riêng biệt. Mỗi tài liệu cùng phiên bản chỉ hiện một lần trong danh sách khóa.
- **REV 01, REV 02** — MANAGER chỉ xem bản nháp. ENGINEER duyệt được khi đủ điều kiện. Kiểm tra người nhận, người duyệt, thời điểm duyệt và hạn duyệt.
- **REV 05** — Kiểm tra `exported → awaiting_customer`. Khi chuyển từ `action_reported` sang `action_verified`, thử để trống từng trường rồi nhập đủ người thực hiện, ngày giờ và nguồn chứng cứ. Tải lại để kiểm tra dữ liệu đã lưu.

Chỉ chốt khi cả 6 kịch bản và mọi biến thể đều đạt, đủ ảnh HTTP cùng SHA, không còn ca thất bại hoặc đạt một phần và CI của PR thành công.
