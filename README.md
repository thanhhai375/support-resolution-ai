# SongNhat Support Resolution Copilot

**Build chốt** [`256932e982932eebb5688999cf13d9786d5fa0d9`](https://github.com/thanhhai375/support-resolution-ai/commit/256932e982932eebb5688999cf13d9786d5fa0d9) · `develop-from-main`

Trợ lý nội bộ cho nhân viên hỗ trợ động cơ và biến tần tại Song Nhật. Từ một ticket, nhân viên có thể tìm tài liệu đúng phiên bản, kiểm tra dữ kiện còn thiếu, soạn nháp tiếng Việt và chuyển người có thẩm quyền duyệt trước khi xuất PDF. Nhân viên giữ quyền quyết định và thực hiện các thao tác bên ngoài hệ thống. Copilot không tự gửi phản hồi, điều khiển thiết bị hay đóng ticket.

[Chạy thử](#chay-thu) · [Tài khoản demo](#tai-khoan) · [Kiến trúc](#kien-truc) · [Hồ sơ DEL 01–06](#ho-so) · [QA và demo](#qa-demo)

<a id="chay-thu"></a>
## Chạy thử bằng Docker

Dùng Docker Desktop ở chế độ Linux containers hoặc Docker Engine với Compose v2 hỗ trợ `--wait`. Từ thư mục chứa [docker-compose.yml](docker-compose.yml), trên **máy thử cô lập** có các cổng 80, 8000, 8088 còn trống, chạy một lệnh sau.

```sh
docker compose -p songnhat-demo up -d --build --wait
```

Mở **[trang đăng nhập](http://localhost/login)**. Có thể xem [Swagger API](http://localhost:8000/docs) và [trạng thái Operaton](http://localhost:8088/engine-rest/engine). Lần đầu Docker cần tải image và các gói phụ thuộc. Compose tạo schema PostgreSQL 17. Khi không cấu hình `GEMINI_API_KEY`, hệ thống dùng chế độ dự phòng cục bộ cho luồng sinh nháp. Không cần cài Python hoặc Node.js trên máy chủ để chạy bản Docker.

- Dùng `-p songnhat-demo` trong mọi lệnh demo để tách volume khỏi dự án mặc định. Chỉ dùng dữ liệu mẫu. Compose cơ sở công bố cổng ra host và có thông tin đăng nhập thử. Không mở ra Internet hoặc dùng cấu hình này cho dữ liệu thật.
- Nếu có stack khác đang chạy hoặc cần giới hạn truy cập vào localhost, dùng lệnh PowerShell bên dưới thay cho lệnh mặc định.
- Với volume PostgreSQL 16 có sẵn, giữ đúng major của volume hoặc [di chuyển sang volume 17 mới](docs/ops/deployment-and-operations-runbook.md#pg-migration). Không gắn trực tiếp volume 16 vào PostgreSQL 17.
- Kiểm tra bằng `docker compose -p songnhat-demo ps -a`. Bốn dịch vụ `db`, `camunda`, `backend`, `frontend` phải `healthy`. Job `db-init` chạy một lần và kết thúc `Exited (0)`. Khi lỗi, xem `docker compose -p songnhat-demo logs --tail=100 db-init backend camunda`. Dừng và giữ dữ liệu bằng `docker compose -p songnhat-demo down`.

### Chạy song song trên Windows

Lệnh này giữ nguyên stack hiện có và phục vụ bản demo tại [localhost:18146](http://localhost:18146/login). Dùng một phiên PowerShell riêng cho demo để các biến cổng không ảnh hưởng đến lần triển khai khác.

```powershell
$env:FRONTEND_PORT='127.0.0.1:18146'; $env:BACKEND_PORT='127.0.0.1:18147'; $env:CAMUNDA_PORT='127.0.0.1:18148'; docker compose -p songnhat-demo up -d --build --wait
```

### Nạp dữ liệu minh họa tùy chọn

Trên **DB demo mới** dùng thông số mặc định, nạp [bộ mẫu CRM-124/137](docs/database/seed_songnhat_demo.sql) để tập tra cứu và diễn tập. Lệnh `cp` giữ nguyên byte UTF-8 trên PowerShell.

```sh
docker compose -p songnhat-demo cp docs/database/seed_songnhat_demo.sql db:/tmp/seed.sql
docker compose -p songnhat-demo exec -T db psql -U songnhat -d songnhat_copilot -v ON_ERROR_STOP=1 -f /tmp/seed.sql
```

<a id="tai-khoan"></a>
## Tài khoản demo

Các [tài khoản mặc định của backend](backend/app/repositories/user_repository.py) dùng được trên bản thử mới. Tài khoản ADMIN có thể thay đổi qua `SEED_ADMIN_EMAIL` và `SEED_ADMIN_PASSWORD`.

| Vai trò | Email | Mật khẩu thử | Thao tác chính |
| --- | --- | --- | --- |
| STAFF | `staff@example.com` | `Staff@123` | Tạo ticket, tra cứu, tạo nháp, chuyển cấp khẩn, xuất sau duyệt |
| ENGINEER | `engineer@example.com` | `Engineer@123` | Thẩm định kỹ thuật, duyệt hoặc từ chối, chuyển cấp, kiểm tra PDF |
| MANAGER | `manager@example.com` | `Manager@123` | Quản lý tri thức, nạp CSV, xem báo cáo và trạng thái Kill-Switch |
| ADMIN | `admin@example.com` | `Admin@123` | Quản lý tài khoản, nạp CSV, bật/tắt sinh AI và xuất gói bàn giao |

**Thử luồng đầu tiên.** Dùng STAFF mở một ticket, kiểm tra model, firmware và trích dẫn trong Kho tri thức. Dùng ENGINEER kiểm tra người nhận và nguồn trước khi duyệt. Nếu thiếu sơ đồ hoặc nguồn không còn hiệu lực, dừng xuất và làm theo [hướng dẫn HOLD và chuyển cấp](docs/handover/user-training-guide.md#hold). Khi xuất thành công, ghi riêng việc gửi thực tế và kết quả của khách hàng.

<a id="kien-truc"></a>
## Kiến trúc và mã nguồn

```mermaid
flowchart LR
  UI["React + TypeScript"] --> N["Nginx"]
  N -->|/api/| API["FastAPI"]
  CSV["Ba tệp CSV UTF-8"] --> API
  API --> DB[("PostgreSQL 17")]
  Init["db-init"] --> DB
  API --> WF["Operaton / BPMN"]
  API --> C["Truy xuất và lọc theo người nhận"]
  C --> M["Sinh nháp cục bộ hoặc Gemini theo cấu hình"]
  M --> R["Kiểm tra nguồn, an toàn và phê duyệt"]
  R --> PDF["Xuất PDF có kiểm tra lại quyền"]
```

| Thư mục | Nội dung |
| --- | --- |
| [frontend/src](frontend/src) | React, Vite, dashboard, ticket, xem nguồn, duyệt và quản trị |
| [backend/app](backend/app) · [migrations](backend/migrations) | FastAPI, phân quyền, nạp lô, truy xuất, kiểm soát sinh và audit |
| [camunda](camunda) · [database](docs/database) | [Quy trình phân loại](camunda/ticket-triage.bpmn), [schema](docs/database/schema.sql) và dữ liệu mẫu |
| [scripts](scripts) · [ops](docs/ops) | Sao lưu, phục hồi, phát lại sổ xóa và kiểm tra bản xuất |
| [governance](docs/governance) · [handover](docs/handover) | Ma trận, hồ sơ xử lý dữ liệu, đề xuất, hướng dẫn và kịch bản |
| [backend/tests](backend/tests) · [frontend/tests](frontend/tests) · [CI](.github/workflows/ci.yml) | Pytest, Playwright và quy trình kiểm tra pull request |

<a id="ho-so"></a>
## Hồ sơ bàn giao theo Mục 12 và 13

Mở [đề xuất điều hành](docs/handover/executive-proposal-and-handover-pack.md) để xem năm nhóm tiêu chí, nhân sự, lịch, chi phí và quyết định tại từng cổng. SHA đầu trang xác định **mã ứng dụng** dùng chung cho bộ hồ sơ. Các báo cáo gốc giữ ngày, môi trường và kết quả của từng lần chạy. Commit tài liệu và trạng thái CI của PR được theo dõi riêng.

| Mã | Hồ sơ và bằng chứng |
| --- | --- |
| DEL 01 · Thiết kế | [Ma trận tuân thủ](docs/governance/requirement-compliance-matrix.md) · [Đặc tả](docs/CRM-1-US-01-Functional-Specification.md) · [Phân loại và an toàn](docs/CRM-2-Auto_Categorization_Safety_Routing.md) · [Sổ xử lý AI](docs/governance/ai-compliance-and-processing-register.md) |
| DEL 02 · Hệ thống | [Compose](docker-compose.yml) · [Nạp dữ liệu](backend/app/ingestion) · [API](backend/app/api/v1) · [BPMN](camunda/ticket-triage.bpmn) · [Giao diện](frontend/src/pages) |
| DEL 03 · Kiểm chứng | [Đối soát OPS 01](docs/ops/ops01-ingestion-verification.md) · [Tải OPS 02](docs/handover/executive-proposal-and-handover-pack.md#ops02) · [Kết quả QA](docs/qa/Final_Acceptance_Test_Report.md) · [Chi phí](docs/governance/value-model-and-operating-terms.md) |
| DEL 04 · Chuyển giao | [Triển khai](docs/ops/deployment-and-operations-runbook.md) · [Đào tạo](docs/handover/user-training-guide.md) · [Khôi phục](docs/ops/disaster-recovery-drill.md) · [Thoát hệ thống](docs/ops/exit-playbook.md) · [Biên bản CRM-99](docs/ops/CRM-99-verification-report.md) · [Xác minh OPS 08](docs/ops/ops08-exit-export-verification.md) |
| DEL 05 · Thương mại | [Dự toán 36 tháng, VAT, độ nhạy và so sánh phương án](docs/governance/value-model-and-operating-terms.md#dự-toán-ba-năm-cho-phương-án-custom) |
| DEL 06 · Vận hành | [Điều khoản hỗ trợ](docs/governance/value-model-and-operating-terms.md#điều-khoản-vận-hành-đề-xuất) · [Xử lý sự cố và ngắt AI](docs/governance/incident-response-playbook.md) |

<a id="qa-demo"></a>
## QA và demo

- [Sáu tình huống Mục 13 và kết quả đối chiếu](docs/handover/executive-proposal-and-handover-pack.md#demo) · [Kịch bản và ảnh](docs/handover/demo-scenarios-script.md) · [Postman](docs/postman/SongNhat-Copilot-QA-Workspace.postman_collection.json).
- [80 fixture](CRM83_QA_BanGiao/fixtures_crm33_80.csv) · [Kiểm tra SEC riêng](CRM83_QA_BanGiao/SEC_20_Checklist.md) · [Kế hoạch tiếng Việt](docs/handover/executive-proposal-and-handover-pack.md#vietnam).
- [Biên bản G2/G4](docs/qa/CRM134_G2_G4_Handover_Status.md) · [Ma trận QA](docs/qa/release_gate_g3_g4_matrix.md) · [Điều kiện ký](docs/handover/executive-proposal-and-handover-pack.md#gates). Mỗi cổng cần bằng chứng độc lập theo RFP.
