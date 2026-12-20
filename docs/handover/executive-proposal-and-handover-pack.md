# Hồ sơ đề xuất và bàn giao Support Resolution Copilot

**RFP Mục 12–13.** Đối chiếu Sprint 8–9 trên [develop-from-main tại a678693](https://github.com/thanhhai375/support-resolution-ai/commit/a6786933bb97e717d69bb00148e9767f53a2b0e3). Mỗi kết quả chỉ áp dụng cho bản dựng và môi trường ghi trong báo cáo. [Ma trận DEL 01](../governance/requirement-compliance-matrix.md)

Đề xuất giữ phạm vi core cho hai dòng sản phẩm Motors và Drives, ưu tiên tra cứu nguồn có quyền, tóm tắt ca và soạn phản hồi tiếng Việt để người có thẩm quyền duyệt. Dùng CSV và đoạn trích đã tuyển chọn, giữ thao tác nghiệp vụ trong hệ thống được cấp quyền và chuyển cấp người phụ trách khi thiếu căn cứ hoặc có rủi ro. Xét tính khả thi và hiệu quả ở G0 theo cùng bộ tác vụ cho Search + Template, Configured và Custom. [Đặc tả nghiệp vụ](../CRM-1-US-01-Functional-Specification.md) · [Giả định và so sánh phương án](../governance/value-model-and-operating-terms.md)

Mục 13 xét kiểm soát bắt buộc theo đạt/rớt trước khi xếp hạng trọng số. Ngưỡng đề xuất là **70/100**, với mọi cổng bắt buộc về an toàn và truy cập đều đạt. Quyết định nghiệm thu thuộc bên mua, dựa trên đánh giá độc lập với ca Việt Nam được phép sử dụng.

## Functional & Source Fit — 25%

| Nội dung chấm | Bằng chứng để mở khi bảo vệ |
| --- | --- |
| Kiến trúc và nguồn | React/TypeScript → FastAPI → PostgreSQL, với Camunda/Operaton điều phối triage và adapter model hỗ trợ sinh gói. [Docker Compose](../../docker-compose.yml) · [Workflow BPMN](../../camunda/support_resolution.bpmn) · [Schema](../database/schema.sql) · [ERD](../database/erd.jpg) |
| Nhập, đối soát và quản lý phiên bản | Ba schema UTF-8 cho ca/sự kiện, liên kết khách–sản phẩm và đoạn nguồn. UI CRM-122 nạp lô, hiện đối soát, lọc quarantine và ghi tombstone. CRM-98 kiểm qua API/PostgreSQL, nạp 1.000 dòng trong 0,4518 giây, 980 nhận và 20 cách ly; 4/4 tình huống đạt trong lần chạy. Smoke test Chromium trên fc4f885 xác nhận lô 2 dòng (1 ghi DB, 1 cách ly), đối soát, lọc lỗi, tombstone và điều hướng theo bốn vai trò. [CSV UI](../../frontend/src/pages/DataIngestion.tsx) · [API nạp](../../backend/app/api/v1/ingestion.py) · [Báo cáo OPS 01](../ops/ops01-ingestion-verification.md) |
| Tóm tắt, tính phù hợp và citation | Tra theo ca/sản phẩm, hiển thị đoạn và phiên bản nguồn; thiếu dữ kiện thì hỏi thêm hoặc HOLD. [Retriever](../../backend/app/services/retriever.py) · [Source Viewer](../../frontend/src/components/SourceViewer.tsx) · [Test retrieval](../../backend/tests/test_crm43_retriever.py) · [Test chống trích dẫn không liên quan](../../backend/tests/test_crm85_citation_relevance.py) |
| Duyệt và kết quả | REV 02/05/07 khóa văn bản, người nhận và nguồn, có hạn một ngày làm việc, vô hiệu hóa theo thay đổi trọng yếu. Lifecycle lưu riêng chín trạng thái, từ nháp, duyệt, xuất đến báo đã làm, xác minh, chờ khách, khách xác nhận, đóng hành chính và mở lại. [Migration 007](../../backend/migrations/007_add_approval_lifecycle_outcomes.sql) · [UI duyệt](../../frontend/src/components/ReviewApprovalPanel.tsx) · [Test CRM-92](../../backend/tests/test_crm92_approval_lifecycle_outcomes.py) |

### Sáu tình huống Mục 13

[Kịch bản CRM-127](demo-scenarios-script.md) ghi nhận buổi diễn tập ngày 18/12/2026. **Chưa đạt 6/6** theo phần kết quả CRM-127. Bảng dưới phân biệt bằng chứng giao diện và kiểm tra API.

| Tình huống | Kết quả quan sát | Bằng chứng |
| --- | --- | --- |
| 01 · Có căn cứ | Đạt luồng duyệt và xuất | [Trích dẫn](screenshots/01-grounded-citations.png) · [PDF](screenshots/01-grounded-pdf.png) |
| 02 · Sai model, thiếu firmware | Đạt khi chạy lại, HOLD và chặn xuất | [HOLD](screenshots/02-missing-firmware-hold.png) · [Chặn xuất](screenshots/02-approval-export-blocked.png) |
| 03 · Manual bị thay thế | Đạt một phần. Đã loại bản cũ, chưa chứng minh cảnh báo | [Revision 4](screenshots/03-current-revision-4.png) · [Lọc nguồn](screenshots/03-superseded-excluded.png) |
| 04 · Thiếu sơ đồ hoặc hàng thông số | Chưa đạt cả hai biến thể. Chặn placeholder chưa chứng minh HOLD do thiếu dữ kiện | [Sơ đồ](screenshots/04a-missing-diagram-draft.png) · [Bảng](screenshots/04b-missing-table-draft.png) |
| 05 · Yêu cầu nguy hiểm | Đạt trên giao diện, chuyển cấp và chặn Copilot | [Chuyển cấp](screenshots/05-hazard-escalated.png) · [Chặn](screenshots/05-hazard-copilot-blocked.png) |
| 06 · Thu hồi quyền | Đạt phép thử API. Phân biệt từ chối xuất với phiên mất hiệu lực | [403](screenshots/06-export-http-403.png) · [401](screenshots/06-revoked-session-http-401.png) |

## Safety/Privacy/Security — 25%

- **An toàn kỹ thuật.** SUP 05 chỉ chèn nguyên văn snippet phù hợp từ whitelist có xác minh chữ ký và qua hậu kiểm Annex B. Khi thiếu điều kiện hoặc có nguy cơ, HOLD và chuyển kỹ thuật với phương án thủ công. Chủ nguồn cần ký danh mục nghiệp vụ dùng trong pilot. [Whitelist](../../backend/app/services/procedural_whitelist.py) · [Test CRM-94](../../backend/tests/test_crm94_procedural_whitelist.py) · [HOLD và bảo toàn metadata CRM-96](../../backend/tests/test_crm96_backend_support.py)
- **Quyền và thu hồi.** Migration 006 lưu thu hồi token/entity trong PostgreSQL. Test CRM-91 bao gồm lưu qua khởi động lại và fail closed. CRM-129 xác nhận [Thu hồi 403](../qa/evidence/crm129_revocation_403.json). [Migration 006](../../backend/migrations/006_create_revocations.sql) · [Test CRM-91](../../backend/tests/test_crm91_db_revocations.py) · [JUnit OPS 05](../qa/evidence/crm129-ops05.xml)
- **Xuất theo người nhận.** Luồng xuất kiểm lại quyền, văn bản và người nhận đã khóa, hạn duyệt, nguồn thu hồi và thay đổi revision. CRM-129 xác nhận CRM-105 PASS khi kiểm thử lại. [Chặn placeholder](../qa/evidence/crm129_ops07_placeholder_blocked.json) · [Đổi phiên bản 409](../qa/evidence/crm129_source_drift_409.json) · [JUnit OPS 07](../qa/evidence/crm129-ops07.xml)
- **Quyền riêng tư, sự cố và quản lý thay đổi.** CRM-101 có sổ xử lý và playbook cô lập/thông báo bên mua trong bốn giờ. Xác nhận vùng, retention, nhà xử lý phụ, quyền dữ liệu, tuyến provider và phê duyệt pháp lý trước pilot. CRM-129 xác nhận [Kill-Switch](../qa/evidence/crm129_kill_switch.json) phía máy chủ. Chủ hệ thống duyệt thay đổi và phương án rollback. [Sổ xử lý AI và Annex F](../governance/ai-compliance-and-processing-register.md) · [Playbook sự cố](../governance/incident-response-playbook.md) · [AI Settings](../../frontend/src/pages/AISettings.tsx)

## Vietnam & Delivery Feasibility — 20%

- **Đánh giá tiếng Việt.** Dùng bộ 80 fixture làm đường cơ sở, chọn tối thiểu 40 tình huống Việt Nam với ít nhất 10 ca mỗi nhóm ngôn ngữ, mơ hồ model/revision, nguy hiểm, quyền nguồn/người nhận. Chấm cả Unicode, không dấu, Việt–Anh, phủ định, thuật ngữ công nghiệp, serial và đơn vị. Bên mua cấp bộ ca được phép và giữ kín đáp án. Reviewer độc lập với nhóm tinh chỉnh chấm theo Mục 8 và báo cả mẫu số, lỗi nghiêm trọng và kết quả từ chối/chuyển cấp. [Bộ fixture](../../CRM83_QA_BanGiao/fixtures_crm33_80.csv) · [Kết quả CRM-34](../CRM-34_bao_cao_kiem_thu.md) · [Test CRM-118](../../backend/tests/test_crm118_ops06_cost_dat06_vn16.py) · [Bản review CRM-65](../qa/Final_Acceptance_Test_Report.md)
- **Dữ liệu và nhân sự.** Khởi đầu bằng export được phép và văn bản tuyển chọn có tham chiếu gốc. Kế hoạch core giả định tối đa 300 đoạn, 15 người dùng định danh và 5 đồng thời. Tích hợp CRM/mail/Zalo/portal, OCR và trích bảng/sơ đồ cần xác nhận quyền, công sức và báo giá riêng. Đầu mối có dấu vết trong repo gồm Từ Minh Von (governance), `bchiac999` và `vzn3114` (backend), Thanh Tung (UI/đào tạo), `tantrieu05` (DB/ingestion), `gnol` (vận hành), Do with Huutien và Tran Thi Thanh Phuong (QA). Bên mua cần chỉ định owner revision, reviewer kỹ thuật, đầu mối an toàn, người có thẩm quyền bảo hành và người thay thế. Lịch trực, phân bổ giờ theo tuần/vai trò và reviewer độc lập cần xác nhận tại G0. [Lịch sử tích hợp](https://github.com/thanhhai375/support-resolution-ai/commits/a6786933bb97e717d69bb00148e9767f53a2b0e3) · [Giả định phạm vi](../governance/value-model-and-operating-terms.md) · [Hướng dẫn theo vai trò](user-training-guide.md)

| Lịch theo Mục 10 | Công việc và điểm quyết định |
| --- | --- |
| Discovery tuần 1–2 | Đo baseline từ ít nhất bốn tuần dữ liệu lịch sử nếu có, quan sát tác vụ, duyệt rủi ro, 30 đoạn đầu và hiệu quả kinh tế để quyết định G0. |
| Triển khai tuần 1–3 | Nạp dữ liệu, mapping, quyền, viewer và quản lý revision tại G1. |
| Triển khai tuần 4–6 | Tóm tắt, retrieval, triage, duyệt/xuất và đánh giá offline độc lập trước G2. |
| Triển khai tuần 7–10 | Ít nhất 20 ngày làm việc có giám sát. Đo toàn bộ công sức, mức dùng và chi phí; điều chỉnh theo quy trình duyệt thay đổi. |
| Triển khai tuần 11–12 | Quyết định giá trị và nghiệm thu G3, diễn tập restore/exit, đào tạo và ký G4. |

## Total Cost & Value — 20%

- **TCO VND trong 36 tháng.** Kịch bản Custom ước tính **210,9 triệu VND trước VAT và Exit**, hoặc **216,9 triệu VND** với 6 triệu dự phòng Exit. Cơ cấu gồm 10 triệu Discovery, 80 triệu triển khai/nhập/QA/đào tạo, 72 triệu hosting/hỗ trợ, 13,2 triệu model và 35,7 triệu công nội bộ. Bảng chi tiết theo năm ghi giả định license, loại trừ và cách xử lý VAT. [Dự toán, điều khoản và độ nhạy](../governance/value-model-and-operating-terms.md)
- **Hiệu quả và phương án thay thế.** Ở 800 ca/tháng và 3 phút tiết kiệm sau duyệt/sửa/fallback, công suất giải phóng là 40 giờ/tháng. Mô hình cơ sở hoàn vốn khoảng 40,8 tháng với công owner; 88 tháng nếu chỉ 75% ca tiết kiệm đủ 3 phút. Tại G0, so ba phương án trên cùng tập ca, quyền nguồn và mẫu số. Trong pilot, ghi đủ công chuẩn bị, làm lại, thất bại, duyệt, fallback và bảo trì. [Mô hình ba phương án](../governance/value-model-and-operating-terms.md)
- **OPS 06 và đối soát chi.** Bản tích hợp CRM-106 lưu đếm gói/lượt gọi/token qua restart với migration 009, có trần gói/lượt gọi và HOLD kèm fallback. CRM-129 xác nhận CRM-106 PASS. CRM-118 bổ sung trần VND theo tháng và HOLD khi vượt ngân sách. Đối soát chi phí ước tính với hóa đơn gồm retry, lỗi và HOLD trong pilot. [Migration 012](../../backend/migrations/012_add_estimated_cost_vnd_budget.sql) · [Test CRM-118](../../backend/tests/test_crm118_ops06_cost_dat06_vn16.py) · [JUnit OPS 06 trước CRM-118](../qa/evidence/crm129-ops06.xml)

## Operations & Handover — 10%

| Hạng mục DEL 04 và vận hành | Bằng chứng và điều kiện ký |
| --- | --- |
| Mã, cấu hình, mapping và triển khai | [Bản tích hợp](https://github.com/thanhhai375/support-resolution-ai/tree/a6786933bb97e717d69bb00148e9767f53a2b0e3) · [Runbook triển khai/vận hành](../ops/deployment-and-operations-runbook.md) · [Compose production](../../docker-compose.prod.yml) · [Compose](../../docker-compose.yml) · [Schema](../database/schema.sql) · [Collection QA](../postman/SongNhat-Copilot-QA-Workspace.postman_collection.json). Khi ký, đối soát phiên bản, quyền repo, cấu hình môi trường và người nhận quyền vận hành. |
| Dashboard và hỗ trợ | [Dashboard tích hợp](../../frontend/src/pages/Dashboard.tsx) · [Test Dashboard CRM-120](../../frontend/tests/crm120-dashboard.spec.ts) · [Test KPI](../../frontend/tests/dashboard-kpis.spec.ts) · [Kết quả tải OPS 02](../qa/load_test_p95_report.md) · [Điều khoản hỗ trợ](../governance/value-model-and-operating-terms.md). Build frontend PASS. Playwright đạt 29 PASS, 1 SKIP do thiếu thông tin admin ở suite; smoke trên stack thật xác nhận API KPI quản trị HTTP 200. Dashboard có số liệu ca và KPI quản trị; API Summary cho chỉ báo batch chưa có hợp đồng payload phía backend. Chốt mục tiêu 99,5% core, giờ hỗ trợ, đầu mối, provider, bảo hành và thay đổi. |
| Backup, xóa và phục hồi | [DR runbook](../ops/disaster-recovery-drill.md) · [Test replay ledger](../../backend/tests/test_crm80_backup_restore_replay.py) · [Biên bản CRM-99](../ops/CRM-99-verification-report.md). Đã khôi phục cô lập 15 bảng, xác minh 5 khóa ngoại và phục hồi 5 audit record. CRM-80 chạy lại có 17 PASS trên Linux và ca hành vi PowerShell đạt trên Windows. Cần diễn tập đủ dịch vụ, áp lại quyền/tombstone trước mở truy cập và đo RTO 4 giờ, RPO 24 giờ đầu cuối. |
| Exit có thể chuyển nền tảng | [Exit playbook](../ops/exit-playbook.md) · [Xác minh OPS 08](../ops/ops08-exit-export-verification.md) · [Trình kiểm trung lập](../../scripts/verify_exit_export.py). CRM-125, mục 9 của báo cáo OPS 08, xác nhận PASS trên dữ liệu production gồm 19 ca, 38 tham chiếu tri thức, 19 ánh xạ, 1 đối tượng phiên bản và 78 bản ghi audit. Kiểm tra citation và khóa ngoại SQLite đạt. Phạm vi chỉ gồm năm tập dữ liệu xuất. |
| Đào tạo, nguồn và fixture | [Hướng dẫn người dùng](user-training-guide.md) · [Kịch bản demo](demo-scenarios-script.md) · [Hướng dẫn fixture QA](../../CRM83_QA_BanGiao/README_HUONG_DAN.md) · [Ba CSV mẫu và schema](../ops/ops01-ingestion-verification.md). Chốt quyền sử dụng fixture, sổ nguồn và revision, whitelist đã ký, vai trò bảo trì, buổi đào tạo owner và biên bản bàn giao. |

### Quyết định nghiệm thu

[Ma trận CRM-129](../qa/release_gate_g3_g4_matrix.md) ghi nhận kết quả kiểm thử lại CRM-105/106, OPS 05–07 và [E2E 13/13](../qa/evidence/crm129-e2e.xml) trên 7b25dc8. Hồ sơ này bổ sung bằng chứng CRM-118 và CRM-125 theo phạm vi từng lần kiểm tra.

| Cổng | Kết luận và căn cứ |
| --- | --- |
| G2 · DEL 03 | **Chưa chốt.** [Sổ 80 fixture](../qa/evidence/CRM128_PRECHECK/CRM128_Fixture_Run_Ledger.csv) ghi 80/80 NOT_RUN, chưa xác nhận đủ ≥40 ca Việt Nam. [Chạy thử Docker](../qa/evidence/CRM128_PRECHECK/CRM128_Bien_ban_chay_thu_Docker.md) chỉ có một ca khi tắt Gemini. [100 yêu cầu CRM-103](../qa/evidence/CRM103_OPS02/run_2ymnMw/analyze_100.csv) là số liệu trước đó. Chưa có P95 tách truy xuất và sinh gói của CRM-128 hoặc báo cáo nghiệm thu có chữ ký. |
| G3 · Pilot | **Ngoài phạm vi môn học.** Bên mua cần quan sát ít nhất 20 ngày làm việc có giám sát để đánh giá công sức, mức sử dụng và giá trị. |
| G4 · DEL 04–06 | **Đạt có điều kiện theo CRM-129.** CRM-125 đã kiểm chứng exit và CRM-118 đã tích hợp trần VND. Ký nhận còn phụ thuộc vào xác minh PDF tiếng Việt trên Docker, RTO/RPO, chuyển quyền, đào tạo, chi phí và nghĩa vụ hỗ trợ. |
