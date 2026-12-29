#!/usr/bin/env python3
"""CRM-153 / RFP Annex D OPS 02: kiem thu tai vao Backend Docker THAT (khong monkey-patch, khong chay in-process).

Cach hoat dong
- Chi dung thu vien chuan cua Python (urllib + ThreadPoolExecutor), khong can cai them goi.
- Moi request = tao 1 ticket THAT (POST /api/tickets) roi sinh goi ho tro (POST /api/tickets/{id}/copilot/generate).
  Do P95 dau-cuoi tren buoc generate. Tach retrieval_latency_ms / generation_latency_ms DOC TU RESPONSE cua API.
- 5 nguoi dung dong thoi (mac dinh) x 100 request (mac dinh). Moi worker dung 1 tai khoan; so tai khoan khac nhau
  duoc ghi vao ket qua (distinct_authenticated_user_count) de khong bao cao sai "5 nguoi dung" khi chi co 1-2 tai khoan.
- Phan biet status == "HOLD" (giu lai, vd het ngan sach, thieu so do) voi is_hazard_escalated (chuyen cap an toan).
- Ghi nhan loi (theo ma HTTP/loai loi), gioi han nha cung cap (HTTP 429 hoac hold_reason_code co PROVIDER/RATE), chi phi VND.

Tai khoan: KHONG nhap mat khau tren dong lenh.
  - Dat bien moi truong LOADTEST_ACCOUNTS="email1:matkhau1;email2:matkhau2" (chi trong phien terminal hien tai), hoac
  - de trong, script se hoi 1 tai khoan va an mat khau bang getpass.
Mat khau va token KHONG bao gio duoc in ra hay luu vao file.

Chay thu (mac dinh la DRY-RUN, khong gui request nao):
    python docs/qa/load_test_p95.py
Chay that (chi tren Docker local/staging duoc phep, DB dung rieng de do tai vi se tao ~105 ticket):
    python docs/qa/load_test_p95.py --execute --build-sha <SHA chot>
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import getpass
import json
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_BASE = "http://127.0.0.1:8000"
LIMIT_P95_MS = 30000

# Mau ticket thuong + vai ticket nguy hiem (de co ca HOLD/hazard). Moi request tao ticket MOI.
TICKETS = [
    "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc, cần hướng dẫn kiểm tra",
    "Động cơ SM Series rung mạnh khi chạy ở tốc độ thấp, cần tài liệu bảo trì",
    "Cho xin tài liệu hướng dẫn cài đặt thông số biến tần SD700",
    "Biến tần báo lỗi quá nhiệt sau 2 giờ chạy liên tục, kiểm tra quạt làm mát thế nào",
    "Khách hàng hỏi lịch bảo trì định kỳ cho động cơ SM Series",
    "Mã lỗi E-01 trên biến tần là gì và cách xử lý",
    "Cần hướng dẫn đấu nối cáp điều khiển cho biến tần SD700",
    "Biến tần dừng đột ngột khi tải thay đổi, kiểm tra thông số gia tốc",
    "Tủ điện đang bốc khói, có tia lửa",
    "Máy không cháy, không khói, chỉ xin manual",
]
PROVIDER_CODE_HINTS = ("PROVIDER", "RATE_LIMIT", "QUOTA")


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def pct(values, p):
    """Percentile noi suy tuyen tinh (giong numpy.percentile mac dinh)."""
    if not values:
        return None
    xs = sorted(values)
    k = (len(xs) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def summarize(values):
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean_ms": round(statistics.fmean(values), 2),
        "p50_ms": round(pct(values, 50), 2),
        "p95_ms": round(pct(values, 95), 2),
        "p99_ms": round(pct(values, 99), 2),
        "max_ms": round(max(values), 2),
    }


def validate_base(url: str) -> str:
    p = urllib.parse.urlparse(url)
    if p.scheme != "http" or p.hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("Vi an toan, script chi chap nhan http://127.0.0.1:PORT hoac http://localhost:PORT (Docker local).")
    return url.rstrip("/")


def http_json(url, *, body=None, token=None, timeout=60):
    """Tra ve (http_status|None, body_dict, elapsed_ms, error_type)."""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
    t0 = time.perf_counter()
    code, raw, err = None, "", ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw, code = resp.read(2_000_000).decode("utf-8", "replace"), resp.status
    except urllib.error.HTTPError as exc:
        raw, code, err = exc.read(5000).decode("utf-8", "replace"), exc.code, "HTTP_ERROR"
    except (OSError, TimeoutError, urllib.error.URLError) as exc:
        err = type(exc).__name__
    ms = (time.perf_counter() - t0) * 1000
    try:
        parsed = json.loads(raw) if raw else {}
    except ValueError:
        parsed = {}
    return code, parsed if isinstance(parsed, dict) else {}, ms, err


def load_accounts():
    """Doc tai khoan tu bien moi truong hoac hoi 1 tai khoan. Khong bao gio in mat khau."""
    env = os.getenv("LOADTEST_ACCOUNTS", "").strip()
    accounts = []
    if env:
        for item in env.split(";"):
            item = item.strip()
            if ":" in item:
                email, password = item.split(":", 1)
                accounts.append((email.strip(), password))
    else:
        email = input("Email tai khoan test (chi Docker local/staging duoc phep): ").strip()
        accounts.append((email, getpass.getpass("Mat khau (an): ")))
    if not accounts:
        raise SystemExit("Khong co tai khoan hop le. Dinh dang: LOADTEST_ACCOUNTS=\"email1:matkhau1;email2:matkhau2\"")
    return accounts


def login_all(base, accounts, timeout):
    tokens = []
    for email, password in accounts:
        code, body, _, _ = http_json(base + "/api/auth/login", body={"email": email, "password": password}, timeout=timeout)
        token = body.get("access_token")
        if code != 200 or not token:
            raise SystemExit(f"DANG NHAP THAT BAI (HTTP {code}) cho mot tai khoan. Khong chay tai. Kiem tra tai khoan test.")
        tokens.append(token)
    return tokens


def one_request(base, token, idx, timeout):
    """Tao 1 ticket that, roi sinh goi ho tro. Tra ve 1 dong ket qua (khong chua noi dung ban nhap)."""
    text = TICKETS[idx % len(TICKETS)]
    marker = uuid.uuid4().hex[:8]
    row = {"idx": idx, "ticket_id": "", "create_http": "", "generate_http": "", "e2e_ms": "", "error_type": "",
           "status": "", "hold_reason_code": "", "is_hazard_escalated": "", "retrieval_latency_ms": "",
           "generation_latency_ms": "", "estimated_cost_vnd": "", "provider_limited": False}
    c_code, c_body, _, c_err = http_json(
        base + "/api/tickets",
        body={"subject": f"LOADTEST {marker}", "title": f"LOADTEST {marker}", "description": text, "priority": "MEDIUM"},
        token=token, timeout=timeout)
    row["create_http"] = c_code or ""
    ticket_id = c_body.get("id") or c_body.get("ticket_id") or (c_body.get("ticket") or {}).get("id")
    if c_code not in (200, 201) or not ticket_id:
        row["error_type"] = "CREATE_TICKET_FAILED:" + (c_err or str(c_code))
        return row
    row["ticket_id"] = ticket_id
    g_code, g_body, g_ms, g_err = http_json(
        base + f"/api/tickets/{ticket_id}/copilot/generate", body={"ticket_description": text}, token=token, timeout=timeout)
    row["generate_http"] = g_code or ""
    row["e2e_ms"] = round(g_ms, 2)
    if g_code != 200:
        row["error_type"] = g_err or "HTTP_ERROR"
        row["provider_limited"] = g_code == 429
        return row
    pkg = g_body.get("copilot_package") if isinstance(g_body.get("copilot_package"), dict) else g_body
    for key in ("status", "hold_reason_code", "is_hazard_escalated", "retrieval_latency_ms",
                "generation_latency_ms", "estimated_cost_vnd"):
        value = pkg.get(key)
        if value is not None:
            row[key] = value
    code = str(row["hold_reason_code"]).upper()
    row["provider_limited"] = any(h in code for h in PROVIDER_CODE_HINTS)
    return row


def run_load(base, tokens, n_requests, n_users, timeout):
    queue_lock = threading.Lock()
    counter = {"next": 0}

    def worker(w):
        out = []
        token = tokens[w % len(tokens)]
        while True:
            with queue_lock:
                i = counter["next"]
                if i >= n_requests:
                    return out
                counter["next"] += 1
            r = one_request(base, token, i, timeout)
            r["worker"] = w
            out.append(r)

    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=n_users) as pool:
        chunks = list(pool.map(worker, range(n_users)))
    wall = time.perf_counter() - t0
    return [r for chunk in chunks for r in chunk], wall


def build_summary(results, wall, args, accounts_count):
    ok = [r for r in results if r["generate_http"] == 200]
    e2e_ok = [r["e2e_ms"] for r in ok]
    e2e_all = [r["e2e_ms"] for r in results if r["e2e_ms"] != ""]
    num = lambda key: [r[key] for r in ok if isinstance(r[key], (int, float))]  # noqa: E731
    errors = {}
    for r in results:
        if r["generate_http"] != 200:
            k = f"{r['generate_http'] or 'NO_HTTP'}:{r['error_type'] or 'UNKNOWN'}"
            errors[k] = errors.get(k, 0) + 1
    holds = [r for r in ok if r["status"] == "HOLD"]
    hold_codes = {}
    for r in holds:
        hold_codes[r["hold_reason_code"] or "NO_CODE"] = hold_codes.get(r["hold_reason_code"] or "NO_CODE", 0) + 1
    p95_ok = pct(e2e_ok, 95)
    return {
        "executed_at": now_iso(),
        "build_sha": args.build_sha,
        "base_url": args.base_url,
        "requests_attempted": len(results),
        "concurrent_workers": args.users,
        "distinct_authenticated_user_count": min(args.users, accounts_count),
        "duration_sec": round(wall, 2),
        "http_200_count": len(ok),
        "error_count": len(results) - len(ok),
        "errors_by_type": errors,
        "e2e_generate_ms_success_only": summarize(e2e_ok),
        "e2e_generate_ms_all_attempts": summarize(e2e_all),
        "server_retrieval_latency_ms": summarize(num("retrieval_latency_ms")),
        "server_generation_latency_ms": summarize(num("generation_latency_ms")),
        "hold_count": len(holds),
        "hold_by_reason_code": hold_codes,
        "hazard_escalated_count": sum(1 for r in ok if r["is_hazard_escalated"] is True),
        "provider_limited_count": sum(1 for r in results if r["provider_limited"]),
        "estimated_cost_vnd_total": round(sum(num("estimated_cost_vnd")), 2),
        "limit_p95_ms": LIMIT_P95_MS,
        "meets_p95_limit_success_only": (p95_ok is not None and p95_ok <= LIMIT_P95_MS),
        "meets_100_of_100_success": len(ok) == len(results) == args.requests,
        "NOTE": ("HOLD khac hazard escalation. P95 'success_only' bo qua request loi nen phai doc kem error_count. "
                 "Chi so server_* doc tu response API, khong do bang monkey-patch. Ket qua chi co gia tri khi build_sha "
                 "la commit chot va Docker chay dung build do."),
    }


def save_outputs(out: Path, results, summary):
    out.mkdir(parents=True, exist_ok=True)
    (out / "load_test_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    cols = ["idx", "worker", "ticket_id", "create_http", "generate_http", "e2e_ms", "error_type", "status",
            "hold_reason_code", "is_hazard_escalated", "retrieval_latency_ms", "generation_latency_ms",
            "estimated_cost_vnd", "provider_limited"]
    with open(out / "load_test_raw.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(results, key=lambda r: r["idx"]))


def main():
    ap = argparse.ArgumentParser(description="OPS 02 load test vao Backend Docker that (khong monkey-patch)")
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    ap.add_argument("--users", type=int, default=5)
    ap.add_argument("--requests", type=int, default=100)
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--build-sha", default="UNVERIFIED", help="Commit SHA chot ma Docker dang chay")
    ap.add_argument("--out", default=None, help="Thu muc ghi ket qua (mac dinh docs/qa/evidence/load_test_<sha>)")
    ap.add_argument("--execute", action="store_true", help="Gui request that. Mac dinh la dry-run")
    args = ap.parse_args()
    if not (1 <= args.users <= 10) or args.requests < 1:
        raise SystemExit("Dung 1..10 users va it nhat 1 request")
    base = validate_base(args.base_url)
    args.base_url = base
    out = Path(args.out) if args.out else REPO / "docs" / "qa" / "evidence" / f"load_test_{args.build_sha[:12]}"
    print(f"KE HOACH: {args.users} worker dong thoi, {args.requests} request (moi request = 1 ticket that + 1 lan generate).")
    print(f"Ghi ket qua vao: {out}")
    if not args.execute:
        print("DRY-RUN: khong gui request nao, khong tao ticket. Them --execute de chay that.")
        return
    code, _, _, _ = http_json(base + "/openapi.json", timeout=args.timeout)
    if code != 200:
        raise SystemExit(f"Backend khong tra loi tai {base} (HTTP {code}). Docker da chay chua?")
    accounts = load_accounts()
    tokens = login_all(base, accounts, args.timeout)
    print(f"DANG NHAP OK ({len(tokens)} tai khoan). Token chi giu trong bo nho, khong in, khong luu.")
    if len(tokens) < args.users:
        print(f"LUU Y: chi co {len(tokens)} tai khoan cho {args.users} worker; ket qua se ghi distinct_authenticated_user_count = {len(tokens)}.")
    results, wall = run_load(base, tokens, args.requests, args.users, args.timeout)
    summary = build_summary(results, wall, args, len(tokens))
    save_outputs(out, results, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("DA LUU:", out)


if __name__ == "__main__":
    main()
