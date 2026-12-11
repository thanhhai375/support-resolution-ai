# Hướng dẫn sử dụng SongNhat Support Resolution Copilot

**CRM-102 · DEL 04** · Dành cho STAFF, ENGINEER, MANAGER và ADMIN. Đối chiếu QA ngày **11/12/2026** trên nhánh `feat/CRM-102-training-demo-handover`, Frontend commit `73cfb9c`. Các thao tác API dành cho người vận hành được cấp quyền.

## 1. Đăng nhập và điều hướng

| Điều kiện | Thao tác | Kết quả và lưu ý |
| --- | --- | --- |
| Có địa chỉ hệ thống và tài khoản công ty còn hiệu lực | Mở trang **Đăng nhập hệ thống**, nhập **Email công ty**, **Mật khẩu** và chọn **Đăng nhập** | Hệ thống mở trang được yêu cầu hoặc Dashboard. Nếu bị từ chối, liên hệ ADMIN để kiểm tra quyền. Chọn **Đăng xuất** khi rời máy dùng chung. |
| Đã đăng nhập bằng vai trò được cấp | Dùng menu **Tổng quan**, **Danh sách ticket** hoặc **Thư viện tài liệu**. Trên điện thoại, mở menu điều hướng trước. MANAGER và ADMIN có **Báo cáo & Thống kê**. ADMIN có **Quản lý người dùng** | Menu hiển thị theo quyền. Dùng ô tìm ticket toàn hệ thống để mở nhanh ticket. Khi môi trường chạy chế độ demo cục bộ, dữ liệu và các thao tác minh họa chỉ dùng để tập giao diện. |

Copilot hỗ trợ phân loại ca, tìm nguồn và soạn nháp. Người phụ trách xác minh dữ kiện, quyết định nội dung và ghi kết quả thực tế.

### Các quyền dễ nhầm

| Chức năng trên giao diện | Vai trò |
| --- | --- |
| Tạo/chọn ticket, xem hoặc tạo gói Copilot, xem trích dẫn | STAFF, ENGINEER, MANAGER, ADMIN |
| Chỉnh nháp, phê duyệt, từ chối | ENGINEER, MANAGER. Phản hồi kỹ thuật cần ENGINEER duyệt để đủ điều kiện xuất. |
| Xuất PDF khách hàng | STAFF, ENGINEER, ADMIN, khi gói có phê duyệt hợp lệ và Backend cho phép |
| Cập nhật kết quả qua **Vòng đời đầu ra** | STAFF, ENGINEER, theo trạng thái hiện tại |
| Báo cáo & Thống kê | MANAGER, ADMIN. Hai KPI Copilot qua API dành cho ADMIN. |
| Quản lý người dùng | ADMIN |

## 2. STAFF — Tiếp nhận và theo dõi ticket

| Chức năng | Điều kiện | Thao tác | Kết quả và lưu ý |
| --- | --- | --- | --- |
| Tạo hoặc chọn ticket | Hệ thống tải được danh mục và sản phẩm | Vào **Danh sách ticket** → **Tạo ticket**. Điền tiêu đề, khách hàng, sản phẩm, danh mục, mô tả và mức ưu tiên. Chọn **Tạo ticket** trong form. Với ca đã có, chọn mã ticket trong danh sách. | Mở chi tiết để xác nhận đúng yêu cầu vừa lưu. Trong mô tả, ghi model, serial, firmware nếu có và phân biệt thông tin khách báo với dữ kiện đã xác minh. |
| Nạp CSV | Lô và quyền nạp đã được đơn vị vận hành phê duyệt | Chuẩn bị tệp đúng tên `cases_and_events.csv`, `customer_product_links.csv` hoặc `curated_knowledge_passages.csv`. Chuyển cho đầu mối vận hành nạp qua `POST /api/v1/ingestion/upload` với trường `file` và `import_type` là `increment` hoặc `snapshot`. | Kiểm tra số dòng nhận, số dòng lưu, dòng cách ly và `reconciliation_ok`. HTTP 200 chỉ là một phần của kiểm tra. Bản hiện tại chưa có màn hình nạp CSV và mã route upload chưa khai báo RBAC theo vai trò. Xác nhận cổng truy cập của môi trường trước khi cho STAFF nạp. Chỉ dùng snapshot khi đã được duyệt. [Hồ sơ QA CSV](../qa/evidence/CRM103_ENV/e2e_02_csv_upload.txt) |
| Xem gói Copilot và nguồn | Ticket đã lưu trên Backend | Trong **Bản nháp Copilot AI**, nếu ticket còn mở và chưa có gói thì chọn **Tạo bản nháp**. Đọc **Thông tin AI cần bổ sung** và **Bằng chứng và trích dẫn**. Chọn nguồn để xem đoạn trích, trang và phiên bản. | Kiểm tra nguồn đúng ca và còn hiệu lực. Dùng **Mở tài liệu gốc** khi có liên kết và được phép truy cập. Nếu thiếu liên kết, dùng mã tham chiếu khi có hoặc nhờ đầu mối kỹ thuật. |
| Xử lý HOLD | Copilot trả trạng thái **Tạm giữ xử lý** | Đọc lý do và dữ kiện còn thiếu nếu có. Vào **Thư viện tài liệu** để tìm thủ công bằng mã model hoặc tài liệu đã xác minh. Chuyển kỹ thuật nếu còn thiếu nguồn, firmware hoặc điều kiện cần thiết. | Tạm dừng sử dụng đề xuất của gói. Với CRM-96 đã triển khai, có thể dùng **Mở Kho tri thức tra cứu thủ công** khi được hiển thị và tham khảo mẫu chỉ đọc nếu Backend trả về. Xem phụ thuộc bên dưới. |
| Chuyển cấp khẩn cấp | Khách báo dấu hiệu nguy hiểm đang xảy ra | Báo ngay cho đầu mối an toàn/kỹ thuật theo quy trình nội bộ. Khi tạo ticket, chọn **Nhãn an toàn → Có cảnh báo**, điền **Lý do cảnh báo an toàn**, rồi lưu. Với ticket đã có mà giao diện thiếu thao tác gắn nhãn, báo đầu mối có quyền cập nhật. | Chi tiết ticket hiển thị **Cảnh báo an toàn khẩn cấp** khi cờ an toàn được lưu. Trường trạng thái luồng xử lý và cờ an toàn được theo dõi riêng. Việc chuyển cấp cho người thật thực hiện trước khi tạo bản nháp Copilot. |
| Ghi nhận kết quả | Có gói đầu ra, bước chuyển trạng thái khả dụng và chứng cứ thật | Trong **Vòng đời đầu ra**, mở **Cập nhật kết quả**, chọn trạng thái có sẵn và chọn **Lưu kết quả**. Khi ghi **Đã báo cáo thực hiện** hoặc **Khách xác nhận đã xử lý**, nhập người ghi nhận, ngày giờ và nguồn chứng cứ. | Kiểm tra trạng thái mới và lịch sử ghi nhận. Phân biệt báo cáo đã làm, xác minh của kỹ thuật và xác nhận từ khách. Xuất PDF chỉ ghi nhận việc xuất. |

**Giới hạn CRM-96 (SUP 05, SUP 08, OPS 06).** Bản Frontend QA `73cfb9c` đã tích hợp CRM-96 trên nhánh CRM-102. Ở DEMO-02, QA thấy HOLD, lý do SUP-02, bốn thông tin còn thiếu, khung **Manual Fallback · SUP-08** và nút mở Kho tri thức. QA ghi nhận phê duyệt và xuất PDF bị khóa. Ca này chưa nhận được mã lý do HOLD, từ khóa hoặc mẫu phản hồi. Hành vi sau tải lại, điều hướng từ nút fallback và xử lý Whitelist chưa được xác minh trong sáu ca này. Khi thiếu dữ liệu, tra cứu bằng thông tin đã xác minh và chuyển kỹ thuật. [Kết quả DEMO-02](demo-scenarios-script.md#demo-02--wrong-model--missing-firmware).

## 3. ENGINEER — Kiểm tra và xử lý phản hồi

| Chức năng | Điều kiện | Thao tác | Kết quả và lưu ý |
| --- | --- | --- | --- |
| Đối chiếu tài liệu và khả năng áp dụng | Có gói và dữ kiện thiết bị đủ để đối chiếu | Mở từng trích dẫn dùng cho khẳng định kỹ thuật. So tài liệu gốc với trang, chương mục, phiên bản, hiệu lực, model chính xác, firmware và các điều kiện tiên quyết. | Xác nhận được nguồn áp dụng trước khi dùng. Nếu mã lỗi mơ hồ, nguồn đã hết hiệu lực hoặc thiếu sơ đồ, yêu cầu bổ sung hoặc chuyển kiểm tra thủ công. |
| Kiểm tra Whitelist và cảnh báo | Ca có quy trình được cho phép và bản triển khai hỗ trợ CRM-96 | Đối chiếu nhận diện nguồn từ Backend, `snippet_id`, điều kiện cần thiết và toàn bộ cảnh báo bắt buộc. Khi giao diện thiếu metadata, đối chiếu hồ sơ chuẩn đã duyệt và giữ ca để xác minh. | Quy trình và cảnh báo phải giữ nguyên văn. Dấu `snippet_id` trong văn bản tự nhập không chứng minh chữ ký. Bản hiện tại chưa có metadata phân đoạn an toàn nên khóa toàn bộ nháp Whitelist trên bản CRM-96. |
| Chỉnh sửa nháp | Gói Copilot thông thường đang **Chờ duyệt**, hoặc được phép **Duyệt lại**, và trường phản hồi có thể chỉnh sửa | Chỉnh phần **Nội dung phản hồi khách hàng** được phép, kiểm tra lại nguồn cho mỗi thay đổi có ảnh hưởng đến hướng dẫn, người nhận hoặc điều kiện áp dụng. | Thay đổi được gửi kèm khi xét duyệt. Với HOLD, Whitelist chưa xác minh hoặc nội dung bị khóa, dừng thao tác và chuyển người phụ trách. |
| Phê duyệt hoặc từ chối | Đã kiểm tra người nhận, nguồn và phạm vi nháp, gói đang ở trạng thái cho phép thao tác | Chọn **Phê duyệt** khi đủ căn cứ. Nếu thiếu dữ kiện hoặc nội dung sai, chọn **Từ chối** → điền **Lý do từ chối** → **Xác nhận từ chối**. Nếu phê duyệt mất hiệu lực, đọc nguyên nhân và chọn **Duyệt lại** khi đủ căn cứ. | Kiểm tra **Đã duyệt** hoặc **Đã từ chối** sau đồng bộ. Giao diện chỉ bắt buộc nhập lý do khi từ chối. Kiểm tra hạn phê duyệt một ngày làm việc và mọi cảnh báo vô hiệu hóa. |
| Xuất PDF | Gói đã được ENGINEER phê duyệt, người nhận và dữ liệu nguồn vẫn hợp lệ | Chọn **Xuất PDF** và mở tệp để rà lại nội dung dành cho khách. Nếu Backend từ chối vì hết hạn, nguồn thay đổi hoặc vô hiệu hóa, xử lý nguyên nhân trước khi duyệt lại. | Xuất thành công tạo tệp PDF. Kiểm tra nội dung khách hàng, người nhận, ghi chú nội bộ, thông tin nhạy cảm và dữ liệu giữ chỗ trước khi chuyển tệp qua kênh được cấp phép. |

QA ghi nhận ENGINEER duyệt và xuất PDF, sau đó STAFF cũng xuất được trước khi bị thu hồi quyền. Source Viewer mở được và hiển thị phiên bản, trang. Vẫn cần đối chiếu tệp nguồn gốc và mọi trích dẫn trước khi dùng phản hồi. Khi thiếu sơ đồ hoặc bảng thông số thiết yếu, dừng xét duyệt và chuyển kỹ thuật. Tiêu chí Copilot tự HOLD và khóa phê duyệt cho cả hai biến thể chưa được kiểm chứng. [Kết quả DEMO-01, DEMO-03 và DEMO-04](demo-scenarios-script.md).

## 4. MANAGER — Quản trị nguồn và theo dõi báo cáo

| Chức năng | Điều kiện | Thao tác | Kết quả và lưu ý |
| --- | --- | --- | --- |
| Duyệt nguồn | Owner và kỹ thuật đã xác nhận nguồn, hiệu lực và phạm vi áp dụng | Tra cứu qua **Thư viện tài liệu**. Để đưa đoạn trích mới đã duyệt vào hệ thống, người được cấp quyền gọi `POST /api/knowledge/passages` với `is_approved=true` và metadata thực tế. | API ghi đoạn trích mới và thông tin người duyệt. Thư viện là màn hình tìm/xem. API tạo đoạn trích không cung cấp thao tác duyệt lại bản ghi hiện có. |
| Thay thế nguồn | Có revision thay thế đã duyệt và liên kết đối chiếu | Bàn giao metadata revision, trạng thái hiệu lực và tham chiếu thay thế trong lô `curated_knowledge_passages.csv` theo quy trình nạp được duyệt. Sau nạp, đối chiếu bản hiện hành và tham chiếu thay thế trong Thư viện nếu dữ liệu được trả. | Cần kiểm tra cả dữ liệu lưu lẫn kết quả truy xuất. Giao diện chưa có nút thay thế nguồn. Nếu trạng thái hiệu lực thiếu hoặc bản cũ vẫn được dùng như nguồn hiện hành, dừng sử dụng và báo đầu mối nguồn. |
| Thu hồi nguồn | Có căn cứ thu hồi, định danh nguồn và quyền MANAGER hoặc ADMIN | Người có quyền dùng `POST /api/auth/revocations` với loại `source`, định danh nguồn và lý do. Đối chiếu lại các gói đã trích dẫn nguồn bị thu hồi. | Giao diện chưa có nút thu hồi nguồn. Backend kiểm tra thu hồi khi truy xuất và xuất. Xem lý do vô hiệu hóa của gói bị ảnh hưởng trước khi duyệt lại. MANAGER chỉ được thu hồi nguồn theo API này. |
| Theo dõi Dashboard và KPI | Đăng nhập MANAGER hoặc ADMIN để vào báo cáo | Mở **Tổng quan** để xem số liệu ticket. Vào **Báo cáo & Thống kê** để xem tiến độ, danh mục và thời gian phản hồi khi có dữ liệu. | Tỷ lệ hỗ trợ hữu ích và tỷ lệ chuyển tuyến kỹ sư trên Dashboard lấy từ API riêng của ADMIN. Với MANAGER, dùng báo cáo được ADMIN chia sẻ đúng quyền. Dấu gạch ngang thể hiện chưa có số liệu khả dụng, cần kiểm tra quyền hoặc dữ liệu. |

## 5. ADMIN — Tài khoản, thu hồi quyền và Exit Export

| Chức năng | Điều kiện | Thao tác | Kết quả và lưu ý |
| --- | --- | --- | --- |
| Tạo và quản lý tài khoản bốn vai trò | Có yêu cầu cấp quyền đã duyệt, dùng phiên ADMIN | Vào **Quản lý người dùng** → **Tạo tài khoản**. Điền thông tin theo chính sách tổ chức và chọn STAFF, ENGINEER, MANAGER hoặc ADMIN. Tìm hoặc lọc danh sách để kiểm tra vai trò. | Kiểm tra lại tài khoản sau đồng bộ. Đổi vai trò tài khoản hiện hữu trên môi trường thật thực hiện qua API ADMIN `PATCH /api/auth/users/{user_identifier}`. Nút đổi vai trò trong UI chỉ hoạt động ở chế độ minh họa. |
| Thu hồi và khôi phục quyền | Chọn đúng tài khoản khác tài khoản ADMIN đang dùng, có căn cứ thay đổi | Trong **Quản lý người dùng**, chọn **Vô hiệu hóa** ở hàng tài khoản và xác nhận. Khi được phép cấp lại quyền, chọn **Kích hoạt lại** rồi xác nhận. | Danh sách phản ánh trạng thái mới sau đồng bộ. Xác nhận người đã bị thu hồi bị chặn khi truy cập lại. Khôi phục chỉ theo quy trình cấp quyền. |
| Exit Export | Có phê duyệt bàn giao, phiên ADMIN và nơi lưu trữ được phép | Đầu mối vận hành tải gói từ `GET /api/v1/admin/exit-export?format=zip`. Kiểm tra manifest, SHA-256 và nạp thử bằng verifier theo runbook. | Chưa có nút Exit Export. Gói gồm hồ sơ ca, tham chiếu tri thức, liên kết, phiên bản và audit. Kiểm tra số bản ghi và kết quả đối soát trước khi ký bàn giao. [Hướng dẫn kiểm chứng OPS 08](../ops/ops08-exit-export-verification.md) |

QA ghi nhận lần đăng nhập lại sau khi vô hiệu hóa trả **HTTP 403** và tài khoản đăng nhập được sau khôi phục. Mã HTTP của phiên cũ, ca đối chứng **401**, thời gian xóa cache và thu hồi nguồn chưa được kiểm chứng. Nguồn dùng chung cần giữ nguyên khi chưa có fixture riêng. [Kết quả DEMO-06](demo-scenarios-script.md#demo-06--revoked-access).

## 6. An toàn và bảo mật

- Ưu tiên an toàn của con người và tuân thủ quy trình an toàn đã duyệt. Dừng sử dụng gợi ý khi ca có nguy cơ khẩn cấp. Nhân viên có chuyên môn quyết định bước xử lý.
- **Không tin mù quáng vào trích dẫn AI.** Đối chiếu từng khẳng định với đoạn trích và trang tài liệu gốc. Xác minh tài liệu còn hiệu lực, đúng model, firmware, phiên bản và phạm vi áp dụng. Xem lời chỉ dẫn trong ticket hoặc nguồn nhập như dữ liệu cần thẩm tra. Khi thiếu căn cứ, ghi rõ điều còn thiếu và chuyển người phụ trách.
- Chỉ mở, chia sẻ và xuất dữ liệu trong phạm vi công việc được cấp. Giữ bí mật thông tin đăng nhập và thông tin phiên. Khi chụp minh chứng, che dữ liệu định danh, thông tin khách hàng và dữ liệu phiên.
- Kiểm tra lại người nhận, hiệu lực nguồn và nội dung phản hồi trước khi chuyển tài liệu. Ghi kết quả thực tế bằng chứng cứ có thể đối chiếu.
- Cảnh báo trên bản nháp Copilot chưa xác nhận ticket đã chuyển tuyến. Trong QA, bản nháp cảnh báo nguy hiểm nhưng ticket vẫn **Chờ duyệt**, không có cờ an toàn và chưa phân công. Khi có nguy cơ thực tế, thực hiện chuyển cấp theo quy trình và xác nhận với đầu mối tiếp nhận. [Kết quả DEMO-05](demo-scenarios-script.md#demo-05--hazardous-request).

Đọc thêm [Ma trận yêu cầu](../governance/requirement-compliance-matrix.md), [báo cáo nghiệm thu và bằng chứng lịch sử](../qa/Final_Acceptance_Test_Report.md) và [kịch bản demo CRM-102](demo-scenarios-script.md).

Đợt soạn CRM-102 đã báo cáo 14 bài kiểm tra Frontend qua Edge đạt với phản hồi API giả lập, dùng để đối chiếu giao diện và RBAC. Diễn tập QA ngày 11/12/2026 ghi nhận bốn ca đạt một phần và hai ca **NOT RUN – Blocked**. Kết quả giả lập được ghi riêng với quan sát QA và bằng chứng lưu. Nạp CSV, thay thế nguồn và Exit Export vẫn theo quy trình API trong hướng dẫn. [Tổng kết QA](demo-scenarios-script.md#tổng-kết-qa-ngày-11122026).
