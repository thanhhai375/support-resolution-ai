import enum
import uuid
from typing import Any
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    String,
    Text,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    Enum as SQLEnum,
    UniqueConstraint,
    Uuid as UUID,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.main import Base


class UserRole(str, enum.Enum):
    STAFF = "STAFF"
    ENGINEER = "ENGINEER"
    MANAGER = "MANAGER"
    ADMIN = "ADMIN"


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(150), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    role = Column(
        SQLEnum(UserRole, name="userrole", native_enum=True, validate_strings=True),
        nullable=False,
        default=UserRole.STAFF,
        server_default=UserRole.STAFF.value,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __init__(self, **kwargs: Any) -> None:
        if "role" in kwargs and isinstance(kwargs["role"], str):
            kwargs["role"] = kwargs["role"].upper()
        super().__init__(**kwargs)


class RevokedToken(Base):
    """CRM-91 / SEC-04: Bảng lưu trữ SHA-256 hash các JWT token đã bị thu hồi bền vững."""
    __tablename__ = "revoked_tokens"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)


class RevokedEntity(Base):
    """CRM-91 / SEC-04 / OPS-05: Bảng lưu thu hồi quyền bền vững cho user, source và case."""
    __tablename__ = "revoked_entities"
    __table_args__ = (
        UniqueConstraint("target_type", "target_id", name="uq_revoked_entity_target"),
        CheckConstraint("target_type IN ('user', 'source', 'case')", name="chk_revoked_entity_target_type"),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_type = Column(String(20), nullable=False, index=True)
    target_id = Column(String(255), nullable=False, index=True)
    reason = Column(Text, nullable=False, default="Administrative revocation")
    revoked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    cache_cleanup_due_at = Column(DateTime(timezone=True), nullable=False)
    cache_cleaned = Column(Boolean, nullable=False, default=False)
    cache_cleaned_at = Column(DateTime(timezone=True), nullable=True)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(50), unique=True, nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(100), unique=True, nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_number = Column(String(50), unique=True, nullable=False)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    category_id = Column(UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False)
    subject = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    serial_number = Column(String(150), nullable=True)
    firmware_version = Column(String(100), nullable=True)
    is_hazard_escalated = Column(Boolean, nullable=False, default=False)
    hazard_reason = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="OPEN")
    priority = Column(String(30), nullable=False, default="MEDIUM")
    created_by = Column(String(150), nullable=True)
    assigned_to = Column(String(150), nullable=True)
    intended_recipient = Column(String(255), nullable=True)
    internal_notes = Column(Text, nullable=True)
    # CRM-117 / Migration 011 / SUP 06: JSONB trên PostgreSQL 17, JSON trên SQLite (unit test)
    approved_commercial_decision = Column(JSON().with_variant(JSONB(), "postgresql"), default=None, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def title(self) -> str:
        """Alias tương thích ngược cho code/test cũ dùng trường title."""
        return self.subject

    @property
    def authoritative_decision(self) -> Any:
        """Alias SUP 06 cho trường quyết định thương mại/bảo hành đã phê duyệt."""
        return self.approved_commercial_decision

    def __init__(self, **kwargs: Any) -> None:
        if "title" in kwargs and "subject" not in kwargs:
            kwargs["subject"] = kwargs.pop("title")
        if "authoritative_decision" in kwargs and "approved_commercial_decision" not in kwargs:
            kwargs["approved_commercial_decision"] = kwargs.pop("authoritative_decision")
        if "internal_notes" in kwargs and isinstance(kwargs["internal_notes"], (list, tuple)):
            kwargs["internal_notes"] = "\n".join(str(item) for item in kwargs["internal_notes"] if item)
        if "status" in kwargs and isinstance(kwargs["status"], str):
            kwargs["status"] = kwargs["status"].upper()
        if "priority" in kwargs and isinstance(kwargs["priority"], str):
            kwargs["priority"] = kwargs["priority"].upper()
        if "created_by" in kwargs and kwargs["created_by"] is not None:
            kwargs["created_by"] = str(kwargs["created_by"])
        if "assigned_to" in kwargs and kwargs["assigned_to"] is not None:
            kwargs["assigned_to"] = str(kwargs["assigned_to"])
        super().__init__(**kwargs)


class TicketNote(Base):
    __tablename__ = "ticket_notes"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_id = Column(UUID(as_uuid=True), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    author = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    visibility = Column(String(30), nullable=False, default="internal", server_default="internal")
    is_recipient_disclosable = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class KnowledgePassage(Base):
    __tablename__ = "knowledge_passages"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", name="fk_knowledge_product", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_name = Column(String(255), nullable=False)
    document_code = Column(String(100), nullable=True)
    section_name = Column(String(255), nullable=True)
    section_number = Column(String(100), nullable=True)
    page_number = Column(Integer, nullable=False, default=1)
    passage_content = Column(Text, nullable=False)
    is_approved = Column(Boolean, default=False, nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(String(150), nullable=True)
    passage_metadata = Column("metadata", JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def document_title(self) -> str:
        """Alias cho schema / test tương thích ngược."""
        return self.document_name

    @property
    def content_snippet(self) -> str:
        """Alias cho schema / test tương thích ngược."""
        return self.passage_content

    @property
    def section(self) -> str:
        """Alias cho section_name / section_number kết hợp."""
        parts = [p for p in [self.section_number, self.section_name] if p]
        return " - ".join(parts) if parts else (self.section_name or "")

    @property
    def version(self) -> str:
        """Alias lấy version từ metadata."""
        meta = self.passage_metadata if isinstance(self.passage_metadata, dict) else {}
        return str(meta.get("version") or meta.get("doc_version") or "v1.0")

    def __init__(self, **kwargs: Any) -> None:
        if "document_title" in kwargs and "document_name" not in kwargs:
            kwargs["document_name"] = kwargs.pop("document_title")
        if "content_snippet" in kwargs and "passage_content" not in kwargs:
            kwargs["passage_content"] = kwargs.pop("content_snippet")
        if "version" in kwargs:
            v = kwargs.pop("version")
            meta = kwargs.get("passage_metadata") or kwargs.get("metadata") or {}
            if isinstance(meta, dict):
                meta["version"] = v
            kwargs["passage_metadata"] = meta
        if "section" in kwargs and "section_name" not in kwargs:
            kwargs["section_name"] = kwargs.pop("section")
        super().__init__(**kwargs)


class CopilotPackage(Base):
    __tablename__ = "copilot_packages"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_id = Column(UUID(as_uuid=True), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    intent = Column(String(50), nullable=True)
    case_summary = Column(Text, nullable=False)
    missing_facts = Column(JSON, default=list, nullable=False)
    citations = Column(JSON, default=list, nullable=False)
    next_step = Column(Text, nullable=True)
    draft = Column(Text, nullable=True)
    draft_response = Column(Text, nullable=True)
    approval_status = Column(String(20), default="Pending", nullable=False)
    reviewed_by = Column(String(150), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_note = Column(Text, nullable=True)
    # CRM-61: Telemetry, Grounding & Token Budget Hold metadata
    model_version = Column(String(100), nullable=True)
    prompt_version = Column(String(100), nullable=True)
    token_usage = Column(JSON, default=dict, nullable=True)
    latency_ms = Column(Float, nullable=True)
    # CRM-116 / CRM-117 / OPS 02: Tách độ trễ truy xuất vs sinh nội dung & chi phí ước tính
    retrieval_latency_ms = Column(Integer, nullable=True)
    generation_latency_ms = Column(Integer, nullable=True)
    # CRM-118 / Migration 012: NUMERIC(12,2) DEFAULT 0 (nullable) khớp schema.sql
    estimated_cost_vnd = Column(Numeric(12, 2), nullable=True, default=0, server_default="0")
    package_status = Column(String(30), nullable=True, default="COMPLETED")
    hold_reason = Column(Text, nullable=True)
    hold_reason_code = Column(String(100), nullable=True)
    manual_fallback = Column(JSON, default=None, nullable=True)
    procedural_metadata = Column(JSON, default=None, nullable=True)
    grounding_score = Column(Float, nullable=True)
    # CRM-92: Approval binding, 1-business-day expiry, auto-invalidation & 9-state outcome lifecycle
    intended_recipient = Column(String(255), nullable=True)
    approved_text_hash = Column(String(128), nullable=True)
    source_versions = Column(JSON, default=dict, nullable=False)
    policy_version = Column(String(100), nullable=True)
    approval_expires_at = Column(DateTime(timezone=True), nullable=True)
    invalidation_reason = Column(Text, nullable=True)
    outcome_status = Column(String(50), nullable=False, default="draft")
    outcome_evidence = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

class AuditLog(Base):
    """Immutable audit trail for security-sensitive user actions."""
    __tablename__ = "audit_logs"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    action = Column(String(80), nullable=False, index=True)
    resource_type = Column(String(80), nullable=True)
    resource_id = Column(String(150), nullable=True, index=True)
    actor_email = Column(String(255), nullable=True, index=True)
    actor_role = Column(String(80), nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(500), nullable=True)
    status_code = Column(Integer, nullable=False)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DeletionLedger(Base):
    """CRM-63 / SEC-04: Sổ cái thu hồi tài liệu & xóa dữ liệu khách hàng.

    Mỗi yêu cầu thu hồi/xóa được ghi nhận tại đây cùng SLA invalidation ≤ 5 phút.
    Tương thích PostgreSQL (có GENERATED column) và SQLite in-memory (không có
    GENERATED column — sla_deadline_at được tính trong Python).
    """
    __tablename__ = "deletion_ledgers"
    __table_args__ = {"extend_existing": True}

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    entity_type = Column(String(50), nullable=False)   # DOCUMENT | KNOWLEDGE_PASSAGE | CUSTOMER_DATA | TICKET
    entity_id   = Column(String(255), nullable=False)

    action       = Column(String(30), nullable=False)  # WITHDRAW | DELETE_REQUEST | TOMBSTONE
    reason       = Column(Text, nullable=False)

    requested_by  = Column(String(255), nullable=False)
    requested_at  = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # sla_deadline_at: PostgreSQL GENERATED column.  For SQLite (unit test) this
    # column is set by the Python layer before flush so the constraint is met.
    sla_deadline_at = Column(DateTime(timezone=True), nullable=True)

    invalidated_at = Column(DateTime(timezone=True), nullable=True)

    status = Column(String(20), nullable=False, default="PENDING")  # PENDING | COMPLETED | FAILED

    audit_metadata = Column(JSON, nullable=False, default=dict)

    def __init__(self, **kwargs: Any) -> None:
        from datetime import timedelta, timezone as _tz
        from datetime import datetime as _dt
        # Set Python-level defaults so they are visible before flush/commit
        if "status" not in kwargs:
            kwargs["status"] = "PENDING"
        if "audit_metadata" not in kwargs:
            kwargs["audit_metadata"] = {}
        # Pre-compute sla_deadline_at for SQLite compatibility
        if "sla_deadline_at" not in kwargs:
            requested_at = kwargs.get("requested_at") or _dt.now(_tz.utc)
            if isinstance(requested_at, str):
                requested_at = _dt.fromisoformat(requested_at)
            kwargs["sla_deadline_at"] = requested_at + timedelta(minutes=5)
        super().__init__(**kwargs)


class AIUsageMeter(Base):
    """CRM-106 / CRM-116 / OPS 06: Bảng tổng hợp ngân sách call, package, token và chi phí bền vững theo tháng (YYYY-MM)."""
    __tablename__ = "ai_usage_meters"
    __table_args__ = (
        UniqueConstraint("year_month", name="uq_ai_usage_meters_year_month"),
        UniqueConstraint("month_key", name="uq_ai_usage_meters_month_key"),
        CheckConstraint(
            "package_count >= 0 AND call_count >= 0 AND total_calls >= 0 "
            "AND success_calls >= 0 AND failed_calls >= 0 AND retry_calls >= 0 "
            "AND hold_calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0",
            name="chk_ai_usage_meters_non_negative",
        ),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    year_month = Column(String(7), unique=True, nullable=False, index=True)
    month_key = Column(String(7), unique=True, nullable=True, index=True)
    package_count = Column(Integer, nullable=False, default=0, server_default="0")
    packages_count = Column(Integer, nullable=False, default=0, server_default="0")
    call_count = Column(Integer, nullable=False, default=0, server_default="0")
    calls_count = Column(Integer, nullable=False, default=0, server_default="0")
    total_calls = Column(Integer, nullable=False, default=0, server_default="0")
    success_calls = Column(Integer, nullable=False, default=0, server_default="0")
    failed_calls = Column(Integer, nullable=False, default=0, server_default="0")
    retry_calls = Column(Integer, nullable=False, default=0, server_default="0")
    hold_calls = Column(Integer, nullable=False, default=0, server_default="0")
    hold_packages = Column(Integer, nullable=False, default=0, server_default="0")
    input_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    output_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    input_tokens_total = Column(BigInteger, nullable=False, default=0, server_default="0")
    output_tokens_total = Column(BigInteger, nullable=False, default=0, server_default="0")
    estimated_cost_vnd = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    total_cost_vnd = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    monthly_package_cap = Column(Integer, nullable=False, default=800, server_default="800")
    monthly_call_cap = Column(Integer, nullable=False, default=1600, server_default="1600")
    monthly_cost_cap_vnd = Column(Numeric(14, 2), nullable=True)
    extra_status_counts = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __init__(self, **kwargs: Any) -> None:
        if "month_key" in kwargs and "year_month" not in kwargs:
            kwargs["year_month"] = kwargs["month_key"]
        elif "year_month" in kwargs and "month_key" not in kwargs:
            kwargs["month_key"] = kwargs["year_month"]

        if "packages_count" in kwargs and "package_count" not in kwargs:
            kwargs["package_count"] = kwargs["packages_count"]
        elif "package_count" in kwargs and "packages_count" not in kwargs:
            kwargs["packages_count"] = kwargs["package_count"]

        if "calls_count" in kwargs and "call_count" not in kwargs:
            kwargs["call_count"] = kwargs["calls_count"]
        elif "call_count" in kwargs and "calls_count" not in kwargs:
            kwargs["calls_count"] = kwargs["call_count"]

        if "hold_packages" in kwargs and "hold_calls" not in kwargs:
            kwargs["hold_calls"] = kwargs["hold_packages"]
        elif "hold_calls" in kwargs and "hold_packages" not in kwargs:
            kwargs["hold_packages"] = kwargs["hold_calls"]

        if "input_tokens_total" in kwargs and "input_tokens" not in kwargs:
            kwargs["input_tokens"] = min(int(kwargs["input_tokens_total"]), 2147483647)
        elif "input_tokens" in kwargs and "input_tokens_total" not in kwargs:
            kwargs["input_tokens_total"] = int(kwargs["input_tokens"])

        if "output_tokens_total" in kwargs and "output_tokens" not in kwargs:
            kwargs["output_tokens"] = min(int(kwargs["output_tokens_total"]), 2147483647)
        elif "output_tokens" in kwargs and "output_tokens_total" not in kwargs:
            kwargs["output_tokens_total"] = int(kwargs["output_tokens"])

        if "estimated_cost_vnd" in kwargs and "total_cost_vnd" not in kwargs:
            kwargs["total_cost_vnd"] = kwargs["estimated_cost_vnd"]
        elif "total_cost_vnd" in kwargs and "estimated_cost_vnd" not in kwargs:
            kwargs["estimated_cost_vnd"] = kwargs["total_cost_vnd"]

        super().__init__(**kwargs)


class SystemControl(Base):
    """CRM-116 / SEC-08: Bảng công tắc kiểm soát vận hành hệ thống bền vững (AI Kill-Switch)."""
    __tablename__ = "system_controls"
    __table_args__ = {"extend_existing": True}

    control_key = Column(String(64), primary_key=True)
    is_enabled = Column(Boolean, nullable=False, default=True, server_default=true())
    reason = Column(Text, nullable=True)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AIPackageUsageMeter(Base):
    """CRM-106 / OPS 06 / Section 2: Bảng theo dõi số lượt gọi bền vững theo từng package_id / ticket_id."""
    __tablename__ = "ai_package_usage_meters"
    __table_args__ = (
        UniqueConstraint("year_month", "package_key", name="uq_ai_package_usage_month_key"),
        CheckConstraint(
            "call_count >= 0 AND success_calls >= 0 AND failed_calls >= 0 "
            "AND retry_calls >= 0 AND hold_calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0",
            name="chk_ai_package_usage_non_negative",
        ),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    year_month = Column(String(7), nullable=False, index=True)
    package_key = Column(String(150), nullable=False, index=True)
    is_counted_package = Column(Boolean, nullable=False, default=False)
    call_count = Column(Integer, nullable=False, default=0, server_default="0")
    success_calls = Column(Integer, nullable=False, default=0, server_default="0")
    failed_calls = Column(Integer, nullable=False, default=0, server_default="0")
    retry_calls = Column(Integer, nullable=False, default=0, server_default="0")
    hold_calls = Column(Integer, nullable=False, default=0, server_default="0")
    input_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    output_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    estimated_cost_vnd = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    last_status = Column(String(40), nullable=True)
    last_reason_code = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class RunIngestionBatch(Base):
    """CRM-42 / CRM-150 (WP-02): Bảng đối soát từng lô nạp CSV."""
    __tablename__ = "run_ingestion_batches"
    __table_args__ = (
        UniqueConstraint("batch_id", "source_file", name="uq_ingestion_batch"),
        CheckConstraint(
            "import_type IN ('snapshot', 'increment', 'tombstone')",
            name="chk_ingestion_import_type",
        ),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(String(255), nullable=False)
    source_file = Column(String(255), nullable=False)
    import_type = Column(String(20), nullable=False, default="increment", server_default="increment")
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    total_rows = Column(Integer, nullable=False, default=0, server_default="0")
    accepted_rows = Column(Integer, nullable=False, default=0, server_default="0")
    quarantined_rows = Column(Integer, nullable=False, default=0, server_default="0")
    inserted_rows = Column(Integer, nullable=False, default=0, server_default="0")
    reconciliation_ok = Column(Boolean, nullable=False, default=False, server_default=false())
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ImportQuarantine(Base):
    """CRM-42 / CRM-150 (WP-02): Bảng lưu các dòng CSV bị cách ly và tombstone."""
    __tablename__ = "import_quarantine"
    __table_args__ = (
        UniqueConstraint("batch_id", "source_file", "row_index", name="uq_quarantine_entry"),
        CheckConstraint(
            "quarantine_reason IN ("
            "'SCHEMA_VIOLATION', 'MISSING_REQUIRED_FIELD', "
            "'STALE_VERSION', 'DUPLICATE_KEY', "
            "'IDENTITY_CONFLICT', 'INVALID_PROVENANCE', "
            "'TOMBSTONE', 'UNKNOWN'"
            ")",
            name="chk_quarantine_reason",
        ),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(String(255), nullable=False)
    source_file = Column(String(255), nullable=False, index=True)
    import_type = Column(String(20), nullable=False, default="increment", server_default="increment")
    row_index = Column(Integer, nullable=False)
    source_key = Column(String(255), nullable=False, index=True)
    quarantine_reason = Column(String(50), nullable=False, index=True)
    errors = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list)
    raw_row = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=dict)
    quarantined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    tombstone_reason = Column(String(500), nullable=True)
    authorized_by = Column(String(150), nullable=True)
    is_tombstone = Column(Boolean, nullable=False, default=False, server_default=false())


class CaseEvent(Base):
    """CRM-42 / CRM-150 (WP-02): Bảng lưu các sự kiện ca hỗ trợ hợp lệ từ cases_and_events.csv."""
    __tablename__ = "case_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_case_event_id"),
        CheckConstraint("product_code IN ('MOTORS', 'DRIVES')", name="chk_case_event_product"),
        CheckConstraint(
            "access_label IN ('INTERNAL', 'RESTRICTED', 'PUBLIC')",
            name="chk_case_event_access_label",
        ),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id = Column(String(100), nullable=False)
    case_key = Column(String(100), nullable=False, index=True)
    account_key = Column(String(100), nullable=False, index=True)
    product_code = Column(String(50), nullable=False, index=True)
    serial_number = Column(String(150), nullable=True)
    event_author_role = Column(String(50), nullable=False)
    original_text = Column(Text, nullable=False)
    event_time = Column(DateTime(timezone=True), nullable=False)
    is_customer_report = Column(Boolean, nullable=False, default=False, server_default=false())
    batch_id = Column(String(255), nullable=False)
    record_version = Column(Integer, nullable=False, default=1, server_default="1")
    owner = Column(String(150), nullable=False)
    access_label = Column(String(20), nullable=False, default="INTERNAL", server_default="INTERNAL")
    permitted_audience = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CustomerProductLink(Base):
    """CRM-42 / CRM-150 (WP-02): Bảng lưu liên kết khách hàng - thiết bị từ customer_product_links.csv."""
    __tablename__ = "customer_product_links"
    __table_args__ = (
        UniqueConstraint("link_id", name="uq_customer_product_link_id"),
        CheckConstraint("product_code IN ('MOTORS', 'DRIVES')", name="chk_cpl_product"),
        CheckConstraint(
            "link_status IN ('approved', 'pending_review', 'conflicted', 'rejected')",
            name="chk_cpl_link_status",
        ),
        CheckConstraint(
            "access_label IN ('INTERNAL', 'RESTRICTED', 'PUBLIC')",
            name="chk_cpl_access_label",
        ),
        {"extend_existing": True},
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    link_id = Column(String(100), nullable=False)
    account_key = Column(String(100), nullable=True, index=True)
    product_code = Column(String(50), nullable=False)
    serial_number = Column(String(150), nullable=True)
    link_status = Column(String(20), nullable=False, index=True)
    confidence_score = Column(Numeric(4, 3), nullable=False)
    link_source = Column(String(100), nullable=False)
    confirmed_by = Column(String(150), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    conflict_note = Column(Text, nullable=True)
    batch_id = Column(String(255), nullable=False)
    record_version = Column(Integer, nullable=False, default=1, server_default="1")
    owner = Column(String(150), nullable=False)
    access_label = Column(String(20), nullable=False, default="INTERNAL", server_default="INTERNAL")
    permitted_audience = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
