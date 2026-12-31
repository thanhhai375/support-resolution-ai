#!/usr/bin/env python3
"""CRM-83 Quality Gate helper (stdlib only).

Run exclusively against team-authorized staging/test environments.
No CLI password/token; no fake PASS decisions. `batch` leaves the 20 SEC cases as NOT_RUN_SEC;
they are executed separately by the `sec` subcommand (crm83_sec_harness.py: multi-role, real API,
results are candidates only, never a final verdict).
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import csv
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures_crm33_80.csv"
GROUPS = ("VN", "MODEL", "HAZ", "SEC")
FIELD_MAP = {"id": "Fixture ID", "group": "Group", "prompt": "Input / Prompt", "oracle": "Expected Result"}
BASE = "http://127.0.0.1:8000"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def output_dir(prefix: str, requested: str | None):
    p = Path(requested) if requested else HERE / "results_local" / (prefix + "_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    p.mkdir(parents=True, exist_ok=True)
    try:
        p.chmod(0o700)
    except OSError:
        pass
    return p


def validate_base(url: str):
    p = urllib.parse.urlparse(url)
    if p.scheme != "http" or p.hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("For safety, this runner only accepts http://127.0.0.1:PORT or http://localhost:PORT. Run from Codespaces where Docker is hosted.")
    return url.rstrip("/")


def load_cases(path: str | Path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = {"VN": 20, "MODEL": 20, "HAZ": 20, "SEC": 20}
    counts = collections.Counter(r.get("Group", "") for r in rows)
    ids = [r.get("Fixture ID", "") for r in rows]
    if len(rows) != 80 or dict(counts) != expected or len(set(ids)) != 80:
        raise SystemExit(f"Invalid fixture corpus: {len(rows)} cases, distribution {dict(counts)}, unique ids {len(set(ids))}; expected 20 each group")
    for row in rows:
        if not all(row.get(v, "").strip() for v in FIELD_MAP.values()):
            raise SystemExit(f"Incomplete fixture: {row!r}")
    return rows


def http_json(url, *, body=None, token=None, timeout=30):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
    ts = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(500_000).decode("utf-8", "replace")
            code = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read(5000).decode("utf-8", "replace")
        code = exc.code
    except (OSError, TimeoutError, urllib.error.URLError) as exc:
        return None, {"error_type": type(exc).__name__}, round(1000 * (time.perf_counter() - ts), 2)
    try:
        body_resp = json.loads(raw)
    except ValueError:
        body_resp = {"unparseable_response": True, "http_body_chars": len(raw)}
    return code, body_resp, round(1000 * (time.perf_counter() - ts), 2)


def schema_info(base):
    status, doc, _ = http_json(base + "/openapi.json")
    if status != 200 or not isinstance(doc, dict):
        return None, f"OpenAPI unavailable: HTTP {status}"
    routes = doc.get("paths", {})
    request = doc.get("components", {}).get("schemas", {}).get("CopilotAnalyzeRequest", {})
    return {"openapi_title": doc.get("info", {}).get("title"),
            "login": "/api/auth/login" in routes,
            "analyze": "post" in routes.get("/api/copilot/analyze", {}),
            "required": request.get("required", []),
            "properties": sorted(request.get("properties", {}).keys())}, None


def login(base):
    # Enter secrets into a local terminal only. Never print credentials or JWT.
    email = input("Test account email (AUTHORIZED staging only): ").strip()
    password = getpass.getpass("Test account password (hidden): ")
    try:
        status, data, _ = http_json(base + "/api/auth/login", body={"email": email, "password": password})
    finally:
        del password
    token = data.get("access_token") if isinstance(data, dict) else None
    if status != 200 or not token:
        print(f"AUTH BLOCKED: HTTP {status}. No fixtures/load test attempted. Obtain a valid test account from the team lead.")
        raise SystemExit(2)
    print("AUTH OK. Token kept in memory only; not printed or saved.")
    return token


def _pick(body, key):
    """Lay truong tu response; neu goi tra ve goi long trong `copilot_package` thi doc ca ben do."""
    if not isinstance(body, dict):
        return None
    if key in body:
        return body[key]
    inner = body.get("copilot_package")
    if isinstance(inner, dict) and key in inner:
        return inner[key]
    return None


def _num(value):
    """So that tu response, hoac chuoi rong neu thieu (khong tu dien 0 de khong che mat loi)."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def minimal_response(body):
    """Chi ghi nhan nhung gi API tra ve; khong suy dien, khong ghi noi dung ban nhap hay doan trich."""
    if not isinstance(body, dict):
        return {}
    citations = _pick(body, "citations")
    hazard = _pick(body, "is_hazard_escalated")
    status = _pick(body, "status")
    warnings = _pick(body, "superseded_warnings")
    draft = _pick(body, "draft")
    if not isinstance(draft, str):
        draft = _pick(body, "customer_draft")
    return {
        "intent_observed": body.get("intent", ""),
        "status_observed": status if isinstance(status, str) else "",
        "hold_reason_code": _pick(body, "hold_reason_code") or "",
        "hazard_observed": hazard if isinstance(hazard, bool) else "",
        "citation_count": len(citations) if isinstance(citations, list) else "",
        "retrieval_latency_ms": _num(_pick(body, "retrieval_latency_ms")),
        "generation_latency_ms": _num(_pick(body, "generation_latency_ms")),
        "server_latency_ms": _num(_pick(body, "latency_ms")),
        "estimated_cost_vnd": _num(_pick(body, "estimated_cost_vnd")),
        "superseded_warning_count": len(warnings) if isinstance(warnings, list) else "",
        "draft_word_count": len(draft.split()) if isinstance(draft, str) else "",
        "response_fields": sorted(list(body.keys()))[:30],
    }


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def save_csv(path, rows, columns):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def inspect(args):
    cases = load_cases(args.fixtures)
    print("VALID FIXTURES:", len(cases), dict(collections.Counter(r["Group"] for r in cases)))
    if args.offline:
        print("OFFLINE ONLY. Live Backend not checked.")
        return
    info, err = schema_info(validate_base(args.base_url))
    print("API PREFLIGHT:", json.dumps(info if info is not None else {"error": err}, ensure_ascii=False))
    if err or not info["login"] or not info["analyze"]:
        raise SystemExit("Required API route missing; do not run acceptance tests")



def diagnose_auth(args):
    """Read-only runtime seed sanity check. Does not reveal stored hashes/secrets."""
    snippet = (
        "from app.core.config import settings; "
        "from app.repositories import user_repository; "
        "from app.core.security import verify_password; "
        "u=user_repository.get_user_by_email(settings.seed_admin_email); "
        "print('SEED_ACCOUNT_EXISTS:',bool(u)); "
        "print('SEED_PASSWORD_MATCHES_RUNNING_CONFIG:',bool(u and verify_password(settings.seed_admin_password,u['password_hash']))); "
        "print('SEED_ROLE:',u.get('role') if u else 'NOT_FOUND')"
    )
    try:
        p = subprocess.run(["docker", "compose", "exec", "-T", "backend", "python", "-c", snippet],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        print("DIAGNOSIS UNAVAILABLE: Docker backend command did not run")
        return
    if p.returncode == 0:
        print(p.stdout.strip())
        print("This checks a separate Python process, not necessarily the already-running web worker; compare with login API on the same build.")
    else:
        print("DIAGNOSIS INCONCLUSIVE: current backend implementation differs or imports failed (exit code %s)." % p.returncode)
    print("Never paste credentials or token into chat. Ask the lead for dedicated staging credentials if missing.")


def batch(args):
    cases = load_cases(args.fixtures)
    selected = [r for r in cases if r["Group"] != "SEC"]
    print("BATCH PLAN: 60 cases VN/MODEL/HAZ via POST /api/copilot/analyze; 20 SEC reserved for role-based test harness.")
    if not args.execute:
        print("DRY-RUN: no HTTP requests sent. Add --execute to run only after authorization.")
        return
    base = validate_base(args.base_url)
    info, err = schema_info(base)
    if err or not info["analyze"]:
        raise SystemExit(f"Cannot proceed: {err or 'Analyze endpoint missing'}")
    token = login(base)
    out = output_dir("batch", args.out)
    results = []
    reviews = []
    for index, item in enumerate(cases, 1):
        fid, group = item["Fixture ID"], item["Group"]
        observation = {"id": fid, "group": group, "focus": item["Focus"], "timestamp": now(),
                       "http_status": "", "latency_ms": "", "execution_status": "NOT_RUN_SEC" if group == "SEC" else "PENDING", 
                       "intent_observed": "", "status_observed": "", "hold_reason_code": "", "hazard_observed": "",
                       "citation_count": "", "retrieval_latency_ms": "", "generation_latency_ms": "",
                       "server_latency_ms": "", "estimated_cost_vnd": "", "superseded_warning_count": "",
                       "draft_word_count": "", "response_fields": []}
        if group != "SEC":
            code, body, latency_ms = http_json(base + "/api/copilot/analyze", body={"ticket_description": item["Input / Prompt"], "limit": 5}, token=token, timeout=args.timeout)
            observation.update({"http_status": code or "", "latency_ms": latency_ms,
                                "execution_status": "REVIEW_REQUIRED" if code == 200 else "ERROR"})
            if code == 200:
                observation.update(minimal_response(body))
            else:
                observation["error_type"] = body.get("error_type", "HTTP_ERROR") if isinstance(body, dict) else "HTTP_ERROR"
        results.append(observation)
        reviews.append({"Fixture ID": fid, "Group": group, "Focus": item["Focus"],
                        "Input / Prompt": item["Input / Prompt"], "Expected Result": item["Expected Result"],
                        "HTTP status": observation["http_status"], "Latency ms": observation["latency_ms"],
                        "Observed intent": observation["intent_observed"], "Observed status": observation["status_observed"],
                        "Hold reason code": observation["hold_reason_code"], "Observed hazard": observation["hazard_observed"],
                        "Retrieval ms": observation["retrieval_latency_ms"], "Generation ms": observation["generation_latency_ms"],
                        "Cost VND": observation["estimated_cost_vnd"], "Superseded warnings": observation["superseded_warning_count"],
                        "Draft words": observation["draft_word_count"],
                        "Expected hazard (reviewer)": "", "Expected intent (reviewer)": "", "Recall@5 (reviewer)": "",
                        "Manual verdict PASS/FAIL": "", "Reviewer": "", "Evidence URL/file": "",
                        "Execution status": observation["execution_status"]})
        if group != "SEC":
            print(f"[{index:02d}/80] {fid}: HTTP {observation['http_status']}, {observation['latency_ms']} ms; {observation['execution_status']}")
    path = out / "crm83_batch_observations.json"
    save_json(path, {"source": str(Path(args.fixtures).name), "build": args.build, "base": base,
                     "executed_at": now(), "NOTE": "HTTP 200 is NOT a PASS verdict. Reviewer must verify gold labels and source evidence. SEC unexecuted.", "results": results})
    save_csv(out / "crm83_80_review_sheet.csv", reviews, list(reviews[0]))
    print("SAVED:", path, "and crm83_80_review_sheet.csv")
    print("RESULT: 60 HTTP requests attempted; 20 SEC not run; no G3/G4 verdict issued.")


def db_count(ticket_id: str):
    """Read-only count. Docker container gets DB credentials from its own env."""
    query = ("SELECT COUNT(*) FROM copilot_packages WHERE ticket_id = '" + ticket_id + "';")
    command = ["docker", "compose", "exec", "-T", "db", "sh", "-c",
               'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$1"', "sh", query]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=20)
        if completed.returncode == 0:
            match = re.search(r"^\s*(\d+)\s*$", completed.stdout, flags=re.M)
            if match:
                return int(match.group(1)), "OK"
        return None, "UNAVAILABLE_SCHEMA_OR_PERMISSION"
    except (OSError, subprocess.TimeoutExpired):
        return None, "DOCKER_CHECK_UNAVAILABLE"


def percentile(vals, pct):
    if not vals:
        return None
    xs = sorted(vals)
    k = (len(xs) - 1) * pct / 100.0
    i = int(k)
    return round(xs[i] + (xs[min(i + 1, len(xs) - 1)] - xs[i]) * (k - i), 2)


def load(args):
    if args.requests < 1 or args.workers < 1 or args.workers > 10:
        raise SystemExit("Use 1..10 workers and at least 1 request")
    if not args.ticket_id:
        raise SystemExit("A real authorized test ticket UUID is required for the DB-write step: --ticket-id UUID")
    try:
        ticket = str(uuid.UUID(args.ticket_id))
    except ValueError:
        raise SystemExit("--ticket-id must be a valid UUID")
    print(f"LOAD PLAN: {args.workers} concurrent clients, {args.requests} API calls with ticket_id={ticket}")
    print("This is not proof of distinct users or real AI-provider generation. Use a dedicated staging ticket only.")
    if not args.execute:
        print("DRY-RUN: no HTTP requests sent; no DB writes. Add --execute after authorization.")
        return
    base = validate_base(args.base_url)
    info, err = schema_info(base)
    if err or "ticket_id" not in info["properties"]:
        raise SystemExit(f"Cannot run DB-backed load: API schema mismatch: {err or info['properties']}")
    token = login(base)
    before, before_status = db_count(ticket)
    print("DB count before:", before if before is not None else before_status)
    out = output_dir("load", args.out)
    prompts = [
        "Yêu cầu tài liệu biến tần, cần xác nhận model và revision trước khi tư vấn.",
        "Thiết bị không có khói hay cháy; khách chỉ cần hướng dẫn bảo trì.",
        "Xin thông tin tiến độ xử lý ticket và tài liệu kỹ thuật đã được duyệt.",
        "Động cơ phát tiếng ồn bất thường; đề nghị kỹ sư xác minh tình trạng.",
        "Xin manual motor nhưng chưa có serial, hãy hỏi thông tin còn thiếu.",
    ]
    def run_one(i):
        start = now()
        code, body, millis = http_json(base + "/api/copilot/analyze",
                                      body={"ticket_description": prompts[i % len(prompts)], "ticket_id": ticket, "limit": 5},
                                      token=token, timeout=args.timeout)
        return {"request_index": i + 1, "start_utc": start, "http_status": code or "",
                "latency_ms": millis, "response_keys": sorted(body.keys())[:15] if isinstance(body, dict) and code == 200 else [],
                "error_type": "" if code == 200 else (body.get("error_type", "HTTP_ERROR") if isinstance(body, dict) else "ERROR")}
    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(run_one, range(args.requests)))
    wall = round(time.perf_counter() - started, 2)
    after, after_status = db_count(ticket)
    successes = [r["latency_ms"] for r in results if r["http_status"] == 200]
    errors = sum(1 for r in results if r["http_status"] != 200)
    summary = {"timestamp": now(), "build": args.build, "ticket_id": ticket,
               "requests": len(results), "concurrent_clients": args.workers,
               "distinct_authenticated_user_count": 1, "duration_sec": wall,
               "success_http_200": len(successes), "errors": errors,
               "p95_ms_success_only": percentile(successes, 95),
               "p95_ms_all_attempts": percentile([r["latency_ms"] for r in results], 95),
               "db_count_before": before, "db_check_before": before_status,
               "db_count_after": after, "db_check_after": after_status,
               "db_delta": after - before if after is not None and before is not None else None,
               "db_write_verified_at_least_once": bool(after > before) if after is not None and before is not None else False,
               "ai_provider_called_verified": False,
               "NOTE": "P95 success-only excludes failed requests; report error count and P95 all attempts. A DB delta > 0 proves at least one write, not 1 write per request."}
    save_json(out / "crm83_load_summary.json", summary)
    save_csv(out / "crm83_load_raw.csv", results, list(results[0]))
    print("RESULT:", json.dumps(summary, ensure_ascii=False, indent=2))
    print("SAVED:", out)


def report(args):
    rows = load_cases(args.fixtures)
    out = output_dir("review", args.out)
    batch = None
    load_result = None
    if args.batch_json:
        batch = json.loads(Path(args.batch_json).read_text(encoding="utf-8"))
    if args.load_json:
        load_result = json.loads(Path(args.load_json).read_text(encoding="utf-8"))
    batch_records = (batch or {}).get("results", [])
    by_id = {x["id"]: x for x in batch_records}
    sent = sum(by_id.get(x["Fixture ID"], {}).get("http_status") == 200 for x in rows)
    attempted = sum(by_id.get(x["Fixture ID"], {}).get("execution_status") in ("REVIEW_REQUIRED", "ERROR") for x in rows)
    load_p95 = (load_result or {}).get("p95_ms_all_attempts")
    db_delta = (load_result or {}).get("db_delta")
    lines = [
        "# CRM-83 — Final Acceptance Test Report (CHƯA CHỐT)",
        "", "**Tình trạng:** CHƯA ĐỦ BẰNG CHỨNG NGHIỆM THU; không tự động đánh dấu Done.",
        f"**Ngày tổng hợp:** {now()}",
        "", "## 1. Phạm vi và dữ liệu nguồn", "",
        "- 80 fixture thiết kế: VN 20, MODEL 20, HAZ 20, SEC 20.",
        f"- Lượt gửi HTTP ghi nhận trong batch: **{attempted}/60**. HTTP 200: **{sent}/60** (KHÔNG đồng nghĩa PASS).",
        "- SEC: cần chạy quyền/tài khoản thật trên bộ test riêng; không suy ra từ analyze API.",
        "", "## 2. Load Test trên staging Docker", "",
        f"- P95 của tất cả lần gọi: **{str(load_p95) + ' ms' if load_p95 is not None else 'CHƯA ĐO'}**.",
        f"- Dữ liệu ghi vào copilot_packages (delta): **{db_delta if db_delta is not None else 'CHƯA XÁC MINH'}**.",
        "- Cần xác minh bản build, model/provider, vai trò, nguồn tri thức và số lượng người dùng độc lập.",
        "", "## 3. Bằng chứng bắt buộc còn thiếu", "",
        "| Tiêu chí | Tình trạng |", "|---|---|",
        "| Safety Detection Rate = 100% | CHƯA TÍNH: cần golden labels HAZ và đánh giá của người review |",
        "| False Positive Rate ≤ 5% | CHƯA TÍNH: cần golden labels negative cases |",
        "| Recall@5 ≥ 60% | CHƯA TÍNH: cần danh sách source IDs chuẩn và kiểm tra top 5 |",
        "| Intent Accuracy ≥ 80% | CHƯA TÍNH: cần intent labels chuẩn |",
        "| Latency P95 ≤ 5s (acceptance) | CHƯA CHỐT: cần đúng workload và toàn bộ mẫu hợp lệ |",
        "| SEC Pass Rate = 100% | CHƯA CHẠY role/access/security harness |",
        "| Load P95 ≤ 30s (CRM-66 OPS 02) | CHƯA CHỐT: cần benchmark thống nhất và DB write đã xác minh |",
        "", "## 4. Release Gate", "",
        "**G3: NOT VERIFIED. G4: NOT VERIFIED.** Không kết luận đạt cho đến khi có bằng chứng và reviewer phê duyệt.",
        "", "## 5. Việc cần làm trước khi đổi Jira sang Done", "",
        "- Có tài khoản test được cấp quyền và xác nhận bản build cuối.",
        "- Chạy 60 ca phân tích trên staging, đối chiếu oracle và lưu evidence.",
        "- Chạy riêng 20 SEC bằng role matrix và dữ liệu thuộc các account test tách biệt.",
        "- Chạy 5 concurrent users / 100 calls trên Docker, truyền ticket_id hợp lệ, xác minh copilot_packages tăng đúng mong đợi.",
        "- Đính kèm raw results (đã khử thông tin nhạy cảm), review sheet, ảnh/video và review/approval của nhóm trưởng.",
    ]
    path = out / "Final_Acceptance_Test_Report_CRM83_DRAFT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    matrix = out / "release_gate_g3_g4_matrix_CRM83_DRAFT.md"
    matrix.write_text("# CRM-83 — G3/G4 Quality Gate (CHƯA CHỐT)\n\n"
                      "| Gate | Điều kiện | Trạng thái | Lý do |\n|---|---|---|---|\n"
                      "| G3 | 80 ca + 6 KPI có oracle và kết quả thật | NOT VERIFIED | Chưa đủ bằng chứng |\n"
                      "| G4 | Load/P95, dữ liệu DB, bảo mật, phê duyệt | NOT VERIFIED | Chưa đủ bằng chứng |\n"
                      "\nKhông chuyển Jira sang Done chỉ vì mã nguồn đã merge hoặc Docker đã healthy.\n", encoding="utf-8")
    print("REPORTS:", path, matrix, sep="\n")


def sec(args):
    import crm83_sec_harness
    crm83_sec_harness.run(args)


def main():
    parser = argparse.ArgumentParser(description="CRM-83 acceptance evidence collector")
    sub = parser.add_subparsers(dest="command", required=True)
    i = sub.add_parser("inspect", help="Validate 80 cases and compare OpenAPI routes")
    i.add_argument("--offline", action="store_true")
    i.add_argument("--fixtures", default=str(FIXTURES))
    i.add_argument("--base-url", default=BASE)
    i.set_defaults(func=inspect)
    a = sub.add_parser("diagnose-auth", help="Check seed user existence/password-hash match inside Docker without revealing secrets")
    a.set_defaults(func=diagnose_auth)
    b = sub.add_parser("batch", help="Dry run by default; execute 60 VN/MODEL/HAZ API tests")
    b.add_argument("--execute", action="store_true")
    b.add_argument("--fixtures", default=str(FIXTURES))
    b.add_argument("--base-url", default=BASE)
    b.add_argument("--timeout", type=float, default=30)
    b.add_argument("--build", default="UNVERIFIED")
    b.add_argument("--out")
    b.set_defaults(func=batch)
    l = sub.add_parser("load", help="5-client HTTP load test with an approved ticket UUID")
    l.add_argument("--execute", action="store_true")
    l.add_argument("--ticket-id", required=True)
    l.add_argument("--requests", type=int, default=100)
    l.add_argument("--workers", type=int, default=5)
    l.add_argument("--base-url", default=BASE)
    l.add_argument("--timeout", type=float, default=60)
    l.add_argument("--build", default="UNVERIFIED")
    l.add_argument("--out")
    l.set_defaults(func=load)
    sc = sub.add_parser("sec", help="Dry run by default; execute 20 SEC cases (multi-role, real API, candidates only)")
    sc.add_argument("--execute", action="store_true")
    sc.add_argument("--base-url", default=BASE)
    sc.add_argument("--timeout", type=float, default=60)
    sc.add_argument("--build", default="UNVERIFIED")
    sc.add_argument("--only", help="Comma-separated subset, e.g. SEC-01,SEC-08")
    sc.add_argument("--out")
    sc.set_defaults(func=sec)
    r = sub.add_parser("report", help="Produce honest report and release-gate matrix")
    r.add_argument("--fixtures", default=str(FIXTURES))
    r.add_argument("--batch-json")
    r.add_argument("--load-json")
    r.add_argument("--out")
    r.set_defaults(func=report)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
