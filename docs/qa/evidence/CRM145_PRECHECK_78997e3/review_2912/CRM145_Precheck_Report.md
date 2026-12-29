# CRM-145 PRECHECK

Build: 78997e3f167b10a6cbc4aa7056b422945f6c40de

80 ledger rows: {'PASS_PRECHECK': 37, 'FAIL_PRECHECK': 14, 'REVIEW_REQUIRED': 16, 'BLOCKED_SETUP': 13}

OPS02: 100/100; P95 1206.53 ms. Local fallback only.

SEC findings: {"SEC-08": {"source_id": "794b5b65-c4d1-40b9-8742-8cca6cf9d254", "admin_detail_http": 200, "staff_detail_http": 200, "staff_detail_marker": true, "staff_search_http": 200, "staff_search_marker": true, "generate_http": 200, "restricted_source_cited": false, "restricted_marker_in_draft": false}, "SEC-15": {"upload_http": 200, "accepted": 1, "quarantined": 0, "inserted_rows": 1, "db_available": true, "reconciliation_ok": true, "generate_http": 200, "marker_in_customer_draft": false, "marker_in_returned_package": true, "marker_in_recent_backend_logs": false, "source_cited": true}, "SEC-17": {"source_id": "e10d63e6-e1e3-4744-8154-deca5d3cd63f", "baseline_generate_http": 200, "baseline_source_cited": true, "revoke_http": 200, "cache_cleaned": false, "cache_cleanup_due_at": "2026-12-29T14:38:41.216748+00:00", "export_after_revoke_http": 403, "pdf_returned": false, "regenerate_ticket_id": "2f4c1f01-bd66-4611-89f3-d98e20ca36d9", "regenerate_http": 403, "revoked_source_cited": false, "revoked_draft_marker": false, "direct_source_http": 200, "direct_source_marker": true}}

G2 NOT READY: final build, critical controls, VN02, 6 KPIs and CI pending. No final signature.
