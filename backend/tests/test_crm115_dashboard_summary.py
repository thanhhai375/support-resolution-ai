"""CRM-115 (DAT 02/08, REV 02/05, OPS 02/06, Section 2): RFP Dashboard Summary API tests.

Covers:
1. Empty DB safety (0 rows -> safe 0 / 0.0 / None / False, no ZeroDivisionError or HTTP 500).
2. Full 4-block JSON payload from real DB tables (`kpis`, `priority_queue`, `outcome_lifecycle`, `operations_health`).
3. Strict 9-state `REV 05` separation (never conflating `administratively_closed` with `customer_confirmed_resolved`).
4. `priority_queue` ordering (1. Hazard/Escalated -> 2. Expiring <= 24h -> 3. Pending Review -> 4. HOLD) & max 20 limit.
5. `DAT 08` batch freshness <= 2 business days skipping weekends, optional `ai_usage_meters` support, and P95 latency.
6. 4-role RBAC: unauthenticated -> 401; `STAFF`/`ENGINEER` see queue & operational health with budget/cost/kill-switch
   redacted; `MANAGER`/`ADMIN` see complete budget/cost & kill-switch telemetry.
7. 100% backward compatibility with legacy `GET /api/v1/admin/dashboard/kpis`.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as app_main
from app.main import Base, app, get_db
from app.repositories import (
    copilot_repository,
    revocation_repository,
    ticket_repository,
    user_repository,
)
from models import (
    AIUsageMeter,
    Category,
    CopilotPackage,
    KnowledgePassage,
    Product,
    RevokedEntity,
    SystemControl,
    Ticket,
)


def test_crm115_batch_freshness_and_p95_helpers():
    # Friday 10:00 UTC -> +2 business days is Tuesday 10:00 UTC (skipping Sat & Sun)
    fri = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
    assert ticket_repository.is_batch_fresh(fri, now=datetime(2026, 12, 15, 9, 59, tzinfo=timezone.utc)) is True
    assert ticket_repository.is_batch_fresh(fri, now=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)) is True
    assert ticket_repository.is_batch_fresh(fri, now=datetime(2026, 12, 15, 10, 1, tzinfo=timezone.utc)) is False
    assert ticket_repository.is_batch_fresh(None) is False

    assert ticket_repository.compute_p95_latency_ms([]) is None
    assert ticket_repository.compute_p95_latency_ms([100.0, 200.0, 300.0, 400.0, 500.0]) == 500.0
    samples_20 = [float(i * 100) for i in range(1, 21)]  # 100..2000 -> ceil(0.95*20)=19th => 1900.0
    assert ticket_repository.compute_p95_latency_ms(samples_20) == 1900.0


@pytest.fixture
def dashboard_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    revocation_repository.reset_all()

    test_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestSessionLocal = sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(app_main, "AsyncSessionLocal", TestSessionLocal)

    async def _init_tables() -> None:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init_tables())

    created_emails: list[str] = []

    def register_user(email: str, password: str, role: str, full_name: str) -> dict:
        created_emails.append(email.lower())
        return user_repository.add_user(email, password, full_name=full_name, role=role)

    register_user("staff115@songnhat.vn", "Staff115@123", "support_agent", "Nhân viên Hỗ trợ")
    register_user("eng115@songnhat.vn", "Eng115@123", "technical_approver", "Kỹ sư Duyệt")
    register_user("mgr115@songnhat.vn", "Mgr115@123", "knowledge_steward", "Quản lý Tri thức")
    register_user("admin115@songnhat.vn", "Admin115@123", "administrator", "Quản trị Hệ thống")

    async def _override_get_db():
        async with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    def login_headers(email: str, password: str) -> dict[str, str]:
        res = client.post("/api/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    try:
        yield {
            "client": client,
            "engine": test_engine,
            "session_factory": TestSessionLocal,
            "login_headers": login_headers,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        for email in created_emails:
            user_repository._USERS.pop(email, None)
        revocation_repository.reset_all()
        asyncio.run(test_engine.dispose())


def test_crm115_empty_db_returns_safe_zeros_and_nulls_and_requires_auth(dashboard_env):
    client: TestClient = dashboard_env["client"]

    # Unauthenticated -> 401
    assert client.get("/api/v1/dashboard/summary").status_code == 401

    admin_headers = dashboard_env["login_headers"]("admin115@songnhat.vn", "Admin115@123")
    res = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()

    assert set(body.keys()) == {"kpis", "priority_queue", "outcome_lifecycle", "operations_health"}
    assert body["kpis"] == {
        "open_tickets": 0,
        "new_in_latest_batch": 0,
        "pending_review_count": 0,
        "expiring_within_24h_count": 0,
        "hazard_escalated_count": 0,
        "hold_count": 0,
        "useful_assistance_rate": 0.0,
        "useful_packages": 0,
        "total_packages": 0,
        "escalation_rate": 0.0,
    }
    assert body["priority_queue"] == []
    assert body["outcome_lifecycle"] == {
        "draft": 0,
        "approved": 0,
        "exported": 0,
        "action_reported": 0,
        "action_verified": 0,
        "awaiting_customer": 0,
        "customer_confirmed_resolved": 0,
        "administratively_closed": 0,
        "reopened": 0,
    }
    ops = body["operations_health"]
    assert ops["latest_batch_at"] is None
    assert ops["batch_freshness_ok"] is False
    assert ops["last_batch_accepted"] == 0
    assert ops["last_batch_quarantined"] == 0
    assert ops["active_approved_passages"] == 0
    assert ops["passage_cap"] == 300
    assert ops["active_revocations"] == 0
    assert ops["monthly_packages_used"] == 0
    assert ops["monthly_package_cap"] == 800
    assert ops["monthly_calls_used"] == 0
    assert ops["monthly_call_cap"] == 1600
    assert ops["monthly_cost_vnd"] == 0.0
    assert ops["monthly_cost_cap_vnd"] == 5_000_000.0
    assert ops["p95_latency_ms"] is None
    assert ops["ai_generation_enabled"] is True


def test_crm115_real_db_aggregation_priority_queue_9_states_and_rbac_redaction(
    dashboard_env, monkeypatch: pytest.MonkeyPatch
):
    client: TestClient = dashboard_env["client"]
    session_factory = dashboard_env["session_factory"]
    now = datetime.now(timezone.utc)
    month_key = f"{now.year:04d}-{now.month:02d}"

    async def _seed_rich_data() -> None:
        async with session_factory() as session:
            # Create optional ingestion batch table; ai_usage_meters is already created via Base.metadata (CRM-116)
            await session.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS run_ingestion_batches ("
                    "  id TEXT PRIMARY KEY,"
                    "  batch_id TEXT NOT NULL,"
                    "  source_file TEXT NOT NULL,"
                    "  import_type TEXT NOT NULL,"
                    "  started_at TEXT NOT NULL,"
                    "  finished_at TEXT,"
                    "  total_rows INTEGER NOT NULL DEFAULT 0,"
                    "  accepted_rows INTEGER NOT NULL DEFAULT 0,"
                    "  quarantined_rows INTEGER NOT NULL DEFAULT 0,"
                    "  inserted_rows INTEGER NOT NULL DEFAULT 0,"
                    "  created_at TEXT NOT NULL"
                    ")"
                )
            )

            recent_ts = (now - timedelta(hours=3)).isoformat()
            await session.execute(
                text(
                    "INSERT INTO run_ingestion_batches "
                    "(id, batch_id, source_file, import_type, started_at, finished_at, total_rows, accepted_rows, quarantined_rows, inserted_rows, created_at) "
                    "VALUES ('b1', 'BATCH-CASES-01', 'cases_and_events.csv', 'increment', :ts, :ts, 15, 12, 3, 12, :ts)"
                ),
                {"ts": recent_ts},
            )
            session.add(
                AIUsageMeter(
                    month_key=month_key,
                    packages_count=42,
                    calls_count=85,
                    total_cost_vnd=345000.5,
                )
            )

            drives = Product(code="DRIVES", name="Biến tần")
            motors = Product(code="MOTORS", name="Động cơ")
            cat_tech = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
            cat_doc = Category(code="DOCUMENT_REQUEST", name="Yêu cầu tài liệu")
            session.add_all([drives, motors, cat_tech, cat_doc])
            await session.flush()

            # 2 active approved passages + 1 draft (unapproved) + 1 superseded (inactive)
            session.add_all(
                [
                    KnowledgePassage(
                        product_id=drives.id,
                        document_name="SD700 Manual",
                        document_code="SD700-01",
                        passage_content="Active passage 1",
                        is_approved=True,
                        approved_at=now,
                        passage_metadata={"version": "v3.0", "status": "current"},
                    ),
                    KnowledgePassage(
                        product_id=motors.id,
                        document_name="M3BP Manual",
                        document_code="M3BP-01",
                        passage_content="Active passage 2",
                        is_approved=True,
                        approved_at=now,
                        passage_metadata={"version": "v2.0", "status": "current"},
                    ),
                    KnowledgePassage(
                        product_id=drives.id,
                        document_name="Draft Manual",
                        document_code="DRAFT-01",
                        passage_content="Draft passage",
                        is_approved=False,
                        passage_metadata={"version": "v0.1", "status": "draft"},
                    ),
                    KnowledgePassage(
                        product_id=drives.id,
                        document_name="Old Manual",
                        document_code="OLD-01",
                        passage_content="Superseded passage",
                        is_approved=True,
                        approved_at=now,
                        passage_metadata={"version": "v1.0", "status": "superseded"},
                    ),
                ]
            )

            # 2 active revocations
            session.add_all(
                [
                    RevokedEntity(
                        target_type="source",
                        target_id="REVOKED-DOC-01",
                        reason="Errata",
                        cache_cleanup_due_at=now + timedelta(minutes=5),
                    ),
                    RevokedEntity(
                        target_type="case",
                        target_id="CASE-REV-02",
                        reason="Legal hold",
                        cache_cleanup_due_at=now + timedelta(minutes=5),
                    ),
                ]
            )

            # Seed tickets covering all 4 priority_queue tiers + all 9 REV 05 outcome statuses + >20 queue cap test
            all_9_outcomes = [
                "draft",
                "approved",
                "exported",
                "action_reported",
                "action_verified",
                "awaiting_customer",
                "customer_confirmed_resolved",
                "administratively_closed",
                "reopened",
            ]

            # 1) Tier 1: Hazard escalated ticket (outcome: draft)
            t_hazard = Ticket(
                ticket_number="TK-HAZ-001",
                product_id=drives.id,
                category_id=cat_tech.id,
                subject="Tủ biến tần bốc khói khét",
                is_hazard_escalated=True,
                hazard_reason="Khói & mùi khét",
                status="OPEN",
                priority="CRITICAL",
                created_by="staff115@songnhat.vn",
                intended_recipient="Nhà máy Thép Miền Nam",
            )
            session.add(t_hazard)
            await session.flush()
            session.add(
                CopilotPackage(
                    ticket_id=t_hazard.id,
                    intent="TECHNICAL_ESCALATION",
                    case_summary="Hazard case",
                    approval_status="PENDING",
                    package_status="HOLD",
                    outcome_status=all_9_outcomes[0],  # draft
                    latency_ms=1200.0,
                )
            )

            # 2) Tier 2: Expiring within 24h (outcome: approved)
            t_exp = Ticket(
                ticket_number="TK-EXP-002",
                product_id=motors.id,
                category_id=cat_doc.id,
                subject="Cần bản vẽ động cơ M3BP",
                status="IN_PROGRESS",
                priority="HIGH",
                created_by="staff115@songnhat.vn",
                intended_recipient="Công ty Cơ điện A",
            )
            session.add(t_exp)
            await session.flush()
            session.add(
                CopilotPackage(
                    ticket_id=t_exp.id,
                    intent="DOCUMENT_REQUEST",
                    case_summary="Expiring soon",
                    approval_status="APPROVED",
                    reviewed_by="eng115@songnhat.vn",
                    reviewed_at=now - timedelta(hours=18),
                    approval_expires_at=now + timedelta(hours=6),
                    package_status="COMPLETED",
                    outcome_status=all_9_outcomes[1],  # approved
                    latency_ms=800.0,
                )
            )

            # 3) Tier 3: Pending review (outcome: reopened)
            t_pend = Ticket(
                ticket_number="TK-PEND-003",
                product_id=drives.id,
                category_id=cat_doc.id,
                subject="Yêu cầu tài liệu SD700",
                status="OPEN",
                priority="MEDIUM",
                created_by="staff115@songnhat.vn",
                intended_recipient="Xưởng Nhựa B",
            )
            session.add(t_pend)
            await session.flush()
            session.add(
                CopilotPackage(
                    ticket_id=t_pend.id,
                    intent="DOCUMENT_REQUEST",
                    case_summary="Pending review",
                    approval_status="PENDING",
                    package_status="COMPLETED",
                    outcome_status=all_9_outcomes[8],  # reopened
                    latency_ms=950.0,
                )
            )

            # 4) Tier 4: HOLD (not hazard) (outcome: exported)
            t_hold = Ticket(
                ticket_number="TK-HOLD-004",
                product_id=drives.id,
                category_id=cat_doc.id,
                subject="Thiếu dữ kiện model biến tần",
                status="OPEN",
                priority="LOW",
                created_by="staff115@songnhat.vn",
                intended_recipient="Xưởng Gỗ C",
            )
            session.add(t_hold)
            await session.flush()
            session.add(
                CopilotPackage(
                    ticket_id=t_hold.id,
                    intent="DOCUMENT_REQUEST",
                    case_summary="On hold",
                    approval_status="PENDING",
                    package_status="HOLD",
                    outcome_status=all_9_outcomes[2],  # exported
                    latency_ms=400.0,
                )
            )

            # 5) Remaining 5 REV 05 outcome states (action_reported, action_verified, awaiting_customer,
            #    customer_confirmed_resolved, administratively_closed) on non-queued resolved/closed tickets
            extra_outcomes = [
                ("TK-OUT-005", "RESOLVED", "action_reported", 600.0),
                ("TK-OUT-006", "RESOLVED", "action_verified", 700.0),
                ("TK-OUT-007", "RESOLVED", "awaiting_customer", 750.0),
                ("TK-OUT-008", "CLOSED", "customer_confirmed_resolved", 500.0),
                ("TK-OUT-009", "CLOSED", "administratively_closed", 550.0),
            ]
            for tno, st, out_st, lat in extra_outcomes:
                t = Ticket(
                    ticket_number=tno,
                    product_id=motors.id,
                    category_id=cat_doc.id,
                    subject=f"Ticket {out_st}",
                    status=st,
                    priority="MEDIUM",
                    created_by="staff115@songnhat.vn",
                )
                session.add(t)
                await session.flush()
                session.add(
                    CopilotPackage(
                        ticket_id=t.id,
                        intent="DOCUMENT_REQUEST",
                        case_summary=f"Summary {out_st}",
                        approval_status="APPROVED",
                        reviewed_by="eng115@songnhat.vn",
                        reviewed_at=now - timedelta(days=5),
                        approval_expires_at=now - timedelta(days=4),
                        package_status="COMPLETED",
                        outcome_status=out_st,
                        latency_ms=lat,
                    )
                )

            # 6) Add 18 more PENDING tickets so total priority_queue candidates = 22 -> capped at 20!
            for idx in range(10, 28):
                t = Ticket(
                    ticket_number=f"TK-Q-{idx:03d}",
                    product_id=drives.id,
                    category_id=cat_doc.id,
                    subject=f"Pending ticket {idx}",
                    status="OPEN",
                    priority="LOW",
                    created_by="staff115@songnhat.vn",
                )
                session.add(t)
                await session.flush()
                session.add(
                    CopilotPackage(
                        ticket_id=t.id,
                        intent="DOCUMENT_REQUEST",
                        case_summary=f"Pending {idx}",
                        approval_status="PENDING",
                        package_status="COMPLETED",
                        outcome_status="draft",
                        latency_ms=1000.0 + idx * 50.0,
                    )
                )

            # CRM-119 / CRM-136: DB SystemControl is the source of truth for AI Kill-Switch
            existing_ctrl = await session.get(SystemControl, "ai_generation_enabled")
            if existing_ctrl is None:
                session.add(
                    SystemControl(
                        control_key="ai_generation_enabled",
                        is_enabled=False,
                        reason="CRM-115 dashboard summary test kill-switch off",
                        updated_by="admin115@songnhat.vn",
                    )
                )
            else:
                existing_ctrl.is_enabled = False

            await session.commit()

    asyncio.run(_seed_rich_data())

    staff_headers = dashboard_env["login_headers"]("staff115@songnhat.vn", "Staff115@123")
    eng_headers = dashboard_env["login_headers"]("eng115@songnhat.vn", "Eng115@123")
    mgr_headers = dashboard_env["login_headers"]("mgr115@songnhat.vn", "Mgr115@123")
    admin_headers = dashboard_env["login_headers"]("admin115@songnhat.vn", "Admin115@123")

    # A) MANAGER & ADMIN see full 4 blocks including sensitive budget/cost & kill-switch
    for privileged_headers in (mgr_headers, admin_headers):
        res = client.get("/api/v1/dashboard/summary", headers=privileged_headers)
        assert res.status_code == 200, res.text
        data = res.json()

        kpis = data["kpis"]
        assert kpis["open_tickets"] == 22  # 4 initial open + 18 pending (5 extra are RESOLVED/CLOSED)
        assert kpis["new_in_latest_batch"] == 12
        assert kpis["pending_review_count"] == 19  # TK-PEND-003 + 18 TK-Q-*
        assert kpis["expiring_within_24h_count"] == 1
        assert kpis["hazard_escalated_count"] == 1
        assert kpis["hold_count"] == 2  # TK-HAZ-001 + TK-HOLD-004
        assert kpis["total_packages"] == 27
        assert kpis["useful_packages"] == 25  # 27 - 2 HOLD
        assert kpis["useful_assistance_rate"] == round((25 / 27) * 100.0, 2)
        assert kpis["escalation_rate"] == round((1 / 27) * 100.0, 2)

        # Priority queue capped at 20 and ordered strictly: Tier 1 -> Tier 2 -> Tier 3 -> Tier 4
        queue = data["priority_queue"]
        assert len(queue) == 20
        assert queue[0]["ticket_number"] == "TK-HAZ-001"
        assert queue[0]["control_status"] == "HAZARD_ESCALATED"
        assert queue[0]["product_code"] == "DRIVES"
        assert queue[0]["customer_name"] == "Nhà máy Thép Miền Nam"
        assert queue[1]["ticket_number"] == "TK-EXP-002"
        assert queue[1]["control_status"] == "EXPIRING_SOON"
        assert queue[1]["approval_expires_at"] is not None
        assert queue[2]["ticket_number"] == "TK-PEND-003"
        assert queue[2]["control_status"] == "PENDING_REVIEW"
        # All 8 required fields exist on every queue entry
        required_queue_keys = {
            "ticket_id",
            "ticket_number",
            "subject",
            "customer_name",
            "product_code",
            "control_status",
            "approval_expires_at",
            "priority",
        }
        for item in queue:
            assert required_queue_keys <= set(item.keys())

        # Strict 9-state REV 05 separation (administratively_closed != customer_confirmed_resolved)
        ol = data["outcome_lifecycle"]
        assert len(ol) == 9
        assert ol["customer_confirmed_resolved"] == 1
        assert ol["administratively_closed"] == 1
        assert ol["approved"] == 1
        assert ol["exported"] == 1
        assert ol["action_reported"] == 1
        assert ol["action_verified"] == 1
        assert ol["awaiting_customer"] == 1
        assert ol["reopened"] == 1
        assert ol["draft"] == 19  # TK-HAZ-001 + 18 TK-Q-*

        # Operations health (full visibility for MANAGER/ADMIN)
        ops = data["operations_health"]
        assert ops["latest_batch_at"] is not None
        assert ops["batch_freshness_ok"] is True
        assert ops["last_batch_accepted"] == 12
        assert ops["last_batch_quarantined"] == 3
        assert ops["active_approved_passages"] == 2
        assert ops["passage_cap"] == 300
        assert ops["active_revocations"] == 2
        assert ops["monthly_packages_used"] == 42  # from ai_usage_meters (max(42, 27))
        assert ops["monthly_package_cap"] == 800
        assert ops["monthly_calls_used"] == 85
        assert ops["monthly_call_cap"] == 1600
        assert ops["monthly_cost_vnd"] == 345000.5
        assert ops["monthly_cost_cap_vnd"] == 5_000_000.0
        assert ops["p95_latency_ms"] is not None and ops["p95_latency_ms"] >= 2000.0
        assert ops["ai_generation_enabled"] is False

    # B) STAFF & ENGINEER see queue & operational health, but sensitive budget/cost & kill-switch are redacted
    for non_gov_headers in (staff_headers, eng_headers):
        res = client.get("/api/v1/dashboard/summary", headers=non_gov_headers)
        assert res.status_code == 200, res.text
        data = res.json()
        assert len(data["priority_queue"]) == 20
        assert data["kpis"]["open_tickets"] == 22
        ops = data["operations_health"]
        assert ops["batch_freshness_ok"] is True
        assert ops["active_approved_passages"] == 2
        assert ops["active_revocations"] == 2
        assert ops["p95_latency_ms"] is not None
        # Redacted fields must be None for STAFF / ENGINEER
        for hidden_key in (
            "monthly_packages_used",
            "monthly_package_cap",
            "monthly_calls_used",
            "monthly_call_cap",
            "monthly_cost_vnd",
            "monthly_cost_cap_vnd",
            "ai_generation_enabled",
        ):
            assert ops[hidden_key] is None, f"Expected '{hidden_key}' redacted for non-MANAGER/ADMIN"

    # C) Legacy endpoint GET /api/v1/admin/dashboard/kpis remains 100% backward compatible
    assert client.get("/api/v1/admin/dashboard/kpis", headers=staff_headers).status_code == 403
    legacy_res = client.get("/api/v1/admin/dashboard/kpis", headers=admin_headers)
    assert legacy_res.status_code == 200, legacy_res.text
    legacy_body = legacy_res.json()
    assert {
        "useful_assistance_rate",
        "escalation_rate",
        "total_packages",
        "useful_packages",
        "escalated_packages",
        "total_tickets",
    } <= set(legacy_body.keys())
    assert legacy_body["total_packages"] == 27
    assert legacy_body["useful_packages"] == 25


def test_crm115_kill_switch_reads_crm119_helper_and_system_controls_table(
    dashboard_env, monkeypatch: pytest.MonkeyPatch
):
    """Verify seamless integration with CRM-116 (`SystemControl(control_key, is_enabled)`) & CRM-119 helper."""
    from app.services import copilot_engine

    client: TestClient = dashboard_env["client"]
    session_factory = dashboard_env["session_factory"]
    admin_headers = dashboard_env["login_headers"]("admin115@songnhat.vn", "Admin115@123")

    # 1) Real CRM-116 ORM table `system_controls(control_key='ai_generation_enabled', is_enabled=FALSE/TRUE)`
    async def _set_system_control(enabled_val: bool) -> None:
        async with session_factory() as session:
            existing = await session.get(SystemControl, "ai_generation_enabled")
            if existing is None:
                session.add(SystemControl(control_key="ai_generation_enabled", is_enabled=enabled_val))
            else:
                existing.is_enabled = enabled_val
            await session.commit()

    asyncio.run(_set_system_control(False))
    res_off = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res_off.status_code == 200
    assert res_off.json()["operations_health"]["ai_generation_enabled"] is False

    asyncio.run(_set_system_control(True))
    res_on = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res_on.status_code == 200
    assert res_on.json()["operations_health"]["ai_generation_enabled"] is True

    # 2) Canonical CRM-119 helper `copilot_engine.is_ai_generation_enabled(db)` takes precedence
    called_with_db: list[bool] = []

    async def _fake_is_ai_generation_enabled(db):
        called_with_db.append(db is not None)
        return False

    monkeypatch.setattr(copilot_engine, "is_ai_generation_enabled", _fake_is_ai_generation_enabled, raising=False)
    res_helper = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res_helper.status_code == 200
    assert res_helper.json()["operations_health"]["ai_generation_enabled"] is False
    assert called_with_db == [True]


def test_crm115_dashboard_summary_reflects_latest_csv_batch_immediately_and_ignores_tombstones(
    dashboard_env,
):
    """CRM-136 #4: After CSV batch ingestion, Dashboard Summary immediately reflects latest batch
    timestamp & accepted/quarantined counts with `Cache-Control: no-store`, and ignores tombstone rows.
    """
    client: TestClient = dashboard_env["client"]
    session_factory = dashboard_env["session_factory"]
    admin_headers = dashboard_env["login_headers"]("admin115@songnhat.vn", "Admin115@123")
    now = datetime.now(timezone.utc)
    stale_ts = (now - timedelta(days=10)).isoformat()
    fresh_ts = (now - timedelta(minutes=1)).isoformat()
    tombstone_ts = now.isoformat()

    async def _create_and_seed_stale_batch() -> None:
        async with session_factory() as session:
            await session.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS run_ingestion_batches ("
                    "  id TEXT PRIMARY KEY,"
                    "  batch_id TEXT NOT NULL,"
                    "  source_file TEXT NOT NULL,"
                    "  import_type TEXT NOT NULL,"
                    "  started_at TEXT NOT NULL,"
                    "  finished_at TEXT,"
                    "  total_rows INTEGER NOT NULL DEFAULT 0,"
                    "  accepted_rows INTEGER NOT NULL DEFAULT 0,"
                    "  quarantined_rows INTEGER NOT NULL DEFAULT 0,"
                    "  inserted_rows INTEGER NOT NULL DEFAULT 0,"
                    "  created_at TEXT NOT NULL"
                    ")"
                )
            )
            await session.execute(
                text(
                    "INSERT INTO run_ingestion_batches "
                    "(id, batch_id, source_file, import_type, started_at, finished_at, total_rows, accepted_rows, quarantined_rows, inserted_rows, created_at) "
                    "VALUES ('stale-1', 'BATCH-OLD', 'cases_and_events.csv', 'increment', :ts, :ts, 5, 4, 1, 4, :ts)"
                ),
                {"ts": stale_ts},
            )
            await session.commit()

    asyncio.run(_create_and_seed_stale_batch())

    res_before = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res_before.status_code == 200
    assert res_before.headers.get("cache-control") == "no-store"
    ops_before = res_before.json()["operations_health"]
    assert ops_before["batch_freshness_ok"] is False
    assert ops_before["last_batch_accepted"] == 4
    assert ops_before["last_batch_quarantined"] == 1

    # Simulate a brand-new CSV batch upload committed to run_ingestion_batches
    async def _insert_fresh_csv_batch() -> None:
        async with session_factory() as session:
            await session.execute(
                text(
                    "INSERT INTO run_ingestion_batches "
                    "(id, batch_id, source_file, import_type, started_at, finished_at, total_rows, accepted_rows, quarantined_rows, inserted_rows, created_at) "
                    "VALUES ('fresh-1', 'BATCH-NEW-CSV', 'cases_and_events.csv', 'increment', :ts, :ts, 11, 9, 2, 9, :ts)"
                ),
                {"ts": fresh_ts},
            )
            await session.commit()

    asyncio.run(_insert_fresh_csv_batch())

    res_after = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res_after.status_code == 200
    body_after = res_after.json()
    assert body_after["operations_health"]["batch_freshness_ok"] is True
    assert body_after["operations_health"]["last_batch_accepted"] == 9
    assert body_after["operations_health"]["last_batch_quarantined"] == 2
    assert body_after["kpis"]["new_in_latest_batch"] == 9
    assert body_after["operations_health"]["latest_batch_at"] != ops_before["latest_batch_at"]

    # Recording a tombstone later must not clobber the latest CSV batch metrics
    async def _insert_tombstone_row() -> None:
        async with session_factory() as session:
            await session.execute(
                text(
                    "INSERT INTO run_ingestion_batches "
                    "(id, batch_id, source_file, import_type, started_at, finished_at, total_rows, accepted_rows, quarantined_rows, inserted_rows, created_at) "
                    "VALUES ('tomb-1', 'BATCH-TOMB', 'cases_and_events.csv', 'tombstone', :ts, :ts, 1, 0, 1, 0, :ts)"
                ),
                {"ts": tombstone_ts},
            )
            await session.commit()

    asyncio.run(_insert_tombstone_row())

    res_after_tombstone = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert res_after_tombstone.status_code == 200
    body_tomb = res_after_tombstone.json()
    assert body_tomb["operations_health"]["last_batch_accepted"] == 9
    assert body_tomb["operations_health"]["last_batch_quarantined"] == 2
    assert body_tomb["kpis"]["new_in_latest_batch"] == 9

