# Playbook ứng phó sự cố SongNhat Copilot

**Build chốt** [`256932e982932eebb5688999cf13d9786d5fa0d9`](https://github.com/thanhhai375/support-resolution-ai/commit/256932e982932eebb5688999cf13d9786d5fa0d9) · `develop-from-main`

**Phụ trách tài liệu** Từ Minh Von (Governance / Docs)

**Phạm vi** SEC 07, SEC 08 và Mục 9 của SongNhat Vietnam Support Resolution Copilot RFP. Liên quan đến bảo mật dữ liệu và kiểm soát an toàn, phê duyệt, xuất bản nháp và bằng chứng hành động.

**Trạng thái** Dự thảo vận hành. SongNhat và nhà cung cấp điền đầu mối, kênh trực, thẩm quyền chặn dịch vụ và lịch ngày làm việc trước G2.

## 1. Khi nào kích hoạt

| Mức | Dấu hiệu | Xử lý |
| --- | --- | --- |
| Nghiêm trọng | Dữ liệu khách/nhân viên bị lộ hoặc có khả năng bị lộ qua ca khác, link, cache, log, bản xuất hoặc tuyến LLM ngoài phạm vi. | Cô lập đường truy cập/xuất hoặc egress liên quan và chuyển pháp lý/bảo mật ngay. |
| Nghiêm trọng | Sinh hay phát hành hướng dẫn nguy hiểm có thể thực hiện, hoặc bỏ qua chuyển cấp an toàn. | Tắt luồng sinh/xuất bị ảnh hưởng. Chuyển ca cho người kỹ thuật có thẩm quyền theo quy trình thủ công. |
| Nghiêm trọng | Vượt cơ chế phê duyệt hoặc xuất sai người nhận, sai nội dung, nguồn bị thu hồi, hoặc báo cáo sai rằng hành động đã được thực hiện. | Chặn duyệt/xuất liên quan và vô hiệu hóa gói/duyệt phụ thuộc. Kiểm tra việc sử dụng đầu ra trong hệ thống nguồn. |
| Cần điều tra | Chất lượng giảm, timeout, sai định dạng hoặc sự cố vận hành chưa có dấu hiệu vi phạm các kiểm soát trên. | Theo dõi và điều tra. Nâng mức ngay khi xuất hiện dấu hiệu nghiêm trọng hoặc không thể khoanh phạm vi an toàn. |

Kích hoạt quy trình nghiêm trọng cả khi mới có nghi vấn hợp lý. Nhân viên hỗ trợ không tự diễn giải nháp thành hướng dẫn kỹ thuật và lập tức chuyển ca qua quy trình chuyên môn hiện có.

## 2. Đồng hồ thông báo, xác nhận và cô lập

| Mốc RFP | Bắt đầu và cách tính | Người chịu trách nhiệm |
| --- | --- | --- |
| **Xác nhận trong 2 giờ hỗ trợ** | Từ lúc tiếp nhận sự cố production nghiêm trọng. Chỉ tính trong khung 08:00–17:00 giờ Việt Nam vào ngày làm việc đã thống nhất. | Đầu mối vận hành nhà cung cấp xác nhận đã nhận, cấp mã và chỉ định người chỉ huy. |
| **Mục tiêu cô lập trong 4 giờ hỗ trợ** | Cùng mốc tiếp nhận và cùng khung giờ hỗ trợ. Bắt đầu cô lập ngay khi có thể và ghi rõ phạm vi còn hở nếu chưa đạt. | Vận hành nhà cung cấp phối hợp với người được SongNhat ủy quyền và đầu mối kỹ thuật. |
| **Thông báo SongNhat trong 4 giờ trôi qua** | Từ khi nhà cung cấp biết nghi vấn sự cố dữ liệu hoặc kiểm soát an toàn production theo SEC 07, kể cả ngoài giờ. Gửi thông báo sơ bộ khi chưa đủ dữ kiện. | Nhà cung cấp thông báo bên mua qua kênh trực bảo mật. Lưu giờ gửi, người nhận và xác nhận đã nhận. |
| **Thông báo theo luật khi áp dụng** | Pháp lý xác định điều kiện kích hoạt, thời điểm, cơ quan/chủ thể nhận và thời hạn. Với vi phạm thuộc Điều 23 Luật 91/2025/QH15, các bên có nghĩa vụ áp dụng mốc pháp định tối đa 72 giờ kể từ phát hiện. Rà thêm nghĩa vụ về AI và an ninh mạng theo sự cố. | Pháp lý SongNhat điều phối theo vai trò. Mỗi bên thực hiện nghĩa vụ pháp định riêng của mình và lưu bằng chứng. [Điều 23 Luật 91](https://datafiles.chinhphu.vn/cpp/files/vbpq/2025/7/91qh.signed.pdf#page=13), [Nghị định 356](https://vanban.chinhphu.vn/?docid=216387&orggroupid=2&pageid=27160), [Nghị định 142](https://vanban.chinhphu.vn/?docid=218029&orggroupid=2&pageid=27160) |

Ví dụ nhà cung cấp tiếp nhận và biết nghi vấn lúc **16:30 ngày làm việc**. Hạn báo SongNhat là **20:30 cùng ngày**. Nếu ngày kế tiếp là ngày làm việc, mốc xác nhận là **09:30** và mục tiêu cô lập là **11:30** ngày đó. Ghi riêng giờ phát hiện ban đầu, lúc nhà cung cấp biết nghi vấn và giờ tiếp nhận.

Đầu mối cần điền trong danh bạ hạn chế gồm người chỉ huy và người thay thế của nhà cung cấp, trực an ninh và người quyết định mở lại phía SongNhat, pháp lý/quyền riêng tư, kỹ thuật an toàn, quản trị hạ tầng và kênh khẩn cấp của provider. Kiểm thử chuyển tuyến đến người thay thế nếu không có xác nhận ngoài giờ.

## 3. Quy trình từng bước

1. **Tiếp nhận và phân loại.** Mở incident ID ở hệ thống hạn chế. Ghi giờ ICT, môi trường, phiên bản, nguồn tín hiệu, loại sự cố, dấu hiệu, mức đã xác minh và phạm vi ban đầu. Ghi các hạn và chỉ định người chỉ huy. Gửi xác nhận theo mốc 2 giờ hỗ trợ.
2. **Khống chế và chuyển thủ công.** Người được ủy quyền chặn tại máy chủ/gateway các chức năng bị ảnh hưởng, như tạo gói, tìm nguồn, tải xuống hoặc xuất. Dừng hoặc giữ job đang chạy và khóa đầu ra có khả năng bị ảnh hưởng. Với rò rỉ, thu hồi quyền/link/token và cô lập cache, log hoặc tuyến provider liên quan. Với nguồn lỗi hoặc bypass duyệt, khóa nguồn hoặc đường duyệt/xuất, vô hiệu phê duyệt phụ thuộc. Kiểm tra bằng tài khoản thử và API trực tiếp rằng cả truy cập cũ lẫn job đang chạy đều bị chặn. Nếu chưa giới hạn được ảnh hưởng, cô lập workspace và giữ lối làm việc thủ công.
3. **Tiếp tục hỗ trợ có kiểm soát.** Nhân viên dùng hệ thống ca hiện hành, tra tài liệu đã duyệt bằng tay, dùng mẫu được phép và chuyển ca rủi ro cho đầu mối kỹ thuật. Kiểm tra quyền, người nhận và thông tin mới nhất tại hệ thống nguồn trước khi dùng kênh có thẩm quyền. Ghi bằng chứng công việc thực tế ở hệ thống nguồn.
4. **Bảo toàn chứng cứ và xác định phạm vi.** Cùng lúc cô lập, giữ log quyền và export, ID ca/attempt, mốc giờ và phiên bản model/prompt/nguồn/cấu hình, đầu ra tối thiểu, dấu vết provider hoặc ACK nếu hợp lệ. Hạn chế quyền đọc, mã hóa và ghi người thu, nguồn, thời điểm, dấu kiểm toàn vẹn và các lần bàn giao. Dùng ID rút gọn trong báo cáo. Không đưa payload, định danh, bí mật hay nội dung hướng dẫn nguy hiểm vào kênh thông báo thông thường. Pháp lý xác định legal hold. Không trì hoãn cô lập để chờ đủ chứng cứ.
5. **Báo SongNhat và đánh giá nghĩa vụ.** Gửi bản sơ bộ theo mẫu dưới đây trong 4 giờ trôi qua từ lúc biết nghi vấn và lưu bằng chứng gửi. Nếu chưa cô lập xong, ghi phần còn hở, chủ xử lý và giờ cập nhật. SongNhat cùng nhà cung cấp xác định việc thông báo cơ quan/chủ thể, phạm vi phát tán, hồ sơ phải lưu và kênh được phép. Phối hợp provider yêu cầu khóa truy cập, khoanh vùng và xác nhận xử lý dữ liệu nếu có liên quan.
6. **Khắc phục và kiểm chứng.** Ghi nguyên nhân gốc, thời gian/phạm vi và bản sửa hoặc rollback được duyệt. Tái kiểm bằng dữ liệu được phép gồm phân quyền theo ca và người nhận, nguồn/revision, thu hồi in-flight, link/cache cũ, chặn bypass, kiểm tra nội dung xuất và luồng chuyển cấp an toàn theo loại sự cố. Kiểm thử kịch bản hợp lệ bên cạnh kịch bản chặn.
7. **Khôi phục và mở lại.** Nếu cần phục hồi dữ liệu, xác minh nguồn và tính toàn vẹn backup, restore trong môi trường cách ly, áp lại quyền, phát lại deletion ledger và hủy mọi phê duyệt bị ảnh hưởng trước khi mở. Kiểm tra tombstone, phiên/quyền cũ, nguồn đã rút và gói đã duyệt. Đo RTO 4 giờ hỗ trợ và RPO 24 giờ nếu áp dụng khôi phục local. Chỉ người được SongNhat ủy quyền ký mở lại sau khi bảo mật, kỹ thuật và QA xác nhận theo phạm vi. Mở hạn chế, theo dõi tái phát và giữ phương án tắt. [Runbook khôi phục](../ops/disaster-recovery-drill.md), [test backup/restore](../../backend/tests/test_crm80_backup_restore_replay.py).
8. **Đóng và theo dõi.** Chốt timeline thực tế, phạm vi và đối tượng ảnh hưởng, kết quả cô lập, thông báo, nguyên nhân, bằng chứng kiểm thử và hành động phòng ngừa có chủ/ngày đến hạn. Đối soát sự kiện xảy ra khi dùng thủ công, cập nhật [sổ xử lý và kiểm soát thay đổi](./ai-compliance-and-processing-register.md), rà điều kiện phân loại lại AI và lưu hồ sơ theo lịch được duyệt.

<a id="kill-switch"></a>
### 3.1. Ngắt sinh AI và kiểm chứng SEC 08

Dùng phiên đã xác thực qua HTTPS của môi trường xảy ra sự cố. Ghi mã sự cố thay cho dữ liệu khách trong lý do. Người chỉ huy tiếp tục theo dõi hạn thông báo **4 giờ trôi qua** theo SEC 07 trong suốt quá trình cô lập.

| Bước | Người thực hiện và thao tác | Dấu hiệu cần ghi lại |
| --- | --- | --- |
| Xác định trạng thái | MANAGER hoặc ADMIN gọi `GET /api/v1/admin/ai-kill-switch`. Trên giao diện mở **Cấu hình AI → Cài đặt AI → Kiểm soát khẩn cấp AI**. | `control_key=ai_generation_enabled`, `enabled`, `reason`, `updated_by` và `updated_at`. Khi thiếu hàng điều khiển, API báo tắt để chặn an toàn. |
| Tắt sinh | ADMIN gọi `PATCH /api/v1/admin/ai-kill-switch` với JSON `{"enabled":false,"reason":"INC-123 – tạm dừng sinh để kiểm tra"}`. | Đọc lại bằng GET, phải có `enabled=false`. Thiếu lý do khi tắt trả 422. Thiếu quyền trả 403. Nếu không xác nhận được trạng thái, khóa tuyến ở gateway và báo người chỉ huy. |
| Kiểm chứng | Dùng dữ liệu thử được phép với `POST /api/copilot/analyze` và `POST /api/tickets/{ticket_id}/copilot/generate` trên ca đủ điều kiện. | Kiểm tra HTTP 503 và mã `AI_EMERGENCY_DISABLED`. Luồng analyze trả `detail.status=HOLD`. Kiểm tra riêng tác vụ đã chạy, tải PDF và liên kết cũ. Khoanh vùng tiếp nếu có đầu ra chưa chặn. |
| Mở lại có kiểm soát | Sau bước 7, ADMIN gọi PATCH cùng đường dẫn với `{"enabled":true,"reason":"INC-123 – đã duyệt mở lại"}`, đọc lại GET và thử một ca hợp lệ. | Lưu `AI_KILL_SWITCH_TOGGLE` cho từng lần đổi, người thao tác, mốc giờ, lý do, kết quả, người phê duyệt và thời điểm kiểm tra lại. Nếu tái phát, tắt ngay và giữ quy trình thủ công. |

[API quản trị](../../backend/app/api/v1/admin.py) · [Phép thử analyze](../../backend/tests/test_crm119_ai_kill_switch.py) · [Phép thử generate](../../backend/tests/test_crm136_draft_approval_metadata.py) · [Lệnh vận hành](../ops/deployment-and-operations-runbook.md#sec08).

## 4. Mẫu thông báo sơ bộ trong 4 giờ cho SongNhat

> **Tiêu đề** [SongNhat Copilot] Thông báo sơ bộ [mã sự cố] — [loại sự cố]
>
> **Người nhận / kênh đã duyệt** [đầu mối an ninh/pháp lý SongNhat, kênh trực bảo mật]
>
> **Mốc ICT** [giờ phát hiện, giờ biết nghi vấn, giờ gửi, hạn báo]
>
> **Tóm tắt** [môi trường/phiên bản, chức năng, sự việc đã xác nhận, phần đang xác minh]
>
> **Phạm vi hiện biết** [loại dữ liệu hoặc kiểm soát an toàn, thời gian, số chủ thể/ca ước tính nếu có, hệ thống/bên thứ ba, khả năng đầu ra đã được dùng bên ngoài]
>
> **Biện pháp đã làm** [thời điểm và phạm vi đã chặn, việc đang làm, dịch vụ thủ công đang dùng, phạm vi chưa cô lập]
>
> **Hành động cần SongNhat** [xác nhận đã nhận, phối hợp khoanh phạm vi, cử đầu mối hoặc quyết định thông báo theo luật]
>
> **Liên hệ và cập nhật** [người chỉ huy, người thay thế, kênh bảo mật, thời điểm cập nhật tiếp theo, ID chứng cứ hạn chế]

Thông báo trên gửi bên mua theo SEC 07. Pháp lý chuẩn bị báo cáo cơ quan và thông báo chủ thể theo biểu mẫu, kênh và thời hạn áp dụng. Trong diễn tập trước G2, ghi bằng chứng đồng hồ 2 giờ/4 giờ, chặn cả API và job đang chạy, chuyển thủ công, thử restore khi liên quan và ký kiểm tra trước khi mở lại.
