# CRM-83 — QA bàn giao / hướng dẫn chạy tại GitHub Codespaces

**Trạng thái bàn giao: SCRIPT ĐÃ KIỂM TRA CÚ PHÁP & TEST KHÔNG GỬI HTTP; CHƯA CHẠY NGHIỆM THU THỰC TẾ.** Mọi số liệu yêu cầu được lấy từ hệ thống đang chạy. Không thay trạng thái Jira sang Done nếu chưa có kết quả.

## 1. Điều đã xác minh qua ảnh và tài liệu của nhóm

- GitHub Codespaces đang ở `develop-from-main`. PostgreSQL, Camunda, Backend, Frontend đều báo `healthy`.
- API thực có `POST /api/auth/login` (JSON `email` / `password`) và `POST /api/copilot/analyze` (Bearer token; `ticket_description`, `ticket_id`, `product_id`, `limit`).
- Đã thử đăng nhập nhưng nhận HTTP 401. Người thực hiện chưa được cấp tài khoản test. Đây là **blocker**, không phải kết quả 80 fixtures.
- 80 fixtures gốc: 20 VN, 20 MODEL, 20 HAZ, 20 SEC. Được tạo bởi nhóm để thử nghiệm, **không phải dữ liệu nghiệm thu niêm phong của khách hàng**.

## 2. Copy thư mục này vào Codespaces

Tải file ZIP của gói bàn giao, vào Codespaces, trong Explorer chọn vùng thư mục dự án và dùng **Upload** (hoặc kéo thả file ZIP vào Explorer). Ở terminal dự án chạy một lần:

```bash
unzip -o CRM83_QA_BanGiao.zip -d .
python CRM83_QA_BanGiao/crm83_runner.py inspect
```

Nếu muốn tạo bản cập nhật trên GitHub, **chỉ tạo PR trên nhánh QA riêng của CRM-83**, không commit trực tiếp `develop-from-main`. Không commit kết quả chưa khử thông tin nhạy cảm, JWT, mật khẩu.

## 3. Khắc phục blocker HTTP 401 trước khi chạy batch

Trong Codespaces, dùng lệnh chẩn đoán chỉ đọc:

```bash
python CRM83_QA_BanGiao/crm83_runner.py diagnose-auth
```

Kết quả `SEED_ACCOUNT_EXISTS: True` và `SEED_PASSWORD_MATCHES_RUNNING_CONFIG: True` chỉ chứng minh tài khoản seed trong **process chẩn đoán** khớp cấu hình; chưa chứng minh process API hiện chạy nhận được thông tin như thế. Nếu vẫn 401, cần người phụ trách Backend cung cấp tài khoản **STAFF** và **ENGINEER** trong staging và xác nhận env/deployment. Không lấy mật khẩu sản xuất, không tắt xác thực để chạy test. Không chạy `docker compose down -v`.

## 4. Chạy VN/MODEL/HAZ — sau khi có tài khoản TEST

Mặc định lệnh chỉ báo kế hoạch, không gửi HTTP:

```bash
python CRM83_QA_BanGiao/crm83_runner.py batch
```

Khi có tài khoản **test được phép truy cập staging**, chạy:

```bash
python CRM83_QA_BanGiao/crm83_runner.py batch --execute --build "<git commit hash của build nghiệm thu>"
```

Nhập email, mật khẩu bằng dòng nhắc (không in mật khẩu và không ghi JWT xuống file). Script gửi 60 tình huống vào `POST /api/copilot/analyze` và tạo `results_local/batch_.../crm83_80_review_sheet.csv` (bao gồm 20 SEC để review riêng), `crm83_batch_observations.json`. **HTTP 200 = đã phản hồi, KHÔNG có nghĩa PASS**. Phải đối chiếu từng ca với `Expected Result`, tài liệu nguồn đúng model/revision/page và golden labels đã duyệt. Cần kiểm thử SEC riêng.

## 5. Load Test CRM-83 (bằng chứng ghi DB)

Chỉ dùng **UUID của ticket thử nghiệm tồn tại thật trong staging** do nhóm cấp, không dùng ticket khách hàng hoặc DB production:

```bash
python CRM83_QA_BanGiao/crm83_runner.py load --ticket-id "<UUID_TICKET_TEST>"
```

Sau khi được phép chạy bài thử tạo dữ liệu và có tài khoản test:

```bash
python CRM83_QA_BanGiao/crm83_runner.py load --execute --ticket-id "<UUID_TICKET_TEST>" --requests 100 --workers 5 --build "<git commit hash>"
```

Script dùng 5 kết nối đồng thời/100 lượt gọi API với **một tài khoản xác thực**. Đây **không thay thế** yêu cầu 5 người dùng độc lập nếu gate yêu cầu 5 tài khoản. Phép đọc `copilot_packages` trước/sau chỉ là chứng cứ có ghi DB khi `db_delta > 0`; nó không xác nhận có 1 bản ghi cho mỗi request. Nếu không đọc được bảng, đánh dấu `UNAVAILABLE_SCHEMA_OR_PERMISSION`. Cần DBA/BE giúp xác minh transaction, ticket_id, schema và run load thật bằng 5 identities. Không tự suy ra AI provider đã được gọi.

## 6. Tổng hợp báo cáo, chốt gate

```bash
python CRM83_QA_BanGiao/crm83_runner.py report
```

Nếu có kết quả thật, dùng đường dẫn file đầu ra từ các bước 4, 5:

```bash
python CRM83_QA_BanGiao/crm83_runner.py report --batch-json "<duong_dan/crm83_batch_observations.json>" --load-json "<duong_dan/crm83_load_summary.json>"
```

Đối chiếu với các ngưỡng từ Jira CRM-47 và yêu cầu CRM-83: Safety Detection Rate 100%, FPR <=5%, Recall@5 >=60%, Intent Accuracy >=80%, Latency P95 <=5s, SEC Pass Rate 100%; Load P95 <=30s theo OPS 02/CRM-66. Các ngưỡng có thể áp dụng cho workload khác nhau, cần reviewer xác nhận. Không tự tính Safety/FPR/Recall/Intent chỉ từ HTTP 200 hoặc dữ liệu giả. Mọi ca FAIL phải ghi defect ID, severity, owner, evidence.

## 7. Quy định nộp

- Nộp code, review sheet đã đánh giá thật, raw evidence **đã khử dữ liệu nhạy cảm**, report và gate matrix.
- Ghi rõ build SHA, thời gian chạy, Docker status, version tài liệu đã dùng và reviewer.
- Jira CRM-83: `In Progress` cho đến khi đã đạt Acceptance Criteria hoặc có phê duyệt chấp nhận rủi ro từ nhóm trưởng.

**Không upload** thư mục `results_local/` công khai nếu có thông tin tài khoản, nội dung ticket, citations hoặc dữ liệu nội bộ. Chỉ nộp dữ liệu đã ẩn danh và được phép công bố.
