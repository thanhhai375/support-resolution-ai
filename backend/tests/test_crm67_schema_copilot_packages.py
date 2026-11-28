"""Test for CRM-67: Schema docs/database/schema.sql sync with CopilotPackage model."""

import re
from pathlib import Path
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.main import app, Base
from models import CopilotPackage


def test_schema_sql_copilot_packages_columns():
    """Verify that docs/database/schema.sql defines all required columns for copilot_packages."""
    schema_path = Path(__file__).resolve().parents[2] / "docs" / "database" / "schema.sql"
    assert schema_path.exists(), f"Schema file not found at {schema_path}"

    content = schema_path.read_text(encoding="utf-8")

    # Match CREATE TABLE ... copilot_packages
    match = re.search(
        r"CREATE TABLE IF NOT EXISTS copilot_packages\s*\((.*?)\);",
        content,
        re.DOTALL | re.IGNORECASE,
    )
    assert match is not None, "CREATE TABLE copilot_packages not found in schema.sql"
    table_def = match.group(1)

    expected_columns = [
        "id",
        "ticket_id",
        "intent",
        "case_summary",
        "missing_facts",
        "citations",
        "next_step",
        "draft",
        "draft_response",
        "approval_status",
        "reviewed_by",
        "reviewed_at",
        "review_note",
        "created_at",
        "updated_at",
    ]

    for col in expected_columns:
        pattern = rf"\b{col}\b"
        assert re.search(pattern, table_def, re.IGNORECASE), (
            f"Column '{col}' is missing from copilot_packages in docs/database/schema.sql"
        )


def test_schema_sql_chk_copilot_approval_status():
    """Verify that chk_copilot_approval_status supports UPPER or case-insensitive PENDING/APPROVED/REJECTED."""
    schema_path = Path(__file__).resolve().parents[2] / "docs" / "database" / "schema.sql"
    content = schema_path.read_text(encoding="utf-8")

    match = re.search(
        r"CONSTRAINT chk_copilot_approval_status\s*CHECK\s*\((.*?)\s*\),",
        content,
        re.DOTALL | re.IGNORECASE,
    )
    assert match is not None, "chk_copilot_approval_status not found in schema.sql"
    check_def = match.group(1).upper()

    assert "APPROVED" in check_def, "chk_copilot_approval_status must support 'APPROVED'"
    assert "PENDING" in check_def, "chk_copilot_approval_status must support 'PENDING'"
    assert "REJECTED" in check_def, "chk_copilot_approval_status must support 'REJECTED'"


def test_copilot_package_model_attributes_match_schema():
    """Verify that CopilotPackage model has all the attributes and columns matching schema."""
    column_names = {c.name for c in CopilotPackage.__table__.columns}
    expected = {
        "id",
        "ticket_id",
        "intent",
        "case_summary",
        "missing_facts",
        "citations",
        "next_step",
        "draft",
        "draft_response",
        "approval_status",
        "reviewed_by",
        "reviewed_at",
        "review_note",
        "created_at",
        "updated_at",
    }
    assert expected.issubset(column_names), f"Missing columns in CopilotPackage model: {expected - column_names}"


def test_copilot_package_crud_with_all_columns():
    """Verify inserting and updating CopilotPackage with all columns works in database."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    import uuid
    dummy_ticket_id = uuid.uuid4()
    pkg = CopilotPackage(
        ticket_id=dummy_ticket_id,
        intent="TECHNICAL_ESCALATION",
        case_summary="Motor overheating problem",
        missing_facts=["Ambient temperature"],
        citations=[{"doc": "manual.pdf", "page": 10}],
        next_step="Inspect cooling fan",
        draft="Please inspect the fan.",
        draft_response="Please inspect the fan.",
        approval_status="Pending",
    )
    session.add(pkg)
    session.commit()

    saved = session.execute(
        select(CopilotPackage).where(CopilotPackage.ticket_id == dummy_ticket_id)
    ).scalars().first()

    assert saved is not None
    assert saved.intent == "TECHNICAL_ESCALATION"
    assert saved.next_step == "Inspect cooling fan"
    assert saved.draft == "Please inspect the fan."
    assert saved.draft_response == "Please inspect the fan."
    assert saved.approval_status == "Pending"

    # Test updating to APPROVED
    saved.approval_status = "APPROVED"
    saved.reviewed_by = "engineer@songnhat.vn"
    session.commit()

    updated = session.execute(
        select(CopilotPackage).where(CopilotPackage.ticket_id == dummy_ticket_id)
    ).scalars().first()
    assert updated.approval_status == "APPROVED"
    assert updated.reviewed_by == "engineer@songnhat.vn"
