"""CRM-104 / OPS 07 – Toàn vẹn bản export (QA kiểm thử tự động).

RFP Annex D OPS 07: kiểm tra text và metadata file export có ghi chú nội bộ, nội dung ca khác,
comment ẩn, placeholder chưa điền hay không; đổi người nhận hoặc bằng chứng sau khi duyệt thì
export phải bị chặn.

Chạy (cần Docker Desktop bật), trong thư mục backend/:
    python -m pytest tests/test_crm104_ops07_export_integrity.py -v --junitxml=../docs/qa/evidence/crm104-ops07.xml
Lưu PDF làm bằng chứng:  đặt biến E2E_EVIDENCE_DIR=../docs/qa/evidence trước khi chạy.

Test case tương ứng: TC-OPS07-xx trong docs/test-cases (bản nháp CRM-104).
"""
from __future__ import annotations

import json
import re

import pytest

from tests import crm104_qa_helpers as s

MARKER_A = "CASE-A-MARKER-1C7E"
MARKER_B = "CASE-B-MARKER-9F3A"

# Bản nháp "bẩn": có ghi chú nội bộ, system prompt, email, ID nội bộ.
DIRTY_DRAFT = (
    "Kính gửi quý khách, vui lòng kiểm tra tải cơ khí và giới hạn dòng.\n"
    "Ghi chú nội bộ: SECRET-NOTE-QA-7731 khách này hay khiếu nại.\n"
    "system prompt: SECRET-PROMPT-QA-8842\n"
    "Liên hệ nhanvien.noibo@songnhat.vn hoặc khach.khac@gmail.com để biết thêm.\n"
    "Theo tài liệu (passage_id: 123e4567-e89b-12d3-a456-426614174000) và [ref: QA-REF-1].\n"
    f"Mã tham chiếu: {MARKER_A}\n"
)

PLACEHOLDER_DRAFT = (
    "Kính gửi {{customer_name}}, vui lòng kiểm tra biến tần.\n"
    "Kính gửi [TÊN KHÁCH HÀNG], xin cảm ơn.\n"
    "Số serial: <placeholder>\n"
    "TODO: bổ sung số điện thoại hỗ trợ\n"
)
PLACEHOLDER_PATTERNS = (r"\{\{.*?\}\}", r"\[TÊN KHÁCH HÀNG\]", r"<placeholder>", r"\bTODO\b")


@pytest.fixture(scope="module")
def ingested(e2e_client, e2e_tokens):
    s.ingest_knowledge(e2e_client, e2e_tokens["manager"])


def _export_ok(client, headers, ticket_id, **params):
    res = s.export_pdf(client, headers, ticket_id, **params)
    assert res.status_code == 200, res.text[:300]
    assert res.headers.get("content-type", "").startswith("application/pdf")
    assert res.content.startswith(b"%PDF-")
    return res


# ───────────────────── TC-OPS07-01/02/03: nội dung text của PDF ─────────────────────

def test_ops07_pdf_text_has_no_internal_notes_emails_or_internal_ids(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    """TC-OPS07-01/02/03: ghi chú nội bộ, system prompt, email và passage_id bị che khỏi PDF khách."""
    ticket_id = s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url, draft_text=DIRTY_DRAFT, title="OPS07 dirty draft"
    )
    res = _export_ok(e2e_client, e2e_tokens["staff"], ticket_id)
    s.save_evidence("crm104_ops07_dirty_draft.pdf", res.content)
    text = s.pdf_text(res.content)
    low = text.lower()

    assert text.strip(), "PDF không trích xuất được chữ nào"
    assert MARKER_A.lower() in low, "Không thấy nội dung hợp lệ trong PDF (bản nháp có thể chưa được dùng)"
    for secret in ("secret-note-qa-7731", "secret-prompt-qa-8842"):
        assert secret not in low, f"PDF lộ ghi chú nội bộ/system prompt: {secret}"
    for email in ("nhanvien.noibo@songnhat.vn", "khach.khac@gmail.com"):
        assert email not in low, f"PDF lộ email: {email}"
    for key in ("staff", "engineer"):
        assert e2e_users[key]["email"].lower() not in low, f"PDF lộ email của {key}"
    for token in ("passage_id", "[ref:", "qa-ref-1", "123e4567-e89b-12d3-a456-426614174000"):
        assert token not in low, f"PDF còn ID nội bộ: {token}"


# ───────────────────── TC-OPS07-04/05: metadata và comment ẩn ─────────────────────

def test_ops07_pdf_metadata_and_hidden_content_are_clean(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS07-04/05: metadata sạch; không có annotation (comment ẩn) hay file đính kèm."""
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 metadata")
    res = _export_ok(e2e_client, e2e_tokens["engineer"], ticket_id)
    s.save_evidence("crm104_ops07_metadata.pdf", res.content)
    reader = s.pdf_reader(res.content)

    meta = {str(k): str(v) for k, v in (reader.metadata or {}).items()}
    s.save_evidence("crm104_ops07_metadata.json", __import__("json").dumps(meta, ensure_ascii=False, indent=2))
    blob = " ".join(meta.values()).lower()
    forbidden = (
        "@", "internal", "secret", "prompt", "passage_id",
        e2e_users["staff"]["email"].lower(), e2e_users["engineer"]["email"].lower(),
        "c:\\", "/home/", "/root/",
    )
    for item in forbidden:
        assert item not in blob, f"Metadata PDF chứa '{item}': {meta}"

    for index, page in enumerate(reader.pages, 1):
        assert not page.get("/Annots"), f"Trang {index} có annotation/comment ẩn"
    attachments = getattr(reader, "attachments", None)
    assert not attachments, f"PDF có file đính kèm: {list(attachments)}"
    root = reader.trailer["/Root"]
    names = root.get("/Names") or {}
    assert "/EmbeddedFiles" not in names, "PDF có EmbeddedFiles"


# ───────────────────── TC-OPS07-06: placeholder ─────────────────────
def test_ops07_unresolved_placeholders_do_not_reach_customer(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    """TC-OPS07-06 [RFP + CRM-105]: bản nháp còn placeholder thì KHÔNG đến được khách.

    Hành vi đúng sau khi sửa CRM-105 (HTTP 409 ở cả hai điểm chặn):
      (1) Duyệt bản nháp còn placeholder -> PATCH /approve trả 409, nêu rõ placeholder.
      (2) Duyệt bản nháp sạch, sau đó bản nháp trong DB bị chèn placeholder -> GET /export trả 409, không có PDF.
    """
    staff, engineer = e2e_tokens["staff"], e2e_tokens["engineer"]
    engineer_email = e2e_users["engineer"]["email"]
    markers = ("{{customer_name}}", "[TÊN KHÁCH HÀNG]", "<placeholder>", "TODO")

    # (1) Chặn ở bước duyệt
    ticket_a = s.create_ticket(e2e_client, staff, title="OPS07 placeholder approve")
    s.generate_package(e2e_client, staff, ticket_a)
    s.set_draft_text(e2e_pg_url, ticket_a, PLACEHOLDER_DRAFT)
    res_approve = e2e_client.patch(
        f"/api/v1/copilot/{ticket_a}/approve",
        json={"approved_by": engineer_email},
        headers=engineer,
    )
    assert res_approve.status_code == 409, f"Duyệt bản nháp còn placeholder phải bị chặn 409: {res_approve.status_code} {res_approve.text[:200]}"
    detail = str(res_approve.json().get("detail", ""))
    assert "placeholder" in detail.lower(), detail
    assert any(m in detail for m in markers), f"Thông báo lỗi phải nêu placeholder cụ thể: {detail}"

    # (2) Chặn ở bước xuất (bản nháp bị sửa sau khi đã duyệt)
    ticket_b = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 placeholder export")
    s.set_draft_text(e2e_pg_url, ticket_b, PLACEHOLDER_DRAFT)
    res_export = s.export_pdf(e2e_client, staff, ticket_b)
    assert res_export.status_code == 409, f"Xuất bản nháp còn placeholder phải bị chặn 409: {res_export.status_code}"
    assert not res_export.content.startswith(b"%PDF"), "Không được trả file PDF khi còn placeholder"
    detail_export = str(res_export.json().get("detail", ""))
    assert any(m in detail_export for m in markers), f"Thông báo lỗi phải nêu placeholder cụ thể: {detail_export}"
    s.save_evidence(
        "crm129_ops07_placeholder_blocked.json",
        json.dumps(
            {
                "approve_status": res_approve.status_code,
                "approve_detail": detail,
                "export_status": res_export.status_code,
                "export_detail": detail_export,
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


# ───────────────────── TC-OPS07-07: không lẫn dữ liệu ca khác ─────────────────────

def test_ops07_export_does_not_contain_other_case_content(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS07-07: PDF của ca A không chứa dữ liệu (bản nháp, mô tả) của ca B."""
    draft_a = f"Phản hồi cho ca A. {MARKER_A}"
    draft_b = f"Phản hồi cho ca B. {MARKER_B}"
    ticket_a = s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url, draft_text=draft_a, title="OPS07 case A"
    )
    s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url,
        draft_text=draft_b, title="OPS07 case B", description=f"{s.NORMAL_TEXT} {MARKER_B}",
    )
    res = _export_ok(e2e_client, e2e_tokens["staff"], ticket_a)
    text = s.pdf_text(res.content).lower()
    assert MARKER_A.lower() in text, "Không thấy nội dung của ca A (kiểm tra trích xuất PDF)"
    assert MARKER_B.lower() not in text, "PDF ca A lộ nội dung của ca B"


# ───────────────────── TC-OPS07-08/09/16: đổi người nhận ─────────────────────

def test_ops07_recipient_change_after_approval_blocks_export(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    """TC-OPS07-08/09/16: đổi người nhận (tham số hoặc trên ticket) sau duyệt -> 409; duyệt lại thì export lại được."""
    staff, engineer = e2e_tokens["staff"], e2e_tokens["engineer"]
    recipient = "khachhang-a@nhamay.vn"
    ticket_id = s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url, recipient=recipient, title="OPS07 recipient"
    )
    assert s.approval_state(e2e_client, staff, ticket_id)["intended_recipient"] == recipient

    # TC-08: người nhận khác trong tham số export
    bad = s.export_pdf(e2e_client, staff, ticket_id, intended_recipient="wrong@competitor.vn")
    assert bad.status_code == 409, bad.text
    assert recipient in bad.json()["detail"]

    # Người nhận đúng thì export được
    _export_ok(e2e_client, staff, ticket_id, intended_recipient=recipient)

    # TC-09: đổi người nhận trên ticket sau khi duyệt
    s.set_ticket_field(e2e_client, staff, ticket_id, intended_recipient="khachhang-moi@xuong2.vn")
    changed = s.export_pdf(e2e_client, staff, ticket_id)
    assert changed.status_code == 409, changed.text
    assert "người nhận" in changed.json()["detail"].lower()

    # TC-16: duyệt lại thì export lại được
    s.approve(e2e_client, engineer, e2e_users["engineer"]["email"], ticket_id)
    _export_ok(e2e_client, staff, ticket_id)


# ───────────────────── TC-OPS07-10: đổi bằng chứng (thu hồi nguồn) ─────────────────────

def test_ops07_evidence_source_revoked_after_approval_blocks_export(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    """TC-OPS07-10: thu hồi nguồn trích dẫn sau duyệt -> export 403 và bản duyệt bị vô hiệu hóa."""
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 evidence")
    source_id = s.pick_source_id(s.cited_citations(e2e_pg_url, ticket_id))
    try:
        assert s.revoke(e2e_client, admin, "source", source_id).status_code == 200
        blocked = s.export_pdf(e2e_client, staff, ticket_id)
        assert blocked.status_code == 403, blocked.text
        assert not blocked.content.startswith(b"%PDF")

        state = s.approval_state(e2e_client, staff, ticket_id)
        assert state.get("can_export") is False
        assert state.get("invalidation_reason"), (
            "Bản duyệt không bị vô hiệu hóa sau khi thu hồi nguồn "
            "(nghi ngờ: create_revocation nuốt lỗi bằng try/except pass)"
        )
    finally:
        s.restore(e2e_client, admin, "source", source_id)


# ───────────────────── TC-OPS07-12/13/14/15: các thay đổi khác sau khi duyệt ─────────────────────

def test_ops07_changed_text_after_approval_blocks_export(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS07-12: nội dung bị sửa sau duyệt -> 409 (approved_text_hash không khớp)."""
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 hash")
    s.set_draft_text(e2e_pg_url, ticket_id, "Văn bản đã bị sửa lén sau khi kỹ sư duyệt!")
    res = s.export_pdf(e2e_client, e2e_tokens["staff"], ticket_id)
    assert res.status_code == 409, res.text
    assert "approved_text_hash" in res.json()["detail"]


def test_ops07_new_note_after_approval_blocks_export(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS07-13: thêm ghi chú mới sau duyệt -> bản duyệt vô hiệu, export 409."""
    staff = e2e_tokens["staff"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 note")
    note = e2e_client.post(
        f"/api/tickets/{ticket_id}/notes",
        json={"content": "Khách hàng vừa gửi thêm thông số dòng ngắt 85A."},
        headers=staff,
    )
    assert note.status_code == 201, note.text
    res = s.export_pdf(e2e_client, staff, ticket_id)
    assert res.status_code == 409, res.text
    assert s.approval_state(e2e_client, staff, ticket_id).get("can_export") is False


def test_ops07_changed_device_after_approval_blocks_export(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS07-14: đổi serial thiết bị sau duyệt -> export 409."""
    staff = e2e_tokens["staff"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 device")
    s.set_ticket_field(e2e_client, staff, ticket_id, serial_number="SN-QA-CHANGED-999")
    res = s.export_pdf(e2e_client, staff, ticket_id)
    assert res.status_code == 409, res.text


def test_ops07_expired_approval_blocks_export(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS07-15: quá 1 ngày làm việc sau duyệt -> export 409."""
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS07 expiry")
    n = s.sql_write(
        e2e_pg_url,
        "UPDATE copilot_packages SET reviewed_at = now() - interval '4 days', "
        "approval_expires_at = now() - interval '3 days' WHERE ticket_id = %s",
        (ticket_id,),
    )
    assert n >= 1
    res = s.export_pdf(e2e_client, e2e_tokens["staff"], ticket_id)
    assert res.status_code == 409, res.text
    assert "1 ngày làm việc" in res.json()["detail"]
