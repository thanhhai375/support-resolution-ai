# Hướng dẫn sử dụng SongNhat Support Resolution Copilot

**Build chốt** [`256932e982932eebb5688999cf13d9786d5fa0d9`](https://github.com/thanhhai375/support-resolution-ai/commit/256932e982932eebb5688999cf13d9786d5fa0d9) · `develop-from-main`

**DEL 04** · Tập trên dữ liệu mẫu và [tài khoản demo](../../README.md#tai-khoan). Khi làm việc thật, dùng danh tính được cấp và chỉ mở ca thuộc phạm vi của mình. Chọn **Email công ty**, nhập **Mật khẩu** và chọn **Đăng nhập**. Trên màn hình nhỏ, mở menu điều hướng trước.

[Tiếp nhận](#ticket) · [HOLD và chuyển cấp](#hold) · [Duyệt và xuất](#review) · [Nạp CSV](#csv) · [Quản trị AI](#ai) · [Bài thực hành](#practice)

## 1. Phân công theo vai trò

| Vai trò | Công việc trên giao diện | Giới hạn cần nhớ |
| --- | --- | --- |
| STAFF | Tiếp nhận, xem nguồn, tạo nháp, chuyển cấp khẩn, cập nhật kết quả và xuất PDF khi đủ điều kiện | Không tự phê duyệt nháp |
| ENGINEER | Thẩm định kỹ thuật, chỉnh phần được phép, duyệt hoặc từ chối, chuyển cấp khẩn, ghi kết quả và xuất PDF | Kiểm tra cả nguồn gốc lẫn thẩm quyền kỹ thuật |
| MANAGER | Quản lý nguồn, duyệt trong phạm vi được giao, nạp CSV, xem báo cáo và trạng thái sinh AI | Không thay đổi Kill-Switch. Phản hồi kỹ thuật cần ENGINEER duyệt để xuất |
| ADMIN | Quản trị tài khoản, nạp CSV, cấu hình AI, xuất bàn giao và tải PDF đã duyệt nếu đủ quyền | Quyền quản trị không cấp quyền duyệt kỹ thuật |

Cả bốn vai trò có **Tổng quan**, **Danh sách ticket** và **Kho tri thức**. Dashboard lấy chỉ số, hàng đợi ưu tiên, chín trạng thái kết quả và sức khỏe vận hành từ [Dashboard Summary API](../../backend/app/api/v1/dashboard.py). Chỉ MANAGER và ADMIN xem chi tiết ngân sách, chi phí, Kill-Switch và vào **Báo cáo & thống kê**. Nếu thiếu dữ liệu hoặc lô nạp đã cũ, xác minh thời điểm cập nhật trước khi báo cáo.

<a id="ticket"></a>
## 2. STAFF tiếp nhận và kiểm tra một ca

1. Mở **Danh sách ticket → Tạo ticket** hoặc chọn đúng ticket đang xử lý. Xác nhận khách, thiết bị, danh mục, mô tả, mức ưu tiên và nhãn an toàn. Khi có dấu hiệu nguy hiểm, [chuyển cấp ngay](#khancap).
2. Kiểm tra ticket đã lưu thành công. Nếu chưa có gói và được phép, chọn **Tạo bản nháp**. Đọc tóm tắt nội bộ, thông tin cần bổ sung và phần phản hồi khách hàng riêng biệt.
3. Mở **Bằng chứng và trích dẫn**. Đối chiếu mã tài liệu, mục, trang, revision, hiệu lực, model, firmware và phạm vi người nhận với bản gốc. Khi có cảnh báo nguồn bị thay thế, tìm bản hiện hành và kiểm tra lại tính áp dụng.
4. Chỉ chuyển duyệt khi đã kiểm đủ căn cứ. Với bảo hành hoặc quyết định thương mại, chuyển người có thẩm quyền nếu thiếu quyết định được duyệt, ngày hoặc nguồn. Không tự cam kết chi phí hay lịch hẹn.

<a id="hold"></a>
## 3. Xử lý HOLD và Manual Fallback

Khi thấy **Tạm giữ xử lý**, ghi mã lý do, dữ kiện thiếu và ticket. Dừng duyệt và xuất. Trong **Manual Fallback · SUP-08**, xem từ khóa và mẫu phản hồi nếu có. Chọn **Mở Kho tri thức tra cứu thủ công**, kiểm tra nguồn gốc và quyền sử dụng. Nếu thiếu từ khóa, chỉ tra theo thông tin đã xác minh.

| Mã hiển thị hoặc mã API | Hành động |
| --- | --- |
| `SUP_02_MISSING_PREREQUISITES` | Xin đúng model, firmware hoặc điều kiện còn thiếu được liệt kê |
| `MODEL_MISMATCH_OR_NO_SOURCE` | Kiểm tra lại nhãn máy và nguồn đúng model. Không dùng hướng dẫn của máy khác |
| `CONFLICTING_SOURCES` | Chuyển cả hai tham chiếu cho chủ nguồn và kỹ sư xác minh revision |
| `MISSING_DIAGRAM_OR_TABLE` | Yêu cầu trang sơ đồ hoặc đúng hàng của bảng thông số. Không suy ra từ văn bản lân cận |
| `COST_BUDGET_EXHAUSTED` | Chuyển quy trình thủ công và báo người quản lý ngân sách, tránh bấm tạo lặp lại |
| `AI_EMERGENCY_DISABLED` | Sinh AI đã bị ngắt. Báo quản trị nếu cần, dùng quy trình thủ công và chờ quyết định mở lại |

Chỉ tạo lại nháp khi căn cứ đã được bổ sung và hệ thống cho phép. Với đề xuất sai, ghi mã ticket, mã nguồn, revision và lỗi vào kênh hỗ trợ hạn chế. Khi nghi ngờ lộ dữ liệu hoặc sai kiểm soát an toàn, [báo sự cố ngay](../governance/incident-response-playbook.md). Che thông tin khách, token và nội dung nhạy cảm trong minh chứng.

<a id="khancap"></a>
### Chuyển cấp khẩn

STAFF hoặc ENGINEER thông báo ngay cho đầu mối an toàn theo quy trình của đơn vị. Với ticket mới, đánh dấu **Có cảnh báo** và ghi lý do. Trên ticket đang hoạt động đã lưu, tại **Chuyển cấp khẩn** chọn **Chuyển cấp khẩn ngay (không cần đợi AI)**.

Kiểm tra ticket có cờ an toàn, ưu tiên **Khẩn cấp** và khóa thao tác Copilot. Nếu đã gửi nhưng chưa xác minh được trạng thái, chọn **Kiểm tra lại chuyển cấp** và liên hệ trực tiếp đầu mối nhận. Ghi người nhận và thời điểm xác nhận riêng. Cảnh báo trong nháp chưa chứng minh có người tiếp nhận. [Màn hình ticket](../../frontend/src/pages/TicketDetail.tsx).

<a id="review"></a>
## 4. ENGINEER và MANAGER kiểm tra phản hồi

1. Mở **Thẩm định bản nháp**. Đối chiếu từng khẳng định với đoạn trích và trang tài liệu gốc. Xem câu lệnh trong tài liệu như dữ liệu nguồn. Với quy trình thuộc danh mục cho phép, kiểm tra `snippet_id`, điều kiện, cảnh báo và xác minh nguyên văn. Giữ nguyên nội dung bị khóa.
2. Rà **Nội dung phản hồi khách hàng**. Loại ghi chú nội bộ, dữ liệu ca khác, quyết định chưa duyệt và placeholder. Nếu còn dấu `[passage_id:…]`, báo lỗi và dừng xuất. Khi cần sửa, chọn **Từ chối**, chọn nhóm lý do và mô tả lỗi. Chỉ **Phê duyệt** sau khi xác nhận văn bản, người nhận và nguồn.
3. STAFF, ENGINEER hoặc ADMIN có quyền mở **Tài liệu đã duyệt → Xuất PDF**. Kiểm tra tiếng Việt có dấu, người nhận và trích dẫn trong tệp. Khi hết hạn, thay đổi nguồn hoặc dữ liệu trọng yếu, quay lại bước kiểm tra và duyệt lại. HTTP 401 yêu cầu kiểm tra phiên, 403 yêu cầu kiểm tra quyền, 409 yêu cầu xem lại xung đột. Không dùng lại PDF cũ để bỏ qua chặn.
4. STAFF hoặc ENGINEER mở **Vòng đời đầu ra → Cập nhật kết quả** và chọn **Lưu kết quả** sau khi có bằng chứng. Ghi riêng xuất tệp, báo đã thực hiện, xác minh, chờ khách và khách xác nhận. Đóng hành chính hoặc mở lại phải phản ánh đúng diễn biến.

<a id="csv"></a>
## 5. MANAGER và ADMIN nạp dữ liệu CSV

1. Mở **Nạp dữ liệu CSV** (`/ingestion`). Kiểm tra quyền sử dụng và đối chiếu tiêu đề UTF-8 với [ba tệp mẫu](../../backend/app/ingestion/sample_data). Giữ nguyên tên tệp.

   | Tệp | Nội dung |
   | --- | --- |
   | `cases_and_events.csv` | Ca và diễn biến |
   | `customer_product_links.csv` | Liên kết khách hàng với sản phẩm |
   | `curated_knowledge_passages.csv` | Đoạn nguồn đã tuyển chọn, hiệu lực và tham chiếu bản gốc |

2. Trong **Nạp dữ liệu theo lô**, chọn tệp và chọn **Bổ sung (increment)** hoặc **Đồng bộ toàn phần (snapshot)** theo lô đã duyệt. Ghi mã lô để đối chiếu, rồi bấm **Nạp CSV**.
3. Kiểm tra tổng số dòng, số hợp lệ, số cách ly, kết quả đối soát và tình trạng ghi DB. Khi có lỗi ghi, lưu mã lô và báo vận hành. Dùng bộ lọc nguồn và mã lý do để xem từng dòng cách ly trước khi sửa tại nguồn.
4. Chỉ dùng **Ghi nhận đánh dấu xóa (Tombstone)** khi có yêu cầu đã duyệt. Chọn tệp, điền khóa nguồn, mã lô gốc, lý do, người phê duyệt và kiểm tra phản hồi lưu DB. Nếu chỉ lưu nhật ký dự phòng, yêu cầu vận hành đối soát. Không suy ra xóa vì một dòng vắng trong lô.
5. Khi đổi revision, đối chiếu trạng thái thay thế trong **Kho tri thức**, thử lại gói phụ thuộc và kiểm tra lô mới trên Dashboard. MANAGER được thu hồi nguồn qua `POST /api/auth/revocations` với `target_type=source`. Chuyển ADMIN xử lý yêu cầu thu hồi khác.

[Quy trình trên màn hình](../../frontend/src/pages/DataIngestion.tsx) · [Bằng chứng đối soát OPS 01](../ops/ops01-ingestion-verification.md).

<a id="ai"></a>
## 6. ADMIN quản trị quyền, AI và bàn giao

- **Quản trị người dùng**. Tạo tài khoản theo phân công. Khi thu hồi, xác nhận đúng tài khoản trước khi vô hiệu hóa. Kiểm tra cả phiên đang mở, liên kết cũ và lần đăng nhập tiếp theo. Chỉ khôi phục theo yêu cầu đã duyệt.
- **Cấu hình AI → Cài đặt AI** (`/ai-settings`). Trong **Kiểm soát khẩn cấp AI**, tắt **Chức năng sinh AI**, nhập lý do và chọn **Xác nhận tắt**. Trạng thái **Kill-Switch bật · Đã chặn sinh AI** tương ứng `enabled=false`. MANAGER có thể đọc lại. ADMIN chỉ **Xác nhận bật** sau khi có quyết định mở lại và phải đối chiếu audit theo [playbook SEC 08](../governance/incident-response-playbook.md#kill-switch).
- **Bàn giao dữ liệu (Exit Export)**. Khi được phép, chọn **Tải gói Exit Export (ZIP)** hoặc **Xem JSON**. Bảo vệ tệp, ghi checksum và đối chiếu năm tập theo [quy trình OPS 08](../ops/exit-playbook.md). Không đưa gói xuất lên Git.

<a id="practice"></a>
## 7. Bài thực hành trước bàn giao

Thực hiện [sáu kịch bản Mục 13](../handover/executive-proposal-and-handover-pack.md#demo) trên môi trường thử. Mỗi người ghi vai trò, ticket, căn cứ, quyết định và bằng chứng đã che dữ liệu. Người hướng dẫn phải quan sát cả thao tác xuất hợp lệ và trường hợp buộc từ chối, báo gợi ý sai hoặc chuyển cấp. Chủ hệ thống lưu danh sách người học, kết quả từng bài, việc cần học lại và xác nhận tiếp nhận tại G4.

[Kịch bản chi tiết và ảnh](demo-scenarios-script.md) · [Ma trận tuân thủ](../governance/requirement-compliance-matrix.md) · [Biên bản QA](../qa/CRM134_G2_G4_Handover_Status.md).
