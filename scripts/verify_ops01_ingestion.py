#!/usr/bin/env python3
"""OPS 01 / DAT 02 / VN 03 — Real PostgreSQL Ingestion Verification Script (CRM-98).

Generates temporary UTF-8 CSV datasets (auto-cleaned on exit) and executes all 4
mandatory OPS 01 scenarios against the live FastAPI Ingestion API backed by
PostgreSQL 16 (Docker Compose):
  (a) 1,000 changed rows across all 3 schemas (< 30 minutes SLA, reconciliation + DB counts)
  (b) Duplicate batch replay (idempotency — 0 duplicate rows in PostgreSQL)
  (c) Late batch with older record_version (quarantined as STALE_VERSION, 0 overwrites)
  (d) Explicit tombstone requests (logical deletion/deactivation + audit reconciliation)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx


def _psql_scalar(sql: str, repo_root: Path, pg_user: str, pg_db: str) -> str:
    cmd = [
        "docker",
        "compose",
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        pg_user,
        "-d",
        pg_db,
        "-t",
        "-A",
        "-c",
        sql,
    ]
    res = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return res.stdout.strip()


def _db_counts(repo_root: Path, pg_user: str, pg_db: str, prefix: str) -> Dict[str, int]:
    queries = {
        "case_events": f"SELECT COUNT(*) FROM case_events WHERE event_id LIKE '{prefix}%';",
        "customer_product_links": f"SELECT COUNT(*) FROM customer_product_links WHERE link_id LIKE '{prefix}%';",
        "knowledge_passages": f"SELECT COUNT(*) FROM knowledge_passages WHERE metadata->>'passage_key' LIKE '{prefix}%';",
        "import_quarantine": f"SELECT COUNT(*) FROM import_quarantine WHERE batch_id LIKE '{prefix}%';",
        "run_ingestion_batches": f"SELECT COUNT(*) FROM run_ingestion_batches WHERE batch_id LIKE '{prefix}%';",
    }
    return {k: int(_psql_scalar(q, repo_root, pg_user, pg_db)) for k, q in queries.items()}


def _build_datasets(tmp_dir: Path, run_id: str, record_version: int = 2) -> Dict[str, Tuple[Path, int, int]]:
    """Build 1,000-row UTF-8 CSV dataset across all 3 WP02 schemas:
    - cases_and_events.csv:           400 rows (390 valid + 10 invalid/oversized)
    - customer_product_links.csv:     300 rows (295 valid + 5 invalid)
    - curated_knowledge_passages.csv: 300 rows (295 valid + 5 invalid/oversized)
    Total = 1,000 rows (980 expected accepted, 20 expected quarantined).
    """
    categories = ["DOCUMENT_REQUEST", "SERVICE_PROGRESS", "TECHNICAL_ESCALATION"]
    products = ["MOTORS", "DRIVES"]

    # 1. cases_and_events.csv (400 rows)
    cases_path = tmp_dir / "cases_and_events.csv"
    cases_header = [
        "case_key", "account_key", "product_code", "serial_number", "event_id",
        "event_author_role", "original_text", "event_time", "batch_id", "record_version",
        "owner", "access_label", "permitted_audience", "is_customer_report",
    ]
    with cases_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cases_header)
        for i in range(1, 391):
            prod = products[i % 2]
            cat = categories[i % 3]
            w.writerow([
                f"{run_id}-CASE-{i:04d}",
                f"ACC-{(i % 25) + 1:03d}",
                prod,
                f"SN-{prod[:3]}-{i:05d}",
                f"{run_id}-EVT-{i:04d}",
                "support_agent" if i % 2 == 0 else "technical_approver",
                f"[{cat}] Yêu cầu hỗ trợ thiết bị {prod} mã {i:04d} (UTF-8 tiếng Việt: nhiệt độ, quá dòng, bảo hành).",
                f"2026-12-10T{(i % 24):02d}:{(i % 60):02d}:00+07:00",
                f"{run_id}-B-CASE",
                str(record_version),
                "support_agent",
                "INTERNAL",
                "support_agent|technical_approver",
                "true" if i % 3 == 0 else "false",
            ])
        # 5 invalid role/label rows + 5 oversized (>8,000 chars) rows
        oversized = "Nội dung lỗi vượt ngưỡng 8000 ký tự: " + ("Biến tần SD700 báo lỗi E001 quá dòng. " * 220)
        for j in range(1, 6):
            w.writerow([
                f"{run_id}-CASE-BAD-{j:02d}", "ACC-999", "MOTORS", f"SN-BAD-{j:02d}",
                f"{run_id}-EVT-BADROLE-{j:02d}", "INVALID_ROLE", "Sai vai trò tác giả",
                "2026-12-10T10:00:00+07:00", f"{run_id}-B-CASE", str(record_version),
                "support_agent", "INTERNAL", "support_agent", "false",
            ])
        for j in range(1, 6):
            w.writerow([
                f"{run_id}-CASE-BIG-{j:02d}", "ACC-999", "DRIVES", f"SN-BIG-{j:02d}",
                f"{run_id}-EVT-OVER8K-{j:02d}", "support_agent", oversized,
                "2026-12-10T10:00:00+07:00", f"{run_id}-B-CASE", str(record_version),
                "support_agent", "INTERNAL", "support_agent", "false",
            ])

    # 2. customer_product_links.csv (300 rows)
    links_path = tmp_dir / "customer_product_links.csv"
    links_header = [
        "link_id", "account_key", "product_code", "serial_number", "link_status",
        "confidence_score", "link_source", "confirmed_by", "confirmed_at", "conflict_note",
        "batch_id", "record_version", "owner", "access_label", "permitted_audience",
    ]
    with links_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(links_header)
        for i in range(1, 296):
            prod = products[i % 2]
            status = "approved" if i <= 270 else ("pending_review" if i <= 285 else "conflicted")
            w.writerow([
                f"{run_id}-LNK-{i:04d}",
                f"ACC-{(i % 25) + 1:03d}",
                prod,
                f"SN-{prod[:3]}-{i:05d}",
                status,
                "1.0" if status == "approved" else "0.65",
                "crm_registration" if status == "approved" else "auto_inference",
                "knowledge_steward" if status == "approved" else "",
                "2026-12-10T08:00:00+07:00" if status == "approved" else "",
                "" if status == "approved" else "Cần kiểm tra thủ công theo DAT 03",
                f"{run_id}-B-LINK",
                str(record_version),
                "knowledge_steward",
                "INTERNAL",
                "support_agent|technical_approver|knowledge_steward",
            ])
        for j in range(1, 6):
            w.writerow([
                f"{run_id}-LNK-BAD-{j:02d}", "ACC-999", "MOTORS", f"SN-LBAD-{j:02d}",
                "approved", "0.95", "auto_inference", "knowledge_steward",
                "2026-12-10T08:00:00+07:00", "Vi phạm DAT 03 auto_inference approved",
                f"{run_id}-B-LINK", str(record_version), "knowledge_steward", "INTERNAL", "knowledge_steward",
            ])

    # 3. curated_knowledge_passages.csv (300 rows)
    passages_path = tmp_dir / "curated_knowledge_passages.csv"
    passages_header = [
        "passage_key", "document_title", "document_code", "revision", "effective_status",
        "section_name", "section_number", "page_number", "owner", "product_applicability",
        "language", "approved_audience", "risk_class", "supersession_link", "passage_content",
        "is_approved", "approved_by", "approved_at", "batch_id", "record_version",
    ]
    oversized_kp = "Đoạn trích tri thức vượt 8000 ký tự để kiểm tra quarantine: " + ("Hướng dẫn đo cách điện cuộn dây động cơ bằng Megohmmeter 500V DC. " * 130)
    with passages_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(passages_header)
        for i in range(1, 296):
            prod = products[i % 2]
            is_superseded = (i % 25 == 0)
            eff = "superseded" if is_superseded else "current"
            sup_link = f"{run_id}-PKG-{i - 1:04d}" if is_superseded else ""
            approved = "false" if is_superseded else "true"
            w.writerow([
                f"{run_id}-PKG-{i:04d}",
                f"Tài liệu Kỹ thuật SongNhat {prod} Tập {(i % 5) + 1}",
                f"{run_id}-DOC-{prod[:3]}-{i:04d}",
                "2" if not is_superseded else "1",
                eff,
                f"Mục kỹ thuật {categories[i % 3]} {i:04d}",
                f"{(i % 9) + 1}.{i}",
                str((i % 200) + 1),
                "knowledge_steward",
                prod,
                "vi",
                "support_agent|technical_approver|knowledge_steward",
                "MEDIUM",
                sup_link,
                f"[{categories[i % 3]}] Hướng dẫn kỹ thuật chuẩn hóa cho {prod} bản ghi #{i:04d}: kiểm tra thông số vận hành, nhiệt độ và an toàn điện.",
                approved,
                "knowledge_steward" if approved == "true" else "",
                "2026-12-10T08:00:00+07:00" if approved == "true" else "",
                f"{run_id}-B-PASS",
                str(record_version),
            ])
        for j in range(1, 4):
            w.writerow([
                f"{run_id}-PKG-SUPBAD-{j:02d}", "Superseded Missing Link", f"{run_id}-SB-{j:02d}",
                "1", "superseded", "Mục lỗi", f"9.{j}", str(j), "knowledge_steward", "DRIVES",
                "vi", "support_agent", "MEDIUM", "",
                "Bản ghi superseded thiếu supersession_link để kiểm tra quarantine.",
                "false", "", "", f"{run_id}-B-PASS", str(record_version),
            ])
        for j in range(1, 3):
            w.writerow([
                f"{run_id}-PKG-OVER8K-{j:02d}", "Oversized Passage >8000", f"{run_id}-OV-{j:02d}",
                "1", "current", "Mục quá dài", f"8.{j}", str(j), "knowledge_steward", "MOTORS",
                "vi", "support_agent", "LOW", "", oversized_kp,
                "false", "", "", f"{run_id}-B-PASS", str(record_version),
            ])

    return {
        "cases_and_events.csv": (cases_path, 390, 10),
        "customer_product_links.csv": (links_path, 295, 5),
        "curated_knowledge_passages.csv": (passages_path, 295, 5),
    }


def _build_stale_datasets(tmp_dir: Path, run_id: str) -> Dict[str, Path]:
    """Build 30-row late batch (record_version=1 < existing record_version=2) across 3 schemas."""
    stale_dir = tmp_dir / "stale"
    stale_dir.mkdir(exist_ok=True)

    # 10 stale case_events
    cases_path = stale_dir / "cases_and_events.csv"
    with cases_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "case_key", "account_key", "product_code", "serial_number", "event_id",
            "event_author_role", "original_text", "event_time", "batch_id", "record_version",
            "owner", "access_label", "permitted_audience", "is_customer_report",
        ])
        for i in range(1, 11):
            prod = "MOTORS" if i % 2 == 0 else "DRIVES"
            w.writerow([
                f"{run_id}-CASE-{i:04d}", f"ACC-{(i % 25) + 1:03d}", prod, f"SN-{prod[:3]}-{i:05d}",
                f"{run_id}-EVT-{i:04d}", "support_agent", "STALE_OVERWRITE_ATTEMPT_V1",
                "2026-12-09T08:00:00+07:00", f"{run_id}-B-STALE-CASE", "1",
                "support_agent", "INTERNAL", "support_agent|technical_approver", "false",
            ])

    # 10 stale customer_product_links
    links_path = stale_dir / "customer_product_links.csv"
    with links_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "link_id", "account_key", "product_code", "serial_number", "link_status",
            "confidence_score", "link_source", "confirmed_by", "confirmed_at", "conflict_note",
            "batch_id", "record_version", "owner", "access_label", "permitted_audience",
        ])
        for i in range(1, 11):
            prod = "MOTORS" if i % 2 == 0 else "DRIVES"
            w.writerow([
                f"{run_id}-LNK-{i:04d}", f"ACC-{(i % 25) + 1:03d}", prod, f"SN-{prod[:3]}-{i:05d}",
                "rejected", "0.10", "crm_registration", "knowledge_steward",
                "2026-12-09T08:00:00+07:00", "STALE_OVERWRITE_ATTEMPT_V1",
                f"{run_id}-B-STALE-LINK", "1", "knowledge_steward", "INTERNAL", "knowledge_steward",
            ])

    # 10 stale curated_knowledge_passages
    passages_path = stale_dir / "curated_knowledge_passages.csv"
    with passages_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "passage_key", "document_title", "document_code", "revision", "effective_status",
            "section_name", "section_number", "page_number", "owner", "product_applicability",
            "language", "approved_audience", "risk_class", "supersession_link", "passage_content",
            "is_approved", "approved_by", "approved_at", "batch_id", "record_version",
        ])
        for i in range(1, 11):
            prod = "MOTORS" if i % 2 == 0 else "DRIVES"
            w.writerow([
                f"{run_id}-PKG-{i:04d}", "STALE_OVERWRITE_ATTEMPT_V1", f"{run_id}-DOC-{prod[:3]}-{i:04d}",
                "1", "current", "Stale Section", f"{(i % 9) + 1}.{i}", str((i % 200) + 1),
                "knowledge_steward", prod, "vi", "support_agent", "LOW", "",
                "STALE_OVERWRITE_ATTEMPT_V1 không được phép ghi đè phiên bản v2.",
                "true", "knowledge_steward", "2026-12-09T08:00:00+07:00",
                f"{run_id}-B-STALE-PASS", "1",
            ])

    return {
        "cases_and_events.csv": cases_path,
        "customer_product_links.csv": links_path,
        "curated_knowledge_passages.csv": passages_path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify OPS 01 ingestion (1,000 rows + 4 scenarios) on PostgreSQL")
    parser.add_argument("--base-url", default=os.getenv("BACKEND_URL", "http://localhost:8000"))
    parser.add_argument("--email", default=os.getenv("SEED_ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--password", default=os.getenv("SEED_ADMIN_PASSWORD", "Admin@123"))
    parser.add_argument("--pg-user", default=os.getenv("POSTGRES_USER", "songnhat"))
    parser.add_argument("--pg-db", default=os.getenv("POSTGRES_DB", "songnhat_copilot"))
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    repo_root = Path(args.repo_root)
    run_id = f"OPS01-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    results: Dict[str, Any] = {
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url,
    }

    with httpx.Client(base_url=args.base_url, timeout=60.0) as client:
        # 0. Authenticate to get valid Bearer token
        login_res = client.post("/api/auth/login", json={"email": args.email, "password": args.password})
        login_res.raise_for_status()
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        results["auth_ok"] = True

        pg_version = _psql_scalar("SELECT version();", repo_root, args.pg_user, args.pg_db)
        results["postgres_version"] = pg_version

        with tempfile.TemporaryDirectory(prefix="ops01_") as tmp:
            tmp_dir = Path(tmp)
            datasets = _build_datasets(tmp_dir, run_id, record_version=2)

            # ---------------------------------------------------------------
            # (a) 1,000 changed rows
            # ---------------------------------------------------------------
            t0 = time.perf_counter()
            scenario_a: Dict[str, Any] = {"files": {}}
            for filename, (path, exp_acc, exp_quar) in datasets.items():
                batch_id = f"{run_id}-A-{filename.split('.')[0]}"
                tf0 = time.perf_counter()
                with path.open("rb") as fh:
                    resp = client.post(
                        "/api/v1/ingestion/upload",
                        headers=headers,
                        files={"file": (filename, fh, "text/csv")},
                        data={"import_type": "increment", "batch_id": batch_id},
                    )
                resp.raise_for_status()
                body = resp.json()
                elapsed_f = round(time.perf_counter() - tf0, 4)
                scenario_a["files"][filename] = {
                    "batch_id": batch_id,
                    "expected_total": exp_acc + exp_quar,
                    "expected_accepted": exp_acc,
                    "expected_quarantined": exp_quar,
                    "actual_total": body["total_rows"],
                    "actual_accepted": body["accepted"],
                    "actual_quarantined": body["quarantined"],
                    "inserted_rows": body["inserted_rows"],
                    "quarantined_rows": body["quarantined_rows"],
                    "db_available": body["db_available"],
                    "reconciliation_ok": body["reconciliation_ok"],
                    "elapsed_seconds": elapsed_f,
                }
                assert body["db_available"] is True
                assert body["reconciliation_ok"] is True
                assert body["accepted"] == exp_acc
                assert body["quarantined"] == exp_quar
            total_elapsed_a = round(time.perf_counter() - t0, 4)
            counts_after_a = _db_counts(repo_root, args.pg_user, args.pg_db, run_id)
            scenario_a["total_elapsed_seconds"] = total_elapsed_a
            scenario_a["sla_under_30_min"] = total_elapsed_a < 1800.0
            scenario_a["db_counts"] = counts_after_a
            assert counts_after_a["case_events"] == 390
            assert counts_after_a["customer_product_links"] == 295
            assert counts_after_a["knowledge_passages"] == 295
            assert counts_after_a["import_quarantine"] == 20
            results["scenario_a_1000_rows"] = scenario_a

            # ---------------------------------------------------------------
            # (b) Duplicate batch replay (Idempotency)
            # ---------------------------------------------------------------
            t0 = time.perf_counter()
            scenario_b: Dict[str, Any] = {"files": {}}
            for filename, (path, exp_acc, exp_quar) in datasets.items():
                batch_id = f"{run_id}-A-{filename.split('.')[0]}"  # exact replay batch_id
                with path.open("rb") as fh:
                    resp = client.post(
                        "/api/v1/ingestion/upload",
                        headers=headers,
                        files={"file": (filename, fh, "text/csv")},
                        data={"import_type": "increment", "batch_id": batch_id},
                    )
                resp.raise_for_status()
                body = resp.json()
                scenario_b["files"][filename] = {
                    "batch_id": batch_id,
                    "total_rows": body["total_rows"],
                    "accepted": body["accepted"],
                    "quarantined": body["quarantined"],
                    "reconciliation_ok": body["reconciliation_ok"],
                }
                assert body["reconciliation_ok"] is True
            counts_after_b = _db_counts(repo_root, args.pg_user, args.pg_db, run_id)
            scenario_b["total_elapsed_seconds"] = round(time.perf_counter() - t0, 4)
            scenario_b["db_counts_before"] = counts_after_a
            scenario_b["db_counts_after"] = counts_after_b
            scenario_b["zero_duplicates_confirmed"] = (
                counts_after_b["case_events"] == counts_after_a["case_events"]
                and counts_after_b["customer_product_links"] == counts_after_a["customer_product_links"]
                and counts_after_b["knowledge_passages"] == counts_after_a["knowledge_passages"]
                and counts_after_b["import_quarantine"] == counts_after_a["import_quarantine"]
            )
            assert scenario_b["zero_duplicates_confirmed"] is True
            results["scenario_b_idempotency"] = scenario_b

            # ---------------------------------------------------------------
            # (c) Late batch (older version=1 vs existing version=2)
            # ---------------------------------------------------------------
            stale_datasets = _build_stale_datasets(tmp_dir, run_id)
            t0 = time.perf_counter()
            scenario_c: Dict[str, Any] = {"files": {}}
            for filename, path in stale_datasets.items():
                batch_id = f"{run_id}-C-STALE-{filename.split('.')[0]}"
                with path.open("rb") as fh:
                    resp = client.post(
                        "/api/v1/ingestion/upload",
                        headers=headers,
                        files={"file": (filename, fh, "text/csv")},
                        data={"import_type": "increment", "batch_id": batch_id},
                    )
                resp.raise_for_status()
                body = resp.json()
                scenario_c["files"][filename] = {
                    "batch_id": batch_id,
                    "total_rows": body["total_rows"],
                    "accepted": body["accepted"],
                    "quarantined": body["quarantined"],
                    "reconciliation_ok": body["reconciliation_ok"],
                }
                assert body["accepted"] == 0, f"Expected 0 accepted for stale {filename}, got {body}"
                assert body["quarantined"] == 10, f"Expected 10 quarantined for stale {filename}, got {body}"
                assert body["reconciliation_ok"] is True

            stale_quarantined_db = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM import_quarantine WHERE batch_id LIKE '{run_id}-C-STALE-%' AND quarantine_reason = 'STALE_VERSION';",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            overwritten_cases = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM case_events WHERE event_id LIKE '{run_id}%' AND (record_version <> 2 OR original_text LIKE 'STALE_OVERWRITE%');",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            overwritten_links = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM customer_product_links WHERE link_id LIKE '{run_id}%' AND (record_version <> 2 OR COALESCE(conflict_note, '') LIKE 'STALE_OVERWRITE%');",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            overwritten_passages = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM knowledge_passages WHERE metadata->>'passage_key' LIKE '{run_id}%' AND ((metadata->>'record_version')::int <> 2 OR document_name LIKE 'STALE_OVERWRITE%');",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            scenario_c["total_elapsed_seconds"] = round(time.perf_counter() - t0, 4)
            scenario_c["stale_quarantined_in_db"] = stale_quarantined_db
            scenario_c["overwritten_rows"] = {
                "case_events": overwritten_cases,
                "customer_product_links": overwritten_links,
                "knowledge_passages": overwritten_passages,
            }
            assert stale_quarantined_db == 30
            assert overwritten_cases == 0 and overwritten_links == 0 and overwritten_passages == 0
            results["scenario_c_stale_version"] = scenario_c

            # ---------------------------------------------------------------
            # (d) Tombstone (logical deletion / deactivation + reconciliation)
            # ---------------------------------------------------------------
            t0 = time.perf_counter()
            tombstone_targets = [
                ("cases_and_events.csv", f"{run_id}-EVT-0001", "DAT 02 explicit deletion test for case event"),
                ("customer_product_links.csv", f"{run_id}-LNK-0001", "DAT 02 explicit revocation of customer-product link"),
                ("curated_knowledge_passages.csv", f"{run_id}-PKG-0001", "DAT 02 explicit withdrawal of knowledge passage"),
            ]
            scenario_d: Dict[str, Any] = {"entries": []}
            for src_file, src_key, reason in tombstone_targets:
                tb_batch = f"{run_id}-D-TOMB-{src_file.split('.')[0]}"
                resp = client.post(
                    "/api/v1/ingestion/tombstone",
                    headers=headers,
                    json={
                        "source_file": src_file,
                        "source_key": src_key,
                        "reason": reason,
                        "authorized_by": args.email,
                        "batch_id": tb_batch,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                assert body["status"] == "tombstone_recorded"
                assert body["deactivated_rows"] == 1
                assert body["dat02_compliant"] is True
                scenario_d["entries"].append(body)

            case_remaining = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM case_events WHERE event_id = '{run_id}-EVT-0001';",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            link_status_after = _psql_scalar(
                f"SELECT link_status FROM customer_product_links WHERE link_id = '{run_id}-LNK-0001';",
                repo_root, args.pg_user, args.pg_db,
            )
            passage_state_after = _psql_scalar(
                f"SELECT is_approved || '|' || COALESCE(metadata->>'effective_status','') || '|' || COALESCE(metadata->>'is_tombstoned','') FROM knowledge_passages WHERE metadata->>'passage_key' = '{run_id}-PKG-0001';",
                repo_root, args.pg_user, args.pg_db,
            )
            tombstones_in_quarantine = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM import_quarantine WHERE batch_id LIKE '{run_id}-D-TOMB-%' AND is_tombstone = TRUE AND quarantine_reason = 'TOMBSTONE';",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            tombstone_batches = int(
                _psql_scalar(
                    f"SELECT COUNT(*) FROM run_ingestion_batches WHERE batch_id LIKE '{run_id}-D-TOMB-%' AND import_type = 'tombstone' AND reconciliation_ok = TRUE;",
                    repo_root, args.pg_user, args.pg_db,
                )
            )
            scenario_d["total_elapsed_seconds"] = round(time.perf_counter() - t0, 4)
            scenario_d["db_verification"] = {
                "case_event_remaining": case_remaining,
                "customer_product_link_status": link_status_after,
                "knowledge_passage_state": passage_state_after,
                "tombstones_in_import_quarantine": tombstones_in_quarantine,
                "tombstone_batches_reconciled": tombstone_batches,
            }
            assert case_remaining == 0
            assert link_status_after == "rejected"
            assert passage_state_after == "false|withdrawn|true", f"Unexpected passage state: {passage_state_after}"
            assert tombstones_in_quarantine == 3
            assert tombstone_batches == 3
            results["scenario_d_tombstone"] = scenario_d

    results["overall_status"] = "PASS"
    output = json.dumps(results, indent=2, ensure_ascii=False)
    if args.json_out:
        Path(args.json_out).write_text(output, encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
