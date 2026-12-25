# CRM-134 — Biên bản rà soát Quality Gate G2/G4
**QA:** Trần Thị Thanh Phương  
**Ngày:** 25/12/2026 (ICT), hạn cập nhật 18:00  
**Jira:** [CRM-134](https://support-copilot-team.atlassian.net/browse/CRM-134)  
**Build ứng viên:** `develop-from-main@a9436e4f4b138ec791bb55b577fc0d5dd065a236`  
**Trạng thái nghiệm thu:** CHƯA ĐỦ BẰNG CHỨNG. Đây là báo cáo bàn giao trạng thái QA, không phải chữ ký nghiệm thu PASS.

| Tiêu chí | Tình trạng mới / đối chiếu | Kết luận |
|---|---|---|
| CRM-141: 80 challenge fixtures và ≥40 VN-02/VN-16 | 80 mã khớp manifest; ledger 80 NOT_RUN, không ticket/evidence | BLOCKED |
| 6 KPI Mục 8 / critical controls = 0 | Chưa chấm trên build chốt; không thể xác nhận 0 lỗi | NOT VERIFIED |
| OPS 02: 5 users / 100 requests | Lần cũ CRM-103 build 9fb75e5 100/100 HTTP 200, P95 807,68 ms; thiếu split. Không có Docker mới | BLOCKED |
| CRM-118: trần chi phí VND, manual fallback | 4/4 test CRM-118 PASS cục bộ (trần VND, DAT06, VN16, migration); không sử dụng provider thật | CANDIDATE ONLY; chưa nghiệm thu |
| PDF font tiếng Việt trong Docker | Dockerfile hiện cài fonts-dejavu-core; hai test PDF đã SKIP vì Docker không truy cập; cần container thật và PDF thật | NOT VERIFIED |
| DEMO-04 thiếu sơ đồ/bảng thông số phải HOLD | PR #110 CRM-130 còn mở, không coi nhánh ứng viên là đã sửa xong | BLOCKED |
| OPS 04: RTO ≤4h, RPO ≤24h | Tài liệu CRM-124 + CRM-99 có diễn tập backup/restore; chưa có QA rerun độc lập hoặc RTO/RPO đầu-cuối ứng viên | NOT VERIFIED |
| OPS 08: exit export | CRM-129 có verifier PASS trên dữ liệu thử; chưa có export mới trên build chốt và dữ liệu nghiệp vụ | REFERENCE ONLY |
| CRM-139: 6 kịch bản demo RFP | PR #116 mở, phía tác giả còn PENDING HTTP 409/503 Docker và CI | BLOCKED |
| Ma trận/sign-off G2/G4 | Ma trận hiện có tại repo; các khoảng trống trên chưa được đóng; không ký PASS khi chưa đủ evidence | NOT ACCEPTED |

## Bằng chứng đính kèm
- [CRM-141 báo cáo QA](Final_Acceptance_Test_Report.md)
- [OPS 02](load_test_p95_report.md)
- [80-fixture ledger](evidence/CRM141_CANDIDATE_20261225/CRM141_Fixture_Run_Ledger.csv)
- [Precheck JSON](evidence/CRM141_CANDIDATE_20261225/candidate_precheck.json)
- [Commit](evidence/CRM141_CANDIDATE_20261225/build_commit.txt), [remote refs](evidence/CRM141_CANDIDATE_20261225/remote_refs.txt)
- Repo gốc: [Ma trận release gate](https://github.com/thanhhai375/support-resolution-ai/blob/a9436e4/docs/qa/release_gate_g3_g4_matrix.md), [PR #110](https://github.com/thanhhai375/support-resolution-ai/pull/110), [PR #116](https://github.com/thanhhai375/support-resolution-ai/pull/116).
- Bằng chứng tham khảo cũ: `docs/qa/evidence/CRM129/ops08.json`; `docs/ops/disaster-recovery-drill.md`; `docs/qa/evidence/CRM103_OPS02/run_2ymnMw/`.

- Regression độc lập ứng viên: 22 PASS, 2 SKIP / 24 test. [Log](evidence/CRM141_CANDIDATE_20261225/candidate_regression.log), [JUnit](evidence/CRM141_CANDIDATE_20261225/candidate_regression.xml), [CSV](evidence/CRM141_CANDIDATE_20261225/candidate_regression_cases.csv). Không suy diễn kết quả Docker hoặc 80 fixture.

## Quyết định bàn giao
Gate G2: chưa đạt điều kiện ký (80 fixture chưa thực thi). Gate G4: chưa đủ xác minh độc lập OPS 04/08, tài liệu bàn giao và quyền sở hữu; không kết luận PASS. Không sửa đè ma trận G3/G4 đang có, để lead rà từng bằng chứng trên bản chốt. Trạng thái workflow Jira không thay thế xác nhận QA.

**Việc tiếp theo:** lead xác nhận SHA/image chốt và môi trường QA cô lập; chạy lại 80 fixture + load test; retest CRM-118/PDF/DEMO-04/OPS04/08; cập nhật evidence/CI và ký chốt có căn cứ. 
