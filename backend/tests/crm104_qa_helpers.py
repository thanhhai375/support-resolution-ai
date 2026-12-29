"""Helper dùng chung cho test QA CRM-104 (OPS 05 / OPS 06 / OPS 07).

Không phải file test (không có test_ ở đầu tên). Các test CRM-104 import các hàm ở đây.
Chạy trên PostgreSQL thật qua fixture e2e_* trong tests/conftest.py (giống CRM-82).
"""
from __future__ import annotations

import json
import os
import uuid
from io import BytesIO
from typing import Any, Optional

NORMAL_TEXT = "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc"
EVIDENCE_ENV = "E2E_EVIDENCE_DIR"


# ───────────────────────────── DB trực tiếp ─────────────────────────────

def sql_read(pg_url: str, query: str, params: tuple = ()):
    import psycopg2

    conn = psycopg2.connect(pg_url)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall() if cur.description else None
    finally:
        conn.close()


def sql_write(pg_url: str, query: str, params: tuple = ()) -> int:
    """Ghi DB thật có commit (e2e_sql của conftest chỉ đọc, không commit)."""
    import psycopg2

    conn = psycopg2.connect(pg_url)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            affected = cur.rowcount
        conn.commit()
        return affected
    finally:
        conn.close()


# ───────────────────────────── Tiện ích gọi API ─────────────────────────────

def create_ticket(client, headers, description: str = NORMAL_TEXT, title: str = "CRM-104 QA") -> str:
    res = client.post(
        "/api/tickets",
        json={"title": title, "description": description, "product_code": "DRIVES", "priority": "HIGH"},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def generate_package(client, headers, ticket_id: str, description: str = NORMAL_TEXT):
    res = client.post(
        f"/api/tickets/{ticket_id}/copilot/generate",
        json={"ticket_description": description},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res


def set_ticket_field(client, headers, ticket_id: str, **fields):
    res = client.patch(f"/api/tickets/{ticket_id}", json=fields, headers=headers)
    assert res.status_code == 200, res.text
    return res


def set_draft_text(pg_url: str, ticket_id: str, text: str) -> None:
    """Đặt nội dung bản nháp trực tiếp trong DB (dùng để chèn dữ liệu bẩn trước khi duyệt)."""
    n = sql_write(
        pg_url,
        "UPDATE copilot_packages SET draft = %s, draft_response = %s WHERE ticket_id = %s",
        (text, text, ticket_id),
    )
    assert n >= 1, "Không tìm thấy copilot_packages để ghi bản nháp"


def approve(client, engineer_headers, engineer_email: str, ticket_id: str) -> dict:
    res = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        json={"approved_by": engineer_email},
        headers=engineer_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["approval_status"] == "APPROVED", body
    return body


def approved_ticket(
    client,
    tokens: dict,
    users: dict,
    pg_url: str,
    *,
    draft_text: Optional[str] = None,
    recipient: Optional[str] = None,
    title: str = "CRM-104 approved",
    description: str = NORMAL_TEXT,
) -> str:
    """Tạo ticket -> (gắn người nhận) -> generate -> (chèn bản nháp) -> ENGINEER duyệt. Trả về ticket_id."""
    staff, engineer = tokens["staff"], tokens["engineer"]
    ticket_id = create_ticket(client, staff, description, title=title)
    if recipient:
        set_ticket_field(client, staff, ticket_id, intended_recipient=recipient)
    generate_package(client, staff, ticket_id, description)
    if draft_text is not None:
        set_draft_text(pg_url, ticket_id, draft_text)
    approve(client, engineer, users["engineer"]["email"], ticket_id)
    return ticket_id


def export_pdf(client, headers, ticket_id: str, **params):
    return client.get(f"/api/v1/copilot/{ticket_id}/export", headers=headers, params=params or None)


def approval_state(client, headers, ticket_id: str) -> dict:
    res = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def ingest_knowledge(client, auth_headers) -> None:
    """Nạp curated_knowledge_passages.csv như fixture e2e_ingested của test_e2e.py (CRM-48/82/147)."""
    from tests.conftest import e2e_sample_csv

    client.get("/api/knowledge/passages", params={"size": 5}, headers=auth_headers)
    res = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("curated_knowledge_passages.csv", e2e_sample_csv(), "text/csv")},
        data={"import_type": "increment"},
        headers=auth_headers,
    )
    assert res.status_code < 300, res.text


# ───────────────────────────── Nguồn trích dẫn ─────────────────────────────

def cited_citations(pg_url: str, ticket_id: str) -> list[dict]:
    rows = sql_read(pg_url, "SELECT citations FROM copilot_packages WHERE ticket_id = %s", (ticket_id,))
    assert rows, "Chưa có copilot_packages cho ticket"
    value: Any = rows[0][0]
    if isinstance(value, str):
        value = json.loads(value)
    return [c for c in (value or []) if isinstance(c, dict)]


def pick_source_id(citations: list[dict]) -> str:
    """Chọn mã nguồn dùng để thu hồi (ưu tiên document_code, rồi passage_id)."""
    for key in ("document_code", "source_id", "passage_id", "id"):
        for cit in citations:
            val = cit.get(key)
            if val not in (None, ""):
                return str(val)
    raise AssertionError(
        "Gói không có trích dẫn nào để thu hồi nguồn (cần nạp tri thức và ticket có trích dẫn)."
    )


# ───────────────────────────── Thu hồi ─────────────────────────────

def revoke(client, headers, target_type: str, target_id: str, reason: str = "QA CRM-104"):
    return client.post(
        "/api/auth/revocations",
        json={"target_type": target_type, "target_id": target_id, "reason": reason},
        headers=headers,
    )


def restore(client, admin_headers, target_type: str, target_id: str):
    return client.post(
        "/api/auth/revocations/restore",
        json={"target_type": target_type, "target_id": target_id},
        headers=admin_headers,
    )


# ───────────────────────────── PDF ─────────────────────────────

def pdf_reader(content: bytes):
    from pypdf import PdfReader

    return PdfReader(BytesIO(content))


def pdf_text(content: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in pdf_reader(content).pages)


def save_evidence(name: str, data: bytes | str) -> None:
    """Lưu bằng chứng khi đặt biến môi trường E2E_EVIDENCE_DIR (giống CRM-82)."""
    out_dir = os.environ.get(EVIDENCE_ENV)
    if not out_dir:
        return
    os.makedirs(out_dir, exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    kwargs = {} if isinstance(data, bytes) else {"encoding": "utf-8"}
    with open(os.path.join(out_dir, name), mode, **kwargs) as fh:
        fh.write(data)


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"
