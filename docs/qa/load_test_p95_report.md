

<!-- CRM83_OPS02_START -->
### CRM-83 / CRM-103 — OPS-02 Docker QA

- Ket qua: **CHUA DU BANG CHUNG**
- Requests: 100; tai khoan rieng: 5
- HTTP 200: 98; loi: 2
- P95: 240.54 ms; nguong <= 30000 ms
- copilot_packages: 0 -> 3; delta: 3
- CSV 100 dong: True
- Bang chung: docs/qa/evidence/CRM83_OPS02/
- Retrieval/generation timing va AI provider: chua xac minh
- 20 SEC, KPI noi dung va G3/G4: danh gia rieng
<!-- CRM83_OPS02_END -->

<!-- CRM83_LOAD_FINAL_START -->
### CRM-83 - Docker QA Load Test (100 Analyze)

- Environment: isolated crm83qa Docker/PostgreSQL
- Executed UTC: 2026-12-06T17:13:55+00:00
- Analyze requests: 100/100
- Distinct authenticated accounts: 5
- HTTP 200: 100; HTTP errors: 0
- P95: 163.3 ms (threshold <= 30000 ms)
- copilot_packages before/after: 3 / 3
- DB delta: 0
- DB content checksum changed: True
- DB write/update evidence: True
- AI provider verified: False
- Retrieval/generation P95: NOT MEASURED
- Evidence: docs/qa/evidence/CRM83_OPS02_100_analyze/
- Earlier mixed load: 2 HTTP 500 search defects, retained separately
- 20 SEC and six RFP KPI groups: separately pending verification
- G3/G4: NOT VERIFIED; owner approval outstanding
<!-- CRM83_LOAD_FINAL_END -->
