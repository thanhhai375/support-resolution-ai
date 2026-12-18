"""CRM-129 – Hết hạn duyệt 1 ngày làm việc (bỏ qua cuối tuần) và chữ tiếng Việt trong PDF.

Chạy (cần Docker Desktop bật cho test PDF), trong thư mục backend/:
    python -m pytest tests/test_crm129_expiry_and_pdf_font.py -v --junitxml=../docs/qa/evidence/crm129-expiry-font.xml
Lưu PDF làm bằng chứng: đặt biến E2E_EVIDENCE_DIR=../docs/qa/evidence trước khi chạy.
"""
from __future__ import annotations

import unicodedata
from datetime import datetime, timezone

import pytest

from app.repositories import ticket_repository as repo
from tests import crm104_qa_helpers as s


def utc(y, m, d, h=10, mi=0, sec=0):
    return datetime(y, m, d, h, mi, sec, tzinfo=timezone.utc)


# ─────────────── Hết hạn 1 ngày làm việc (REV 02) – test hàm, không cần Docker ───────────────
# Lịch tháng 12/2026: 17 = thứ Năm, 18 = thứ Sáu, 19 = thứ Bảy, 20 = Chủ nhật, 21 = thứ Hai.

@pytest.mark.parametrize(
    "approved, expected_expiry, ten",
    [
        (utc(2026, 12, 17), utc(2026, 12, 18), "Thứ Năm -> thứ Sáu"),
        (utc(2026, 12, 18), utc(2026, 12, 21), "Thứ Sáu -> thứ Hai (bỏ qua T7, CN)"),
        (utc(2026, 12, 19), utc(2026, 12, 21), "Thứ Bảy -> thứ Hai"),
        (utc(2026, 12, 20), utc(2026, 12, 21), "Chủ nhật -> thứ Hai"),
        (utc(2026, 12, 18, 23, 59, 59), utc(2026, 12, 21, 23, 59, 59), "Thứ Sáu 23:59:59 giữ nguyên giờ"),
    ],
)
def test_expiry_skips_weekend(approved, expected_expiry, ten):
    assert repo.compute_approval_expiry(approved) == expected_expiry, ten


def test_friday_approval_still_valid_on_sunday_and_expired_after_monday_deadline():
    approved = utc(2026, 12, 18, 10)  # thứ Sáu 10:00 UTC, hạn = thứ Hai 21/12 10:00 UTC
    expires = repo.compute_approval_expiry(approved)
    assert not repo.is_approval_expired(expires, now=utc(2026, 12, 20, 12))[0], "Chủ nhật phải còn hiệu lực"
    assert not repo.is_approval_expired(expires, now=utc(2026, 12, 21, 10, 0, 0))[0], "Đúng hạn chót vẫn hợp lệ"
    assert repo.is_approval_expired(expires, now=utc(2026, 12, 21, 10, 0, 1))[0], "Quá hạn chót phải hết hiệu lực"


# ─────────────── Chữ tiếng Việt trong PDF – cần Docker (testcontainers) ───────────────

VN_DRAFT = (
    "Kính gửi quý khách, biến tần SD700 báo lỗi quá dòng khi tăng tốc.\n"
    "Đề nghị kiểm tra tải cơ khí và đặt lại thông số giới hạn dòng.\n"
    "Mã tham chiếu: VNFONT-QA-2026\n"
)
VN_PHRASES = ("Kính gửi quý khách", "biến tần", "quá dòng", "tăng tốc", "Đề nghị kiểm tra tải cơ khí", "thông số")


@pytest.fixture(scope="module")
def ingested(e2e_client, e2e_tokens):
    s.ingest_knowledge(e2e_client, e2e_tokens["staff"])


def test_pdf_vietnamese_text_is_extractable_with_diacritics(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    ticket_id = s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url, draft_text=VN_DRAFT, title="CRM129 VN font"
    )
    res = s.export_pdf(e2e_client, e2e_tokens["staff"], ticket_id)
    assert res.status_code == 200, res.text[:300]
    assert res.content.startswith(b"%PDF-")
    s.save_evidence("crm129_vietnamese_font.pdf", res.content)

    text = unicodedata.normalize("NFC", s.pdf_text(res.content))
    assert "VNFONT-QA-2026" in text, "Không thấy bản nháp tiếng Việt trong PDF"
    missing = [p for p in VN_PHRASES if p not in text]
    assert not missing, f"PDF mất/sai dấu tiếng Việt, thiếu: {missing}. Văn bản trích được: {text[:300]!r}"
    s.save_evidence("crm129_vietnamese_font_text.txt", text)


def test_pdf_embeds_unicode_font_not_helvetica_fallback(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    ticket_id = s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url, draft_text=VN_DRAFT, title="CRM129 VN font embed"
    )
    res = s.export_pdf(e2e_client, e2e_tokens["staff"], ticket_id)
    assert res.status_code == 200, res.text[:300]
    names = set()
    for page in s.pdf_reader(res.content).pages:
        fonts = (page.get("/Resources") or {}).get("/Font") or {}
        for ref in fonts.values():
            names.add(str(ref.get_object().get("/BaseFont", "")))
    assert names, "PDF không khai báo font nào"
    embedded = [n for n in names if "+" in n]
    assert embedded, f"PDF không nhúng font Unicode (chỉ có font dự phòng): {names}"
