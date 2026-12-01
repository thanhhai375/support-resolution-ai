# Báo cáo sửa lỗi và tích hợp FE BE

Bản cập nhật đồng bộ các thao tác trên TicketDetail với dữ liệu máy chủ, nối Kho tri thức và quản lý tài khoản với API, đồng thời tách các tính năng demo khỏi phiên đăng nhập thật.

## Kết quả triển khai

| Hạng mục | Thay đổi |
|---|---|
| Xóa ticket | Frontend chỉ hiển thị nút cho MANAGER và ADMIN, gọi API bằng UUID và cập nhật danh sách sau khi backend xác nhận. Lỗi API được hiển thị tại ticket. |
| Ghi chú ticket | Thêm API đọc và lưu ghi chú nội bộ. Ghi chú lưu trong cơ sở dữ liệu cùng tài khoản tác giả và thời gian tạo. |
| Bản nháp Copilot | TicketDetail đọc gói đã lưu bằng GET. Việc sinh bản nháp mới là thao tác chủ động. Backend chặn tạo lại từ TicketDetail đối với ticket đã xử lý hoặc gói đã duyệt hay từ chối. |
| Trạng thái HOLD | API đọc gói trả trạng thái và lý do tạm giữ. Giao diện hiển thị lý do và khóa thao tác duyệt. Backend trả 409 nếu gói HOLD được gửi duyệt hoặc từ chối. |
| Phê duyệt và PDF | ENGINEER và MANAGER gửi nội dung đã chỉnh sửa kèm quyết định. Frontend kiểm tra phản hồi lưu thành công. Bản APPROVED tải PDF từ API theo vai trò và điều kiện xuất của backend. |
| Tạo ticket và số liệu | Thêm endpoint danh mục sản phẩm và loại ticket. API danh sách trả tổng theo bộ lọc. Frontend đọc đủ các trang để tính Dashboard và Analytics. |
| Kho tri thức | Phiên đăng nhập thật tra cứu, lọc và phân trang qua API. Source Viewer dùng metadata và deep-link khi nguồn cung cấp. |
| Tài khoản | ADMIN có thể liệt kê và tạo tài khoản với bốn vai trò. Tài khoản được lưu trong cơ sở dữ liệu. Đăng ký tự do được điều khiển bằng `ALLOW_PUBLIC_REGISTRATION`, mặc định tắt. Khi bật, tài khoản tự đăng ký luôn là STAFF. |
| AI Settings | Phiên thật hiển thị phiên bản model và giới hạn token đang áp dụng từ API. Các điều khiển cấu hình thử nghiệm chỉ hiện trong phiên demo. |

## Kết quả kiểm thử

- Frontend build thành công và vượt qua kiểm tra TypeScript.
- Playwright đạt 3/3 ca về Citation Viewer, gói HOLD và xóa ticket có xử lý lỗi API.
- Pytest đạt 51/51 ca chọn lọc về xác thực, RBAC, chỉ số RAG và phê duyệt.
- Kiểm tra API với SQLite local xác nhận đăng nhập bằng bốn vai trò, tải danh mục và kho tri thức, lưu rồi đọc lại ghi chú, sinh và đọc bản nháp, lưu bản đã duyệt, tải PDF và xóa ticket.
- Một tiến trình backend mới đọc lại tài khoản ENGINEER từ SQLite lưu file. Bản preview tích hợp trả về hai trích dẫn đã lưu cho ticket mẫu.

## Phạm vi còn lại

- Ghi chú ticket phục vụ trao đổi nội bộ. Gửi cho khách hàng cần tích hợp một kênh gửi riêng.
- AI Settings của phiên thật hiện chỉ đọc. Thao tác chỉnh các tham số chạy Copilot cần hợp đồng cấu hình và cơ chế áp dụng riêng.
- Danh sách thu hồi quyền và token vẫn nằm trong bộ nhớ tiến trình. Tài khoản mới được đọc vào bộ nhớ khi backend khởi động, nên đồng bộ tài khoản và thu hồi giữa nhiều tiến trình cần hoàn thiện trước khi chạy nhiều worker.
- Kiểm thử tích hợp dùng SQLite local. PostgreSQL, Docker Compose và luồng tự đăng ký khi bật cấu hình cần nghiệm thu riêng.
