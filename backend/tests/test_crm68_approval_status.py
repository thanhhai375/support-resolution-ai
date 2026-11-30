"""Unit test suite for CRM-68:

[BUG] approval_status: CHECK chỉ cho 'Approved' nhưng code ghi 'APPROVED' nên quyết định duyệt không lưu được.
"""

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.main import Base
from models import CopilotPackage


def test_schema_sql_chk_copilot_approval_status_accepts_uppercase():
    """docs/database/schema.sql must allow uppercase APPROVED, PENDING, REJECTED."""
    schema_path = Path(__file__).resolve().parents[2] / "docs" / "database" / "schema.sql"
    content = schema_path.read_text(encoding="utf-8")

    match = re.search(
        r"CONSTRAINT chk_copilot_approval_status\s*CHECK\s*\((.*?)\s*\),",
        content,
        re.DOTALL | re.IGNORECASE,
    )
    assert match is not None, "chk_copilot_approval_status not found in schema.sql"
    check_def = match.group(1).upper()

    assert "UPPER" in check_def, "chk_copilot_approval_status should use UPPER() for case insensitivity"
    assert "APPROVED" in check_def
    assert "PENDING" in check_def
    assert "REJECTED" in check_def


def test_initial_schema_sql_chk_copilot_approval_status_matches():
    """backend/migrations/001_initial_schema.sql must match schema.sql."""
    schema_path = Path(__file__).resolve().parents[1] / "migrations" / "001_initial_schema.sql"
    content = schema_path.read_text(encoding="utf-8")

    match = re.search(
        r"CONSTRAINT chk_copilot_approval_status\s*CHECK\s*\((.*?)\s*\),",
        content,
        re.DOTALL | re.IGNORECASE,
    )
    assert match is not None, "chk_copilot_approval_status not found in 001_initial_schema.sql"
    check_def = match.group(1).upper()

    assert "UPPER" in check_def
    assert "APPROVED" in check_def
    assert "PENDING" in check_def
    assert "REJECTED" in check_def


def test_approval_status_persistence_approved_and_rejected():
    """Verify that CopilotPackage records correctly store 'APPROVED' and 'REJECTED'."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    ticket_id = uuid.uuid4()
    pkg = CopilotPackage(
        ticket_id=ticket_id,
        intent="TECHNICAL_ESCALATION",
        case_summary="Motor fault E001",
        approval_status="Pending",
    )
    session.add(pkg)
    session.commit()

    # Simulate approval (as performed in camunda_workflow._persist_decision)
    pkg.approval_status = "APPROVED"
    pkg.reviewed_by = "engineer@songnhat.vn"
    pkg.reviewed_at = datetime.now(timezone.utc)
    session.commit()

    saved = session.execute(
        select(CopilotPackage).where(CopilotPackage.ticket_id == ticket_id)
    ).scalars().first()
    assert saved.approval_status == "APPROVED"
    assert saved.reviewed_by == "engineer@songnhat.vn"

    # Simulate rejection
    pkg.approval_status = "REJECTED"
    pkg.review_note = "Need more diagnostics"
    session.commit()

    saved_rejected = session.execute(
        select(CopilotPackage).where(CopilotPackage.ticket_id == ticket_id)
    ).scalars().first()
    assert saved_rejected.approval_status == "REJECTED"
    assert saved_rejected.review_note == "Need more diagnostics"
