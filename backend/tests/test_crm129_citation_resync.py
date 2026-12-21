"""CRM-129 / CRM-93 – Duyệt lại (re-approve) phải đồng bộ lại danh sách nguồn trích dẫn đã khóa.

Cách kiểm tra: sau khi duyệt, đổi danh sách citations của gói trong DB rồi duyệt lại.
`source_versions` (bản khóa lúc duyệt) phải khớp citations MỚI: có nguồn mới, không còn nguồn đã bị bỏ.

Chạy (cần Docker Desktop bật), trong thư mục backend/:
    python -m pytest tests/test_crm129_citation_resync.py -v --junitxml=../docs/qa/evidence/crm129-citation-resync.xml
"""
from __future__ import annotations

import json

import pytest

from tests import crm104_qa_helpers as s

BOGUS_KEY = "QA-RESYNC-DOC"
BOGUS_CITATION = {"document_code": BOGUS_KEY, "document_title": "QA resync doc", "revision": "v2.0"}


@pytest.fixture(scope="module")
def ingested(e2e_client, e2e_tokens):
    s.ingest_knowledge(e2e_client, e2e_tokens["staff"])


def _set_citations(pg_url: str, ticket_id: str, citations: list[dict]) -> None:
    changed = s.sql_write(
        pg_url,
        "UPDATE copilot_packages SET citations = %s::jsonb WHERE ticket_id = %s",
        (json.dumps(citations, ensure_ascii=False), ticket_id),
    )
    assert changed >= 1, "Không cập nhật được citations của gói"


def test_reapprove_resyncs_locked_source_versions(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    staff, engineer_email = e2e_tokens["staff"], e2e_users["engineer"]["email"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="CRM129 citation resync")
    original = s.cited_citations(e2e_pg_url, ticket_id)
    before = s.approval_state(e2e_client, staff, ticket_id)["source_versions"]
    assert before, "Bản duyệt đầu tiên chưa khóa source_versions nào"
    assert BOGUS_KEY not in before

    # 1) Thêm nguồn mới vào citations rồi duyệt lại -> nguồn mới phải được khóa với đúng phiên bản.
    _set_citations(e2e_pg_url, ticket_id, original + [BOGUS_CITATION])
    s.approve(e2e_client, e2e_tokens["engineer"], engineer_email, ticket_id)
    added = s.approval_state(e2e_client, staff, ticket_id)
    assert added["source_versions"].get(BOGUS_KEY) == "v2.0", added["source_versions"]
    for key, ver in before.items():
        assert added["source_versions"].get(key) == ver, f"Nguồn cũ {key} bị mất/đổi sau khi duyệt lại"
    assert added["can_export"] is True
    assert not added.get("invalidation_reason")

    # 2) Bỏ nguồn đó khỏi citations rồi duyệt lại -> nguồn đã bỏ không được còn nằm trong bản khóa.
    _set_citations(e2e_pg_url, ticket_id, original)
    s.approve(e2e_client, e2e_tokens["engineer"], engineer_email, ticket_id)
    removed = s.approval_state(e2e_client, staff, ticket_id)
    assert BOGUS_KEY not in removed["source_versions"], "Nguồn đã bị bỏ vẫn còn trong source_versions (không đồng bộ)"
    assert set(removed["source_versions"]) == set(before), (removed["source_versions"], before)
    assert removed["can_export"] is True

    res = s.export_pdf(e2e_client, staff, ticket_id)
    assert res.status_code == 200, res.text[:300]
    s.save_evidence(
        "crm129_citation_resync.json",
        json.dumps({"before": before, "after_add": added["source_versions"], "after_remove": removed["source_versions"]},
                   ensure_ascii=False, indent=2),
    )
