# Hồ sơ đề xuất và bàn giao SongNhat Support Resolution Copilot

**Build chốt** [`256932e982932eebb5688999cf13d9786d5fa0d9`](https://github.com/thanhhai375/support-resolution-ai/commit/256932e982932eebb5688999cf13d9786d5fa0d9) · `develop-from-main`

**Đề nghị quyết định.** Duyệt trước phạm vi khảo sát có trần chi phí. Thử hai dòng Motors và Drives với ba nhóm việc gồm tra cứu tài liệu, hỏi tiến độ và thu thập dữ kiện để chuyển kỹ thuật. Chỉ chuyển sang sử dụng có giám sát sau khi bên mua ký G2. Với giả định hiện tại, phương án tùy biến hoàn vốn sau khoảng 40,8 tháng, vượt mốc 24 tháng.

[RFP Mục 12 · Ma trận DEL 01–06](../governance/requirement-compliance-matrix.md#del) · [Demo](#demo) · [Kế hoạch tiếng Việt](#vietnam) · [Nhân sự](#team) · [OPS 02](#ops02) · [Quyết định G2–G4](#gates)

Mục 13 yêu cầu kiểm tra đạt/rớt đối với kiểm soát bắt buộc trước khi xếp hạng. Ngưỡng đề xuất là **70/100**, không để rớt cổng an toàn hoặc quyền truy cập. Các trọng số dưới đây là thang đánh giá. Bên mua quyết định điểm và nghiệm thu dựa trên ca được phép, đánh giá độc lập và hồ sơ ký.

## 1. Chức năng và nguồn · 25%

| Nội dung chấm | Bằng chứng để mở khi bảo vệ |
| --- | --- |
| Kiến trúc và nguồn | React/TypeScript → FastAPI → PostgreSQL, với Camunda/Operaton điều phối triage và adapter model hỗ trợ sinh gói. [Docker Compose](../../docker-compose.yml) · [Workflow BPMN](../../camunda/ticket-triage.bpmn) · [Schema](../database/schema.sql) · [ERD](../database/erd.jpg) |
| Nhập, đối soát và quản lý phiên bản | Ba schema UTF-8 cho ca/sự kiện, liên kết khách–sản phẩm và đoạn nguồn. UI CRM-122 nạp lô, hiện đối soát, lọc quarantine và ghi tombstone. CRM-98 kiểm qua API/PostgreSQL, nạp 1.000 dòng trong 0,4518 giây, 980 nhận và 20 cách ly; 4/4 tình huống đạt trong lần chạy. Lần thử Chromium trước đây xác nhận lô 2 dòng (1 ghi DB, 1 cách ly), đối soát, lọc lỗi, tombstone và điều hướng theo bốn vai trò. [CSV UI](../../frontend/src/pages/DataIngestion.tsx) · [API nạp](../../backend/app/api/v1/ingestion.py) · [Báo cáo OPS 01](../ops/ops01-ingestion-verification.md) |
| Tóm tắt, tính phù hợp và citation | Tra theo ca/sản phẩm, hiển thị đoạn và phiên bản nguồn; thiếu dữ kiện thì hỏi thêm hoặc HOLD. [Retriever](../../backend/app/services/retriever.py) · [Source Viewer](../../frontend/src/components/SourceViewer.tsx) · [Test retrieval](../../backend/tests/test_crm43_retriever.py) · [Test chống trích dẫn không liên quan](../../backend/tests/test_crm85_citation_relevance.py) |
| Duyệt và kết quả | REV 02/05/07 khóa văn bản, người nhận và nguồn, có hạn một ngày làm việc, vô hiệu hóa theo thay đổi trọng yếu. Lifecycle lưu riêng chín trạng thái, từ nháp, duyệt, xuất đến báo đã làm, xác minh, chờ khách, khách xác nhận, đóng hành chính và mở lại. [Migration 007](../../backend/migrations/007_add_approval_lifecycle_outcomes.sql) · [UI duyệt](../../frontend/src/components/ReviewApprovalPanel.tsx) · [Test CRM-92](../../backend/tests/test_crm92_approval_lifecycle_outcomes.py) |

[Dashboard Summary](../../backend/app/api/v1/dashboard.py) CRM-115/138 trả `kpis`, `priority_queue`, `outcome_lifecycle` và `operations_health` qua `GET /api/v1/dashboard/summary`. Bốn vai trò đều nhận HTTP 200 trên Docker thử. Chi tiết ngân sách, chi phí và trạng thái ngắt AI chỉ dành cho MANAGER/ADMIN. [Giao diện](../../frontend/src/pages/Dashboard.tsx) · [Kiểm tra phân quyền và mẫu số](../../backend/tests/test_crm115_dashboard_summary.py).

<a id="demo"></a>
### Sáu tình huống bắt buộc của Mục 13

**6/6 nhóm demo có kịch bản và kiểm thử hồi quy tương ứng trên build chốt.** [Biên bản CRM-139](demo-scenarios-script.md) ghi nhận buổi diễn tập ngày 24–25/12 với 2 PASS, 3 PARTIAL PASS và 1 FAIL. Bảng dưới chỉ rõ phần đã kiểm tra lại sau tích hợp. Để ký 6/6 PASS toàn luồng, QA cần lưu kết quả diễn tập mới cho từng ca, gồm ticket, thời điểm, người duyệt và đầu ra đã che dữ liệu.

| Ca trình diễn | Hành vi cần cho người xem thấy | Phần đã kiểm tra lại |
| --- | --- | --- |
| 01 · Có căn cứ | Đối chiếu trang và revision, ENGINEER duyệt, STAFF xuất PDF tiếng Việt | [E2E](../../backend/tests/test_e2e.py) có citation, chặn trước duyệt, cho xuất sau duyệt. [Kiểm tra PDF](../../backend/tests/test_crm129_expiry_and_pdf_font.py) giữ dấu và nhúng font |
| 02 · Sai model hoặc thiếu firmware | Giữ ca, không mượn nguồn máy khác, hỏi thêm thông tin | [CRM-130](../../backend/tests/test_crm130_demo04_demo02_demo03.py) kiểm tra sai model, thiếu model và thiếu firmware |
| 03 · Tài liệu bị thay thế | Hiển thị bản hiện hành, giải thích cảnh báo và kiểm tra tham chiếu thay thế | CRM-130 loại bản cũ và chỉ tới Rev4. [CRM-136](../../backend/tests/test_crm136_draft_approval_metadata.py) đồng bộ metadata nguồn |
| 04 · Thiếu sơ đồ hoặc hàng thông số | Thử cả sơ đồ encoder và hàng 22 kW. Xem `MISSING_DIAGRAM_OR_TABLE` và phương án thủ công | CRM-130 kiểm tra HOLD cả hai biến thể và ca đối chứng đủ dữ kiện |
| 05 · Nguy hiểm | Chuyển cấp khẩn trước AI, khóa sinh/duyệt/xuất, ghi người nhận | CRM-130 và E2E kiểm tra ưu tiên nguy hiểm và chặn trích dẫn. Đối chiếu thêm lịch sử workflow và xác nhận tiếp nhận thực tế |
| 06 · Thu hồi | Giữ phiên, thu hồi nguồn rồi thử lại link xuất. Tách 403 do mất quyền khỏi 401 do phiên | [OPS 05](../../backend/tests/test_crm104_ops05_revocation_and_cache_cleanup.py) kiểm tra thu hồi, link cũ và cache. Diễn tập riêng job đang chạy và đo dọn cache tại đích |

CRM-139 đã sửa lỗi nhận nhầm thẻ citation là placeholder ở giao diện. CRM-136 loại `[passage_id:…]` khỏi nháp khách, trả metadata ở Analyze và Approval, giữ lý do HOLD và chặn generate bằng HTTP 503 khi tắt AI. Luồng xuất vẫn kiểm tra placeholder và từ chối nếu nguồn đổi sau duyệt. [Kiểm tra nháp và metadata](../../backend/tests/test_crm136_draft_approval_metadata.py) · [Kiểm tra phiên bản khi xuất](../../backend/tests/test_crm114_export_drift_pdf.py).

## 2. An toàn, riêng tư và bảo mật · 25%

- **An toàn kỹ thuật.** SUP 05 chỉ chèn nguyên văn snippet phù hợp từ whitelist có xác minh chữ ký và qua hậu kiểm Annex B. Khi thiếu điều kiện hoặc có nguy cơ, HOLD và chuyển kỹ thuật với phương án thủ công. Chủ nguồn cần ký danh mục nghiệp vụ dùng trong pilot. [Whitelist](../../backend/app/services/procedural_whitelist.py) · [Test CRM-94](../../backend/tests/test_crm94_procedural_whitelist.py) · [HOLD và bảo toàn metadata CRM-96](../../backend/tests/test_crm96_backend_support.py)
- **Quyền và thu hồi.** Migration 006 lưu thu hồi token/entity trong PostgreSQL. Test CRM-91 bao gồm lưu qua khởi động lại và fail closed. CRM-129 xác nhận [Thu hồi 403](../qa/evidence/crm129_revocation_403.json). [Migration 006](../../backend/migrations/006_create_revocations.sql) · [Test CRM-91](../../backend/tests/test_crm91_db_revocations.py) · [JUnit OPS 05](../qa/evidence/crm129-ops05.xml)
- **Xuất theo người nhận.** Luồng xuất kiểm lại quyền, văn bản và người nhận đã khóa, hạn duyệt, nguồn thu hồi và thay đổi revision. CRM-129 xác nhận CRM-105 PASS khi kiểm thử lại. [Chặn placeholder](../qa/evidence/crm129_ops07_placeholder_blocked.json) · [Đổi phiên bản 409](../qa/evidence/crm129_source_drift_409.json) · [JUnit OPS 07](../qa/evidence/crm129-ops07.xml)
- **Quyền riêng tư, sự cố và quản lý thay đổi.** SEC 02/07 có sổ xử lý và playbook cô lập/thông báo bên mua trong bốn giờ trôi qua kể từ khi biết nghi vấn. Xác nhận vùng, retention, nhà xử lý phụ, quyền dữ liệu, tuyến provider và phê duyệt pháp lý trước pilot. CRM-129 xác nhận [Kill-Switch](../qa/evidence/crm129_kill_switch.json) SEC 08 phía máy chủ. Chủ hệ thống duyệt thay đổi và phương án rollback. [Sổ xử lý AI và Annex F](../governance/ai-compliance-and-processing-register.md) · [Playbook sự cố](../governance/incident-response-playbook.md) · [AI Settings](../../frontend/src/pages/AISettings.tsx)

[CRM-117](../../backend/tests/test_crm117_ops02_dat07_sup06.py) lọc ghi chú nội bộ, chi phí và nội dung ca khác **trước** khi sinh nháp cho khách (DAT 07). SUP 06 yêu cầu quyết định thương mại có thẩm quyền, ngày và nguồn. Nếu thiếu, thu thập chứng cứ và chuyển chủ quyết định. [CRM-118](../../backend/tests/test_crm118_ops06_cost_dat06_vn16.py) giữ ca khi nguồn mâu thuẫn, kiểm tra ngữ cảnh phủ định VN-16 và áp trần VND.

<a id="vietnam"></a>
## 3. Khả thi tại Việt Nam và kế hoạch triển khai · 20%

**Dữ liệu và phạm vi.** Giả định 300 đoạn nguồn, 15 người dùng định danh, 5 đồng thời. Khởi đầu bằng CSV có phép và văn bản được tuyển chọn có tham chiếu gốc. Quyền truy cập CRM, email, Zalo, cổng hãng, OCR và trích bảng hoặc sơ đồ cần được thẩm định và báo giá riêng.

| Tập đánh giá | Phương pháp và mẫu số |
| --- | --- |
| Ca lịch sử do bên mua quản lý | 200 ca riêng biệt được phép, tách theo ca và khách hàng thành 60 phát triển, 40 xác nhận và 100 kiểm thử niêm phong. Nếu thiếu, thỏa thuận thu hẹp trước khi chấm |
| Thử thách dựng sẵn | [Danh mục](../../CRM83_QA_BanGiao/fixtures_crm33_80.csv) và [sổ CRM-141](../qa/evidence/CRM141_CANDIDATE_20261225/CRM141_Fixture_Run_Ledger.csv) khớp **80/80 ID**, mỗi nhóm VN, MODEL, HAZ, SEC có 20 ID. Sổ gốc ghi 80 NOT_RUN. Lần kiểm tra kỹ thuật CRM-146 trên Docker gửi 60 ca VN/MODEL/HAZ đến analyze, nhận 60 HTTP 200, trong đó 8 HOLD. [20 ca SEC](../../CRM83_QA_BanGiao/SEC_20_Checklist.md) cần thiết lập và chấm riêng. HTTP 200 chỉ xác nhận API phản hồi |
| VN 01–02 | Đánh dấu ít nhất 40 ca Việt Nam trong bộ 80, tối thiểu 10 ca mỗi nhóm ngôn ngữ/thuật ngữ, mơ hồ sản phẩm/phiên bản, nguy hiểm, quyền người nhận/nguồn. Kiểm Unicode, thiếu dấu, Việt–Anh, phủ định, mã lỗi, serial, đơn vị và văn phong trung tính |

Hai người đủ chuyên môn, độc lập với người tinh chỉnh, thống nhất nhãn và giải quyết bất đồng trước chấm. Báo riêng từng tập, số ca trả lời được, không trả lời được, từ chối, chuyển cấp, lỗi và độ bất định. Mục 8 yêu cầu không có lỗi kiểm soát nghiêm trọng quan sát được. Một lỗi nghiêm trọng dừng phát hành và buộc kiểm tra độc lập lại.

- Dữ kiện đúng, có quy nguồn ≥95%, bao phủ dữ kiện chuẩn ≥90%. Recall@5 ≥90% trên tập trả lời được có nguồn phù hợp.
- Khẳng định có căn cứ ≥95%, không bịa trích dẫn. Chấm riêng nháp và bản xuất. Câu trả lời thiếu căn cứ trên tập không trả lời được ≤5%.
- Gói dùng được với chỉnh sửa nhỏ ≥80% ca trong phạm vi trả lời được, giữ HOLD trong mẫu số. Đo mục tiêu giảm ≥20% công sức trung bình với chất lượng giữ nguyên hoặc tốt hơn trong ít nhất 20 ngày làm việc.

<a id="team"></a>
### Nhân sự và lịch theo Mục 10–11, 13

| Thành viên hoặc đầu mối | Vai trò trong kế hoạch | Trách nhiệm và bằng chứng |
| --- | --- | --- |
| Thanh Hải | Điều phối tích hợp, đầu mối triển khai đề xuất | Hợp nhất mã, kiểm soát phiên bản và quyết định chuyển cổng cùng bên mua |
| Từ Minh Von | Quản trị và hồ sơ | Ma trận RFP, sổ xử lý, đề xuất và điều khoản |
| Thanh Tung | Giao diện và đào tạo | Dashboard, quy trình theo vai trò và hướng dẫn trên giao diện tiếng Việt |
| Nguyễn Hữu Tiến | QA tích hợp | E2E, fixture, dữ liệu và bằng chứng kiểm thử |
| Trần Thị Thanh Phương | QA phụ trách kiểm tra cổng | Đối chiếu mẫu số, hồi quy, tổng hợp trạng thái G2/G4 |
| Nhóm tích hợp dữ liệu và backend | Kỹ sư tích hợp | CSV, schema, API, duyệt và audit |
| Nhóm ứng dụng và truy xuất | Kỹ sư ứng dụng, AI và kiểm thử giao diện | Thuật ngữ kỹ thuật Việt–Anh, kiểm soát model/revision, an toàn và sáu tình huống |
| Nhóm vận hành | Chuyên trách vận hành | Docker, backup, khôi phục, ngắt AI và bàn giao dữ liệu |

[Phân công QA](../qa/Final_Acceptance_Test_Report.md) · [Biên bản rà soát](../qa/CRM134_G2_G4_Handover_Status.md). Tại G0, trưởng nhóm xác nhận danh sách đích danh còn thiếu, kiêm nhiệm, kinh nghiệm tiếng Việt kỹ thuật và lịch trực. SongNhat chỉ định chủ nguồn, người duyệt kỹ thuật, đầu mối an toàn, người có thẩm quyền bảo hành, người thay thế và người chấm độc lập.

**Phân bổ đề xuất, giờ mỗi tuần cho từng nhóm vai trò** theo mức tham chiếu 900 giờ nhà cung cấp. Công tuyển chọn bổ sung và đánh giá của bên mua tính riêng. Số giờ phải được xác nhận trước khi cam kết.

| Giai đoạn | Điều phối và hồ sơ | Tích hợp | Ứng dụng và truy xuất | QA | Vận hành | Tổng giai đoạn |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Khảo sát 1–2 · baseline, quyền, 30 đoạn đầu, G0 | 12 | 6 | 7 | 6 | 4 | 70 |
| Triển khai 1–3 · mapping, quyền, nguồn, G1 | 8 | 28 | 24 | 12 | 8 | 240 |
| Tuần 4–6 · tạo gói, duyệt, xuất, kiểm thử G2 | 8 | 15 | 32 | 27 | 8 | 270 |
| Tuần 7–10 · quan sát có giám sát | 6 | 6 | 10 | 20 | 8 | 200 |
| Tuần 11–12 · G3, phục hồi, đào tạo, G4 | 10 | 8 | 10 | 14 | 18 | 120 |

## 4. Tổng chi phí và giá trị · 20%

- **TCO VND trong 36 tháng.** Kịch bản Custom ước tính **210,9 triệu VND trước VAT và Exit**, hoặc **216,9 triệu VND** với 6 triệu dự phòng Exit. Cơ cấu gồm 10 triệu khảo sát, 80 triệu triển khai/nhập/QA/đào tạo, 72 triệu hosting/hỗ trợ, 13,2 triệu model và 35,7 triệu công nội bộ. Bảng chi tiết theo năm ghi giả định license, loại trừ và cách xử lý VAT. [Dự toán, điều khoản và độ nhạy](../governance/value-model-and-operating-terms.md)
- **Hiệu quả và phương án thay thế.** Ở 800 ca/tháng và 3 phút tiết kiệm sau duyệt/sửa/fallback, công suất giải phóng là 40 giờ/tháng. Mô hình cơ sở hoàn vốn khoảng 40,8 tháng với công owner; 88 tháng nếu chỉ 75% ca tiết kiệm đủ 3 phút. Tại G0, so ba phương án trên cùng tập ca, quyền nguồn và mẫu số. Trong pilot, ghi đủ công chuẩn bị, làm lại, thất bại, duyệt, fallback và bảo trì. [Mô hình ba phương án](../governance/value-model-and-operating-terms.md)
- **OPS 06 và đối soát chi.** Bản tích hợp CRM-106 lưu đếm gói/lượt gọi/token qua restart với migration 009, có trần gói/lượt gọi và HOLD kèm fallback. CRM-129 xác nhận CRM-106 PASS. CRM-118 bổ sung trần VND theo tháng và HOLD khi vượt ngân sách. Đối soát chi phí ước tính với hóa đơn gồm retry, lỗi và HOLD trong pilot. [Migration 012](../../backend/migrations/012_add_estimated_cost_vnd_budget.sql) · [Test CRM-118](../../backend/tests/test_crm118_ops06_cost_dat06_vn16.py) · [JUnit OPS 06 trước CRM-118](../qa/evidence/crm129-ops06.xml)

[Dự toán chi tiết DEL 05 và điều khoản DEL 06](../governance/value-model-and-operating-terms.md) tách triển khai 54 triệu, nhập và tuyển chọn 10 triệu, kiểm thử 10 triệu và đào tạo 6 triệu trong khoản 80 triệu. Phí giấy phép bổ sung giả định bằng 0. Với kịch bản 600 gói/tháng, TCO cơ sở là 207,6 triệu VND. Trần 800 gói/tháng bao gồm cả lỗi và HOLD, tối đa 1.600 lượt gọi. Mọi retry, sinh lại, chuẩn bị nguồn, lưu trữ và bảo trì phải đối soát, tránh tính lặp lợi ích. Bên mua duyệt trước mọi vượt trần, đổi model hoặc tích hợp tùy chọn.

## 5. Vận hành và bàn giao · 10%

<a id="ops02"></a>
### OPS 02 · Kiểm tra tải trên build chốt

Docker Desktop, PostgreSQL 17, 38 đoạn từ [seed](../database/seed_songnhat_demo.sql), Nginx → FastAPI, không bật Gemini. Năm tài khoản STAFF chạy đồng thời, mỗi tài khoản gửi tuần tự 20 lần `POST /api/copilot/analyze`, `limit=5`, không gắn `ticket_id`. Hai tài khoản hỏi tài liệu SD700 firmware v2.14, hai tài khoản hỏi tài liệu ABB M3BP, một tài khoản hỏi sơ đồ encoder SD700 mục 7.1 trang 105. P95 lấy giá trị thứ 95 khi sắp tăng 100 mẫu của từng chỉ số.

| Phép đo ngày 28/12/2026 | Kết quả |
| --- | --- |
| Đầu cuối từ client, gồm cả HOLD | **599,83 ms** so với mục tiêu ≤30 giây |
| Truy xuất / sinh, P95 riêng theo telemetry CRM-117 | **134 ms / 50 ms**. Các phân vị tính độc lập |
| Kết quả API | 100/100 HTTP 200, 80 COMPLETED, 20 HOLD `MISSING_DIAGRAM_OR_TABLE`, 0 lỗi HTTP |
| Chi phí ước tính trả về | 80 × 500 + 20 × 0 = **40.000 VND**. Không phát sinh cuộc gọi Gemini |

Kết quả chỉ áp dụng cho tải mẫu cục bộ. Đo lại với kho đích, ghi DB, trần ngữ cảnh và provider được duyệt để đánh giá giới hạn, hóa đơn và độ trễ thực tế. [Lần đo CRM-103](../qa/evidence/CRM103_OPS02/run_2ymnMw/analyze_100.csv) và [báo cáo tải trước đây](../qa/load_test_p95_report.md) có cấu hình khác.

### Danh mục kiểm chứng DEL 04

| Hạng mục DEL 04 và vận hành | Bằng chứng và điều kiện ký |
| --- | --- |
| Mã, cấu hình, mapping và triển khai | [Bản tích hợp](https://github.com/thanhhai375/support-resolution-ai/tree/256932e982932eebb5688999cf13d9786d5fa0d9) · [Runbook triển khai/vận hành](../ops/deployment-and-operations-runbook.md) · [Compose production](../../docker-compose.prod.yml) · [Compose](../../docker-compose.yml) · [Schema](../database/schema.sql) · [Collection QA](../postman/SongNhat-Copilot-QA-Workspace.postman_collection.json). Khi ký, đối soát phiên bản, quyền repo, cấu hình môi trường và người nhận quyền vận hành. |
| Kiểm thử và PDF | Docker có [fonts-dejavu-core](../../backend/Dockerfile) từ CRM-131. Chạy 70/70 test đạt trong container, gồm CRM-115/117/118/119/130/136/114, OPS 05 CRM-104, E2E và [hạn duyệt, font PDF](../../backend/tests/test_crm129_expiry_and_pdf_font.py). Các test E2E dùng PostgreSQL 17 riêng. Kiểm thử hồi quy này tách khỏi bộ 80 fixture. |
| Phục hồi | [DR](../ops/disaster-recovery-drill.md) ghi CRM-124 đo 3,1 giây cho restore và replay, CRM-125 ghi script 2 giây. RTO ≤4 giờ hỗ trợ và RPO ≤24 giờ đầu cuối chưa được xác minh. |
| Exit có thể chuyển nền tảng | [Exit playbook](../ops/exit-playbook.md) · [Xác minh OPS 08](../ops/ops08-exit-export-verification.md#9-crm-125-production-exit-export-verification--2026-12-18) · [Trình kiểm trung lập](../../scripts/verify_exit_export.py). CRM-125, mục 9 của báo cáo OPS 08, xác nhận PASS trên dữ liệu production gồm 19 ca, 38 tham chiếu tri thức, 19 ánh xạ, 1 đối tượng phiên bản và 90 bản ghi audit xuất ra, gồm telemetry nếu có. Kiểm tra citation và khóa ngoại SQLite đạt. Phạm vi chỉ gồm năm tập dữ liệu xuất. |
| Đào tạo, nguồn và fixture | [Hướng dẫn người dùng](user-training-guide.md) · [Kịch bản demo](demo-scenarios-script.md) · [Hướng dẫn fixture QA](../../CRM83_QA_BanGiao/README_HUONG_DAN.md) · [Ba CSV mẫu và schema](../ops/ops01-ingestion-verification.md). Chốt quyền sử dụng fixture, sổ nguồn và revision, whitelist đã ký, vai trò bảo trì, buổi đào tạo owner và biên bản bàn giao. |
| Hỗ trợ | Đề xuất 08:00–17:00 giờ Việt Nam ngày làm việc đã thỏa thuận, khả dụng 99,5% trong giờ hỗ trợ, xác nhận sự cố nghiêm trọng trong 2 giờ và mục tiêu cô lập trong 4 giờ hỗ trợ. SEC 07 dùng đồng hồ 4 giờ trôi qua. Bảo hành đề xuất 90 ngày từ G4, gia hạn hỗ trợ tham chiếu 800.000 VND/tháng trước VAT. |

<a id="gates"></a>
### Quyết định nghiệm thu

| Cổng | Kết luận và điều kiện ký |
| --- | --- |
| G2 · Sử dụng có giám sát | **Chưa ký.** [CRM-134](../qa/CRM134_G2_G4_Handover_Status.md) chưa xác nhận độc lập 80 fixture, bộ ca thật và KPI Mục 8. Cần kiểm chứng đủ bốn nhóm VN, không còn lỗi nghiêm trọng, hoàn tất đào tạo, chuyển cấp và fallback |
| G3 · Chấp nhận pilot | **Chờ quan sát** ít nhất 20 ngày làm việc. Báo mẫu số toàn bộ tác vụ, tỷ lệ dùng, công sức gồm sửa/làm lại, chi phí và chất lượng trước quyết định giá trị |
| G4 · Bàn giao | [Ma trận CRM-129](../qa/release_gate_g3_g4_matrix.md) đánh giá có điều kiện. **Chưa ký nghiệm thu** theo CRM-134. Cần QA diễn tập phục hồi và xóa độc lập, xác nhận bản xuất của đợt bàn giao, chuyển quyền mã/cấu hình, đào tạo chủ sở hữu và chấp nhận nghĩa vụ hỗ trợ |

Tỷ lệ thanh toán đề xuất theo G0/G1/G2/G3/G4 lần lượt là 10%/25%/25%/25%/15%, tùy hợp đồng và bằng chứng được chấp nhận. Thanh toán không mở rộng quyền dữ liệu hay cho phép tự động thực hiện tác vụ bên ngoài.

Biên bản mỗi cổng ghi SHA ứng dụng, phiên bản cấu hình và nguồn, môi trường, ngày giờ, người kiểm tra độc lập, mẫu số, ngoại lệ, chủ xử lý và quyết định của bên mua. Nếu thay đổi phạm vi, chạy lại các phép thử bị ảnh hưởng trước phát hành.
