# Mô hình giá trị và điều khoản vận hành SongNhat

**Phụ trách** Từ Minh Von (Governance / Docs)

**Căn cứ** SongNhat Vietnam Support Resolution Copilot RFP, Mục 2, 9, 11–13, Phụ lục D và Phụ lục E (trang 23–24). Xem [ma trận tuân thủ](./requirement-compliance-matrix.md) để đối chiếu DEL 05–06 và các kiểm soát liên quan.

## Giả định và phạm vi tính

- Phụ lục E dùng **800 ca hợp lệ riêng biệt/tháng**, một gói khởi tạo mỗi ca, 8 phút làm thủ công và 5 phút có trợ lý, đã gồm duyệt, sửa và chuyển về làm thủ công. Đơn giá công đầy đủ là **150.000 VND/giờ**. Giá trị là công suất nhân sự giải phóng. Chỉ ghi nhận tiết kiệm tiền mặt khi chi tiêu thực tế giảm. Không tính thêm doanh thu, giảm downtime hay giảm chi phí bảo hành.
- Ba tháng đầu chưa có lợi ích và chưa phát sinh khoản biến đổi định kỳ. Chi phí xử lý/lần nhập đầu thuộc chi phí khởi tạo. Vận hành cố định từ tháng 1. Từ tháng 4 có 33 tháng sử dụng với dự phòng **500 VND/gói khởi tạo** và 6 giờ bảo trì tri thức/tháng. Gói lỗi hoặc HOLD vẫn được tính. Gọi lại trong một gói dùng chung ngân sách gói. Khởi tạo lại là gói mới và không tạo thêm ca tiết kiệm.
- Mức 800 gói/tháng là trần core, với 15 người dùng định danh, tối đa 5 đồng thời, 2 dòng sản phẩm và tối đa 300 đoạn tuyển chọn. Mỗi gói giới hạn 2 lượt sinh/sửa, mỗi lượt 8.000 token đầu vào và 1.200 token đầu ra, tối đa 1.600 lượt/tháng. Các số này là biên dự toán RFP. Báo giá phải khai biểu giá theo bậc, mức tối thiểu giấy phép, giới hạn thuê bao, tỷ giá, phí lưu trữ/retention, embeddings nếu có, thời gian truy xuất và mọi lượt gọi gồm retry/tái sinh. Khi cạn ngân sách, hiển thị lý do và chuyển sang thao tác thủ công. Mọi tăng trần hoặc đổi model cần chủ sở hữu duyệt bằng văn bản trước khi chi.
- Bảng tính **chưa gồm VAT**, bằng VND danh nghĩa, không chiết khấu, không lạm phát hoặc tài trợ. Khi có báo giá, xác nhận VAT theo từng dòng và khả năng khấu trừ. Dòng tiền thanh toán bằng tiền trước thuế cộng VAT áp dụng. So sánh chi phí kinh tế sau khi loại phần VAT được khấu trừ. Khoản công nội bộ được hạch toán riêng. Với chi phí niêm yết ngoại tệ, chốt tỷ giá quy đổi và dự phòng theo báo giá. Các mức dưới đây là giả định của Phụ lục E hoặc phân bổ minh họa, không phải bảng giá nhà cung cấp.

## Dự toán ba năm cho phương án Custom

Đơn vị **VND**, ở trần 800 gói/tháng. Phụ lục E cho tổng khởi tạo nhà cung cấp 90 triệu và cố định 2 triệu/tháng. Phân bổ chi tiết bên dưới dùng để lập dự toán và cần thay bằng báo giá. Khoản công nội bộ được cộng để so sánh tổng chi phí kinh tế.

| Hạng mục | Cơ sở | Năm 1 | Năm 2 | Năm 3 | Tổng 3 năm |
| --- | --- | ---: | ---: | ---: | ---: |
| Discovery | Trần đề xuất, gồm baseline, quyền dữ liệu, so phương án, quyết định G0 | 10.000.000 | 0 | 0 | 10.000.000 |
| Implementation · triển khai core | Tích hợp, cấu hình và triển khai | 54.000.000 | 0 | 0 | 54.000.000 |
| Implementation · nhập và tuyển chọn đầu | Chuẩn bị/kiểm tra lần đầu trong phạm vi đã thống nhất | 10.000.000 | 0 | 0 | 10.000.000 |
| Implementation · kiểm thử | Kiểm thử triển khai và chuẩn bị bằng chứng | 10.000.000 | 0 | 0 | 10.000.000 |
| Implementation · đào tạo | Hướng dẫn người dùng và người quản trị | 6.000.000 | 0 | 0 | 6.000.000 |
| Operation · hosting | 1.200.000/tháng, gồm dự phòng lưu trữ và backup trong phạm vi core | 14.400.000 | 14.400.000 | 14.400.000 | 43.200.000 |
| Operation · hỗ trợ | 800.000/tháng, phân bổ giả định cho hỗ trợ và bảo hành | 9.600.000 | 9.600.000 | 9.600.000 | 28.800.000 |
| Operation · license | Giả định 0 phí license bổ sung cho core Custom; xác nhận điều khoản và phụ thuộc | 0 | 0 | 0 | 0 |
| LLM usage | 500 × 800 × số tháng có sử dụng (9/12/12), dự phòng cả xử lý biến đổi trong phạm vi | 3.600.000 | 4.800.000 | 4.800.000 | 13.200.000 |
| Chủ sở hữu · công ban đầu | Khoản bổ sung theo Phụ lục E | 6.000.000 | 0 | 0 | 6.000.000 |
| Chủ sở hữu · bảo trì tri thức | 6 giờ × 150.000 × số tháng có sử dụng (9/12/12) | 8.100.000 | 10.800.000 | 10.800.000 | 29.700.000 |
| Exit | Phụ lục E chưa cấp ngân sách riêng; định giá export, đọc thử, bàn giao và xác nhận xóa | — | — | Chưa định giá | Chưa định giá |
| **TCO cơ sở trước VAT và Exit** | **Kịch bản chuẩn của Phụ lục E** | **131.700.000** | **39.600.000** | **39.600.000** | **210.900.000** |
| Exit · kịch bản bổ sung | Dự phòng minh họa 40 giờ × 150.000, cần báo giá riêng | 0 | 0 | 6.000.000 | 6.000.000 |
| **TCO kế hoạch có dự phòng Exit** | **Cơ sở + dự phòng, trước VAT** | **131.700.000** | **39.600.000** | **45.600.000** | **216.900.000** |

Thay đổi yêu cầu, thêm tích hợp CRM/mail/Zalo, OCR hoặc trích bảng/sơ đồ, tuyển chọn vượt phạm vi, thêm ngôn ngữ, mở ca trực 24/7 và diễn tập chuyển nền tảng mở rộng cần báo giá riêng. Những khoản này chưa được tính vào hai tổng. Trần Discovery là giả định lập kế hoạch. Chi phí 90 triệu chia cho 900 giờ nhà cung cấp tham chiếu của RFP chỉ bằng 100.000 VND/giờ trước phí nền tảng, chi phí chung và biên lợi nhuận. Cần xác nhận kế hoạch nhân sự theo vai trò và số giờ, cùng phần việc bên mua đảm nhiệm, trước khi chốt giá.

## Độ nhạy sản lượng và tỷ lệ đạt mức tiết kiệm

Gọi **N** là số ca riêng biệt/tháng, với một gói khởi tạo mỗi ca, và **u** là tỷ lệ ca tiết kiệm đủ 3 phút. Các ca còn lại giả định tiết kiệm 0 phút. Từ tháng 4, giá trị gộp/tháng = `7.500 × N × u`, chi phí biến đổi/tháng = `500 × N`; chi phí cố định và công owner là 2.900.000 VND/tháng. Giá trị ròng/tháng là hiệu của các khoản này. Hoàn vốn đơn giản từ tháng 0 = `3 + 102.000.000 / giá trị ròng tháng` khi ròng dương, với 102 triệu gồm 90 triệu khởi tạo, 6 triệu công ban đầu và 6 triệu cố định ba tháng đầu.

| Ca/tháng | Biến đổi/tháng (VND) | Ròng/tháng, u = 100% (VND) | Ròng/tháng, u = 75% (VND) | TCO cơ sở 36 tháng (VND) | Gộp 36 tháng, u = 100% (VND) | Hoàn vốn cơ sở, u = 100% (tháng) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 415 | 207.500 | 5.000 | −773.125 | 204.547.500 | 102.712.500 | 20.403 |
| 500 | 250.000 | 600.000 | −337.500 | 205.950.000 | 123.750.000 | 173 |
| 600 | 300.000 | 1.300.000 | 175.000 | 207.600.000 | 148.500.000 | 81,5 |
| 700 | 350.000 | 2.000.000 | 687.500 | 209.250.000 | 173.250.000 | 54 |
| 800 | 400.000 | 2.700.000 | 1.200.000 | 210.900.000 | 198.000.000 | 40,8 |

- **415 ca/tháng** là hòa vốn vận hành ở mức sử dụng đầy đủ sau khi làm tròn lên. Mốc này chưa thu hồi chi phí ban đầu.
- **800 ca/tháng** tạo 40 giờ/tháng, tương đương 6 triệu VND giá trị gộp. Trước công owner, hoàn vốn khoảng 29,7 tháng. Sau công owner, thiếu 12,9 triệu VND để hoàn vốn trong 36 tháng, hoặc thiếu 18,9 triệu nếu cộng dự phòng Exit. Với u = 75%, giá trị gộp là 4,5 triệu/tháng, ròng 1,2 triệu và hoàn vốn 88 tháng. Thời gian lãng phí do gói lỗi có thể làm số liệu kém hơn.
- **Ngưỡng hoàn vốn 24 tháng** của Phụ lục E đòi hỏi tối thiểu 1.109 ca/tháng, vượt trần core, hoặc khoảng **4,08 phút/ca** ở 800 ca, đã tính duyệt và fallback. Với các giả định cơ sở, ngưỡng chi ban đầu cho nhà cung cấp là **44,7 triệu VND**, bằng `21 × 2,7 − 6 − 6` triệu. Đây là ngưỡng quyết định, chưa bao gồm dự phòng Exit.
- Discovery cần xác định sản lượng trung bình thực tế và theo mùa. Ở pilot, đo toàn bộ thời gian chuẩn bị, tra cứu, duyệt, sửa, thất bại, làm lại và fallback trên mỗi ca riêng biệt. Đối soát số gói, số lượt gọi, token và hóa đơn theo tháng, giữ công bảo trì riêng. G3 cần 20 ngày làm việc quan sát và cập nhật mô hình bằng số đo thực.

## So sánh ba phương án

| Phương án | Phạm vi so sánh | Các khoản phải định giá | Bằng chứng cần trước khi chọn |
| --- | --- | --- | --- |
| Search + Template | Tìm tài liệu hiện hành, metadata revision, biểu mẫu chuyển cấp và mẫu phản hồi duyệt sẵn. Dùng làm baseline sau khi dọn tri thức. | Công dọn nguồn, quản trị quyền/revision, công tìm kiếm và duyệt, lưu trữ, đào tạo và exit. Phần sinh văn bản bằng model có thể để bằng 0 nếu không dùng. | Đo thời gian và lỗi theo cùng ca, bao gồm ca không có nguồn và chuyển cấp. Nếu đáp ứng kiểm soát và mục tiêu giá trị, có thể dừng ở phạm vi này. |
| Configured | Cấu hình sản phẩm hỗ trợ sẵn, dùng quyền, tìm nguồn, duyệt và xuất có sẵn nếu chứng minh được. | Gói license và số ghế tối thiểu, cấu hình/connector, kiểm soát bổ sung, model, hosting, hỗ trợ, gia hạn, xuất/thoát. | Trình diễn tiếng Việt, quyền theo ca/người nhận, revision, bảng/sơ đồ, applicability, duyệt kỹ thuật và xuất khi nguồn đổi. Ghi rõ khoảng trống. |
| Custom | Workspace giới hạn, tái sử dụng danh tính, tìm kiếm và review khi phù hợp; chỉ xây các kiểm soát thiếu đã được xác nhận. | Dự toán trên, cộng báo giá thực cho tích hợp, validation, bằng chứng, bảo trì nguồn và exit. | Dùng cùng tập ca và cổng chất lượng để chứng minh phần lợi ích tăng thêm sau dọn tri thức đủ bù chi phí và rủi ro. |

Chưa có báo giá hoặc số đo chung cho Search + Template và Configured. Dùng cùng biểu mẫu TCO VND 36 tháng và cùng mẫu số ca, điều kiện nguồn, kiểm soát bắt buộc và cách tính VAT để so sánh cả ba. G0 chốt tiếp tục, thu hẹp hoặc dừng sau Discovery có trần. Phương án Custom hiện chưa đạt ngưỡng 24 tháng trong kịch bản cơ sở.

## Điều khoản vận hành đề xuất

| Điều khoản | Mục tiêu / cam kết đề xuất | Cách đo, trách nhiệm hoặc điều kiện ký |
| --- | --- | --- |
| Giờ hỗ trợ | 08:00–17:00 giờ Việt Nam, ngày làm việc đã thống nhất | Chốt lịch nghỉ, kênh nhận sự cố, đầu mối hai bên và người thay thế. Báo giá riêng cho trực ngoài giờ. |
| Sẵn sàng | 99,5% theo tháng cho core trong giờ hỗ trợ | Tính phút dịch vụ khả dụng trên phút dịch vụ thuộc phạm vi sau khi loại bảo trì được duyệt. Ghi ảnh hưởng do provider trong báo cáo end-to-end và chốt trách nhiệm từng bên. |
| Lỗi production nghiêm trọng | Xác nhận trong 2 giờ hỗ trợ, mục tiêu cô lập trong 4 giờ hỗ trợ | Tắt tính năng ảnh hưởng, giữ bằng chứng hạn chế, chuyển thao tác tay. Ngày sửa và kiểm tra lại theo mức ảnh hưởng. |
| Thông báo sự cố | Trong 4 giờ trôi qua từ khi biết sự cố dữ liệu/an toàn production bị nghi ngờ | Mục tiêu hợp đồng SEC 07, đồng hồ riêng với giờ hỗ trợ. Chốt kênh thông báo ngoài giờ và người chịu trách nhiệm pháp lý xác nhận nghĩa vụ áp dụng. |
| Khôi phục | RTO 4 giờ hỗ trợ, RPO 24 giờ cho dữ liệu workspace local | Diễn tập từ backup thật và đo mốc có thể truy cập lại; phát lại quyền, tombstone và hủy duyệt trước khi mở. Xem [runbook khôi phục](../ops/disaster-recovery-drill.md). |
| Phụ thuộc nhà cung cấp | PostgreSQL và hạ tầng triển khai, dịch vụ workflow, danh tính và provider LLM nếu bật | Repo có bộ kết nối Gemini tùy cấu hình. Chốt nhà cung cấp, giới hạn, tuyến xử lý và cơ chế tra cứu/mẫu thủ công khi phụ thuộc lỗi. |
| Vị trí và subprocessor | Chốt vùng xử lý, lưu trữ và truy cập đối với payload, prompt, log, backup; đăng ký và duyệt từng subprocessor | Bên mua và nhà cung cấp xác nhận bằng văn bản trước dữ liệu thật. Chốt retention, giới hạn xóa, không huấn luyện/tái sử dụng trái phép và quy trình duyệt khi đổi tuyến. |
| Bảo hành phần đặt làm | Đề xuất 90 ngày kể từ nghiệm thu bàn giao G4. Sửa lỗi tái hiện được so với phạm vi nghiệm thu, không tính thêm phí sửa lỗi | Nhà cung cấp xác nhận lịch xử lý, sửa và kiểm tra lại. Thay đổi phạm vi và hạng mục bên thứ ba được định giá riêng. Kỳ 90 ngày là giả định đề xuất. |
| Kỳ hỗ trợ và gia hạn | Dự toán 36 tháng vận hành, từ tháng 1. Mức tham chiếu gia hạn hỗ trợ 800.000 VND/tháng trước VAT | Hosting 1.200.000 VND/tháng và biến đổi theo khối lượng là giả định riêng. Xác nhận kỳ hợp đồng, đơn giá gia hạn, chỉ số tăng và thời hạn báo trước khi ký. |
| Thay đổi và thoát | Duyệt trước tăng trần, đổi provider/model và thay đổi dữ liệu; bàn giao mã đặt làm, cấu hình và dữ liệu mở trong phạm vi quyền | Lưu phiên bản, test lại, có rollback/disable. Khi thoát, đối chiếu ID và quan hệ nguồn bằng trình đọc độc lập, xác nhận chuyển giao và xử lý bản sao theo lịch được duyệt. |

Mục 13 yêu cầu chứng minh cả trả lời hữu ích và từ chối/chuyển cấp đúng. Khi đánh giá các phương án, dùng ca có nguồn tốt cùng các ca sai model, tài liệu bị thay thế, thiếu sơ đồ, yêu cầu nguy hiểm và quyền bị thu hồi. Kết quả đo và hồ sơ giá/điều khoản đã duyệt là đầu vào cho quyết định mua và nghiệm thu.
