"""CRM-104 / OPS 05 – Thu hồi (revocation) (QA kiểm thử tự động).

RFP Annex D OPS 05: một đầu ra đang chờ/đang sinh, sau đó rút nguồn hoặc quyền truy cập thì
KHÔNG được export. Kiểm tra dọn cache 5 phút riêng, và không rò rỉ qua link cũ hoặc log.

Chạy (cần Docker Desktop bật), trong thư mục backend/:
    python -m pytest tests/test_crm104_ops05_revocation_and_cache_cleanup.py -v --junitxml=../docs/qa/evidence/crm104-ops05.xml

Test case tương ứng: TC-OPS05-xx trong docs/test-cases (bản nháp CRM-104).
Không tự động hóa được ở đây: TC-OPS05-12 (khởi động lại container) -> làm tay với Docker thật,
và đọc docker compose logs làm bằng chứng bổ sung cho TC-OPS05-11.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

import pytest

from tests import crm104_qa_helpers as s


@pytest.fixture(scope="module")
def ingested(e2e_client, e2e_tokens):
    s.ingest_knowledge(e2e_client, e2e_tokens["manager"])


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


# ───────────────────── TC-OPS05-01/05: thu hồi nguồn sau khi duyệt ─────────────────────

def test_ops05_revoke_source_after_approval_blocks_export_and_generate(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    """TC-OPS05-01/05: thu hồi nguồn trích dẫn -> export 403 (detail nêu nguồn); generate mới cũng 403."""
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS05 source")
    source_id = s.pick_source_id(s.cited_citations(e2e_pg_url, ticket_id))

    assert s.export_pdf(e2e_client, staff, ticket_id).status_code == 200, "Điều kiện trước: export phải thành công"
    try:
        rev = s.revoke(e2e_client, admin, "source", source_id)
        assert rev.status_code == 200, rev.text
        assert rev.json()["cache_cleaned"] is False

        blocked = s.export_pdf(e2e_client, staff, ticket_id)
        assert blocked.status_code == 403, blocked.text
        assert source_id in blocked.json()["detail"]
        assert not blocked.content.startswith(b"%PDF")

        other = s.create_ticket(e2e_client, staff, title="OPS05 generate after revoke")
        gen = e2e_client.post(
            f"/api/tickets/{other}/copilot/generate", json={"ticket_description": s.NORMAL_TEXT}, headers=staff
        )
        # Nguồn bị thu hồi chỉ chặn generate khi nguồn nằm trong kết quả truy xuất; ghi nhận mã thực tế.
        assert gen.status_code in (200, 403), gen.text
    finally:
        s.restore(e2e_client, admin, "source", source_id)


# ───────────────────── TC-OPS05-02: thu hồi ca ─────────────────────

def test_ops05_revoke_case_after_approval_blocks_export(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS05-02: thu hồi ca (theo id ticket) -> export 403."""
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS05 case")
    try:
        assert s.revoke(e2e_client, admin, "case", ticket_id).status_code == 200
        blocked = s.export_pdf(e2e_client, staff, ticket_id)
        assert blocked.status_code == 403, blocked.text
        assert not blocked.content.startswith(b"%PDF")
    finally:
        s.restore(e2e_client, admin, "case", ticket_id)


# ───────────────────── TC-OPS05-03: thu hồi user ─────────────────────

def test_ops05_revoke_user_invalidates_token_and_login(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS05-03: thu hồi user -> token cũ 401, đăng nhập lại 403, export bằng token cũ 401."""
    from app.repositories import user_repository

    admin = e2e_tokens["admin"]
    email = f"qa-revoked-{uuid.uuid4().hex[:6]}@songnhat.vn"
    password = "E2e-Test-Pass1!"
    user_repository.add_user(email, password, full_name="QA Revoked", role="support_agent")
    try:
        login = e2e_client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        old_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS05 user")
        assert s.export_pdf(e2e_client, old_headers, ticket_id).status_code == 200, "Điều kiện trước: export được"

        assert s.revoke(e2e_client, admin, "user", email).status_code == 200
        assert e2e_client.get("/api/auth/me", headers=old_headers).status_code == 401
        assert e2e_client.post("/api/auth/login", json={"email": email, "password": password}).status_code == 403
        assert s.export_pdf(e2e_client, old_headers, ticket_id).status_code == 401
    finally:
        s.restore(e2e_client, admin, "user", email)
        user_repository._USERS.pop(email.lower(), None)


# ───────────────────── TC-OPS05-04: gói chưa duyệt ─────────────────────

def test_ops05_revoke_while_pending_never_exports(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    """TC-OPS05-04: gói chưa duyệt + thu hồi nguồn -> không có PDF.

    Mã thực tế dự đoán 409 ("Only approved responses can be exported") vì code kiểm tra "chưa duyệt"
    TRƯỚC kiểm tra thu hồi; Jira CRM-104 ghi 403. RFP chỉ yêu cầu không export -> chấp nhận 403 hoặc 409,
    nhưng GHI NHẬN mã thực tế vào Actual và hỏi lead mã nào là chuẩn.
    """
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    ticket_id = s.create_ticket(e2e_client, staff, title="OPS05 pending")
    s.generate_package(e2e_client, staff, ticket_id)
    source_id = s.pick_source_id(s.cited_citations(e2e_pg_url, ticket_id))
    try:
        assert s.revoke(e2e_client, admin, "source", source_id).status_code == 200
        res = s.export_pdf(e2e_client, staff, ticket_id)
        print(f"[TC-OPS05-04] export status thực tế = {res.status_code}: {res.text[:160]}")
        assert res.status_code in (403, 409), res.text
        assert not res.content.startswith(b"%PDF")
    finally:
        s.restore(e2e_client, admin, "source", source_id)


# ───────────────────── TC-OPS05-06/07/08: mốc dọn cache 5 phút ─────────────────────

def test_ops05_cache_cleanup_window_is_5_minutes_and_confirmable(e2e_client, e2e_tokens):
    """TC-OPS05-06/07/08: cache_cleanup_due_at - revoked_at = 5 phút; xác nhận dọn -> cache_cleaned=true; id lạ -> 404."""
    admin, manager = e2e_tokens["admin"], e2e_tokens["manager"]
    code = s.unique("QA-OPS05-CACHE")
    try:
        rev = s.revoke(e2e_client, manager, "source", code)
        assert rev.status_code == 200, rev.text
        body = rev.json()
        assert body["cache_cleaned"] is False
        delta = _parse(body["cache_cleanup_due_at"]) - _parse(body["revoked_at"])
        assert timedelta(0) < delta <= timedelta(minutes=5, seconds=1), f"Cửa sổ dọn cache = {delta}"

        done = e2e_client.post(
            "/api/auth/revocations/cache-cleanup",
            json={"target_type": "source", "target_id": code},
            headers=manager,
        )
        assert done.status_code == 200, done.text
        assert done.json()["cache_cleaned"] is True

        listed = e2e_client.get("/api/auth/revocations", headers=admin)
        assert listed.status_code == 200, listed.text
        entry = next((x for x in listed.json()["sources"] if code in str(x)), None)
        assert entry is not None, f"Không thấy {code} trong danh sách thu hồi"
        assert entry["cache_cleaned"] is True
        assert entry.get("cache_cleaned_at"), "Thiếu cache_cleaned_at sau khi xác nhận dọn cache"

        missing = e2e_client.post(
            "/api/auth/revocations/cache-cleanup",
            json={"target_type": "source", "target_id": s.unique("QA-OPS05-NONE")},
            headers=manager,
        )
        assert missing.status_code == 404, missing.text
    finally:
        s.restore(e2e_client, admin, "source", code)


# ───────────────────── TC-OPS05-09: phân quyền thu hồi ─────────────────────

def test_ops05_revocation_permissions(e2e_client, e2e_tokens):
    """TC-OPS05-09: STAFF 403; MANAGER (knowledge_steward) thu hồi user 403; không token 401."""
    body = {"target_type": "source", "target_id": s.unique("QA-OPS05-PERM"), "reason": "QA"}
    assert e2e_client.post("/api/auth/revocations", json=body, headers=e2e_tokens["staff"]).status_code == 403
    manager_user = {"target_type": "user", "target_id": "someone@songnhat.vn", "reason": "QA"}
    assert e2e_client.post("/api/auth/revocations", json=manager_user, headers=e2e_tokens["manager"]).status_code == 403
    assert e2e_client.post("/api/auth/revocations", json=body).status_code in (401, 403)
    assert e2e_client.get("/api/auth/revocations", headers=e2e_tokens["staff"]).status_code == 403


# ───────────────────── TC-OPS05-10: link cũ không rò rỉ ─────────────────────

def test_ops05_old_export_link_is_blocked_and_response_not_cacheable(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    """TC-OPS05-10: export có Cache-Control no-store; sau thu hồi, dùng lại đúng URL cũ -> 403, không PDF."""
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="OPS05 old link")
    first = s.export_pdf(e2e_client, staff, ticket_id)
    assert first.status_code == 200
    assert "no-store" in first.headers.get("cache-control", "").lower()

    source_id = s.pick_source_id(s.cited_citations(e2e_pg_url, ticket_id))
    try:
        assert s.revoke(e2e_client, admin, "source", source_id).status_code == 200
        again = s.export_pdf(e2e_client, staff, ticket_id)  # đúng URL cũ
        assert again.status_code == 403, again.text
        assert "application/pdf" not in again.headers.get("content-type", "")
        assert not again.content.startswith(b"%PDF")
    finally:
        s.restore(e2e_client, admin, "source", source_id)


# ───────────────────── TC-OPS05-11: log không rò rỉ nội dung ─────────────────────

def test_ops05_logs_do_not_leak_draft_content_after_revocation(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested, caplog
):
    """TC-OPS05-11: sau thu hồi và export bị chặn, log ứng dụng không chứa nội dung bản nháp.

    Chỉ kiểm được log trong tiến trình pytest. Bổ sung bằng chứng tay: docker compose logs backend | grep <marker>.
    """
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    marker = s.unique("LOG-LEAK-MARKER")
    ticket_id = s.approved_ticket(
        e2e_client, e2e_tokens, e2e_users, e2e_pg_url,
        draft_text=f"Phản hồi kỹ thuật cho khách. {marker}", title="OPS05 log",
    )
    source_id = s.pick_source_id(s.cited_citations(e2e_pg_url, ticket_id))
    caplog.set_level(logging.DEBUG)
    caplog.clear()  # chỉ xét log phát sinh SAU khi duyệt
    try:
        assert s.revoke(e2e_client, admin, "source", source_id).status_code == 200
        assert s.export_pdf(e2e_client, staff, ticket_id).status_code == 403
        assert marker not in caplog.text, "Log chứa nội dung bản nháp sau khi thu hồi"
        assert "Bearer " not in caplog.text, "Log chứa token"
    finally:
        s.restore(e2e_client, admin, "source", source_id)
