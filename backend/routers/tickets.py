from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from pydantic import AliasChoices, BaseModel, ConfigDict, Field
from sqlalchemy import delete, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import get_current_user as _get_current_user
from app.api.deps import require_role as _require_role

from app.main import get_db

from models import Ticket, Product, Category, UserRole, CopilotPackage, TicketNote

from app.schemas.copilot import CopilotAnalyzeRequest, OutcomeUpdateRequest, SupportPackageOut
from app.repositories import ticket_repository
from app.services.copilot_engine import run_copilot_pipeline

router = APIRouter(prefix="/api/tickets", tags=["Tickets Management"])

# CRM-40 role names map onto the legacy authentication repository vocabulary.
# This keeps the task scoped to the approved router files while auth storage is migrated.
_ROLE_TO_LEGACY = {
    UserRole.STAFF: "support_agent",
    UserRole.ENGINEER: "technical_approver",
    UserRole.MANAGER: "knowledge_steward",
    UserRole.ADMIN: "administrator",
}
_LEGACY_TO_ROLE = {
    legacy_role: crm_role.value
    for crm_role, legacy_role in _ROLE_TO_LEGACY.items()
}


def normalize_role(role: Any) -> str:
    """Chuẩn hóa role cũ/mới về tên role CRM-40 (STAFF/ENGINEER/MANAGER/ADMIN)."""
    raw_role = getattr(role, "value", role)
    if raw_role is None:
        return ""
    raw_role = str(raw_role)
    if raw_role in _LEGACY_TO_ROLE:
        return _LEGACY_TO_ROLE[raw_role]
    # Hỗ trợ cả enum UserRole và chuỗi CRM-40.
    try:
        return UserRole(raw_role).value
    except ValueError:
        return raw_role.upper()


def require_role(*roles):
    """CRM-40 adapter: kiểm tra bằng role legacy, trả current_user với role CRM-40."""
    crm_roles = tuple(normalize_role(role) for role in roles)
    legacy_roles = tuple(
        _ROLE_TO_LEGACY.get(UserRole(role), role)
        for role in crm_roles
    )
    base_checker = _require_role(*legacy_roles)

    def checker(current_user=Depends(_get_current_user)):
        # Chấp nhận role CRM-40 và role legacy từ hệ thống xác thực hiện tại.
        normalized_user = dict(current_user)
        crm_role = normalize_role(normalized_user.get("role"))
        legacy_role = _ROLE_TO_LEGACY.get(
            UserRole(crm_role) if crm_role in {r.value for r in UserRole} else None,
            crm_role,
        )
        normalized_user["role"] = legacy_role

        try:
            authorized_user = base_checker(normalized_user)
            # Quan trọng: không để role legacy lọt ra ngoài dependency.
            result_user = dict(authorized_user or normalized_user)
            result_user["role"] = crm_role
            return result_user
        except HTTPException as exc:
            if exc.status_code == status.HTTP_403_FORBIDDEN:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Insufficient permissions",
                ) from exc
            raise

    return checker


VALID_STATUSES = {"OPEN", "IN_PROGRESS", "PENDING", "RESOLVED", "CLOSED"}
VALID_PRIORITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
PRIORITY_ALIASES = {"URGENT": "CRITICAL"}


class TicketCreateSchema(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    ticket_number: Optional[str] = None
    product_id: Optional[UUID] = None
    product_code: Optional[str] = None
    category_id: Optional[UUID] = None
    category_code: Optional[str] = None
    subject: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    serial_number: Optional[str] = None
    firmware_version: Optional[str] = None
    is_hazard_escalated: bool = False
    hazard_reason: Optional[str] = None
    priority: Optional[str] = "MEDIUM"
    status: Optional[str] = "OPEN"
    created_by: Optional[Any] = None
    assigned_to: Optional[Any] = None
    intended_recipient: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "intended_recipient",
            "intendedRecipient",
            "recipient",
            "customer_email",
            "customerEmail",
        ),
    )
    internal_notes: Optional[Any] = None
    approved_commercial_decision: Optional[dict[str, Any]] = Field(
        default=None,
        validation_alias=AliasChoices("approved_commercial_decision", "authoritative_decision"),
    )


class TicketUpdateSchema(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    subject: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    serial_number: Optional[str] = None
    firmware_version: Optional[str] = None
    is_hazard_escalated: Optional[bool] = None
    hazard_reason: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    product_id: Optional[UUID] = None
    category_id: Optional[UUID] = None
    created_by: Optional[Any] = None
    assigned_to: Optional[Any] = None
    intended_recipient: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "intended_recipient",
            "intendedRecipient",
            "recipient",
            "customer_email",
            "customerEmail",
        ),
    )
    internal_notes: Optional[Any] = None
    approved_commercial_decision: Optional[dict[str, Any]] = Field(
        default=None,
        validation_alias=AliasChoices("approved_commercial_decision", "authoritative_decision"),
    )


class TicketNoteRequest(BaseModel):
    content: str = Field(max_length=4000)
    visibility: str = Field(default="internal")
    is_recipient_disclosable: bool = Field(default=False)


def _serialize_note(note: TicketNote) -> dict:
    return {
        "id": str(note.id),
        "content": note.content,
        "author": note.author,
        "visibility": getattr(note, "visibility", "internal") or "internal",
        "is_recipient_disclosable": bool(getattr(note, "is_recipient_disclosable", False)),
        "createdAt": note.created_at.isoformat(),
    }


@router.get("/{ticket_id}/notes")
async def list_ticket_notes(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    if await db.get(Ticket, ticket_id) is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    notes = await db.execute(select(TicketNote).where(TicketNote.ticket_id == ticket_id).order_by(TicketNote.created_at, TicketNote.id))
    return [_serialize_note(note) for note in notes.scalars()]


@router.post("/{ticket_id}/notes", status_code=201)
async def create_ticket_note(
    ticket_id: UUID,
    payload: TicketNoteRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    if await db.get(Ticket, ticket_id) is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Note content is required")
    vis_norm = (payload.visibility or "internal").strip().lower() or "internal"
    note = TicketNote(
        ticket_id=ticket_id,
        content=content,
        author=current_user["email"],
        visibility=vis_norm,
        is_recipient_disclosable=bool(payload.is_recipient_disclosable and vis_norm != "internal"),
    )
    db.add(note)

    # CRM-92 / REV 07: Automatically invalidate active approved response when a new reply/note arrives.
    inv_reason = "Phê duyệt bị vô hiệu hóa do ticket nhận thêm bình luận/phản hồi mới (REV 07)."
    await ticket_repository.invalidate_ticket_approvals(db, ticket_id, inv_reason)
    from app.api.v1.camunda_workflow import _APPROVAL_CACHE

    if str(ticket_id) in _APPROVAL_CACHE and _APPROVAL_CACHE[str(ticket_id)].get("approval_status") == "APPROVED":
        _APPROVAL_CACHE[str(ticket_id)]["invalidation_reason"] = inv_reason

    await db.commit()
    await db.refresh(note)
    return _serialize_note(note)


def _normalize_status(value: Optional[str], default: str = "OPEN") -> str:
    if not value:
        return default
    upper_val = value.strip().upper()
    if upper_val not in VALID_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid status '{value}'. Allowed: {sorted(VALID_STATUSES)}",
        )
    return upper_val


def _normalize_priority(value: Optional[str], default: str = "MEDIUM") -> str:
    if not value:
        return default
    upper_val = value.strip().upper()
    upper_val = PRIORITY_ALIASES.get(upper_val, upper_val)
    if upper_val not in VALID_PRIORITIES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid priority '{value}'. Allowed: {sorted(VALID_PRIORITIES)}",
        )
    return upper_val


def _validate_hazard(is_hazard: bool, reason: Optional[str]) -> tuple[bool, Optional[str]]:
    """Đảm bảo thỏa mãn ràng buộc chk_ticket_hazard_reason của PostgreSQL."""
    if is_hazard:
        clean_reason = (reason or "").strip()
        if not clean_reason:
            raise HTTPException(
                status_code=422,
                detail="hazard_reason is required when is_hazard_escalated is True",
            )
        return True, clean_reason
    return False, reason


def _serialize_ticket(ticket: Ticket) -> dict[str, Any]:
    return {
        "id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "product_id": str(ticket.product_id) if ticket.product_id else None,
        "category_id": str(ticket.category_id) if ticket.category_id else None,
        "subject": ticket.subject,
        "title": ticket.subject,
        "description": ticket.description,
        "serial_number": ticket.serial_number,
        "firmware_version": ticket.firmware_version,
        "is_hazard_escalated": ticket.is_hazard_escalated,
        "hazard_reason": ticket.hazard_reason,
        "status": ticket.status,
        "priority": ticket.priority,
        "created_by": ticket.created_by,
        "assigned_to": ticket.assigned_to,
        "intended_recipient": getattr(ticket, "intended_recipient", None),
        "internal_notes": getattr(ticket, "internal_notes", None),
        "approved_commercial_decision": getattr(ticket, "approved_commercial_decision", None),
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
    }


async def _resolve_product_and_category(
    db: AsyncSession,
    product_id: Optional[UUID] = None,
    product_code: Optional[str] = None,
    category_id: Optional[UUID] = None,
    category_code: Optional[str] = None,
) -> tuple[UUID, UUID]:
    """Lấy product_id & category_id hợp lệ từ bảng products/categories."""
    product = None
    if product_id:
        res = await db.execute(select(Product).where(Product.id == product_id))
        product = res.scalars().first()
    if not product and product_code:
        res = await db.execute(select(Product).where(Product.code == product_code.upper()))
        product = res.scalars().first()
    if not product:
        res = await db.execute(select(Product).order_by(Product.code.asc()))
        product = res.scalars().first()
    if not product:
        product = Product(
            code="MOTORS",
            name="Động cơ (Motors)",
            description="Quản lý thông tin và yêu cầu hỗ trợ kỹ thuật liên quan đến động cơ.",
        )
        db.add(product)
        await db.flush()

    category = None
    if category_id:
        res = await db.execute(select(Category).where(Category.id == category_id))
        category = res.scalars().first()
    if not category and category_code:
        res = await db.execute(select(Category).where(Category.code == category_code.upper()))
        category = res.scalars().first()
    if not category:
        res = await db.execute(select(Category).order_by(Category.code.asc()))
        category = res.scalars().first()
    if not category:
        category = Category(
            code="DOCUMENT_REQUEST",
            name="Yêu cầu tài liệu",
            description="Các yêu cầu cung cấp tài liệu và hướng dẫn kỹ thuật.",
        )
        db.add(category)
        await db.flush()

    return product.id, category.id


async def _resolve_active_duty_engineer(db: AsyncSession) -> str:
    """Resolve an active, non-revoked duty engineer (`technical_approver` / `ENGINEER`) for DEMO-05."""
    from app.repositories import revocation_repository, user_repository
    from models import User

    def _is_revoked_safe(email: str) -> bool:
        try:
            return revocation_repository.is_user_revoked(email)
        except Exception:
            return False

    active_emails: list[str] = []
    if db is not None and hasattr(db, "execute"):
        try:
            rows = (
                await db.execute(
                    select(User)
                    .where(User.role == UserRole.ENGINEER, User.is_active.is_(True))
                    .order_by(User.email.asc())
                )
            ).scalars().all()
            for u in rows:
                em = (u.email or "").strip().lower()
                if em and not _is_revoked_safe(em):
                    active_emails.append(em)
        except Exception:
            pass

    for u in user_repository.list_users():
        role_norm = normalize_role(u.get("role"))
        em = str(u.get("email") or "").strip().lower()
        if role_norm == "ENGINEER" and em and em not in active_emails and not _is_revoked_safe(em):
            active_emails.append(em)

    if "engineer@example.com" in active_emails:
        return "engineer@example.com"
    if active_emails:
        return active_emails[0]
    return "engineer@example.com"


# 1. POST /api/tickets: Tạo ticket mới (STAFF trở lên)
@router.post("", status_code=201)
async def create_ticket(
    payload: TicketCreateSchema,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    if payload.approved_commercial_decision is not None and normalize_role(
        current_user.get("role")
    ) not in {"MANAGER", "ADMIN"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only MANAGER or ADMIN may set approved_commercial_decision (SUP 06)",
        )

    resolved_subject = (payload.subject or payload.title or "").strip()
    if not resolved_subject:
        raise HTTPException(status_code=422, detail="Field 'subject' or 'title' is required")

    raw_priority = (payload.priority or "").strip().upper()
    resolved_status = _normalize_status(payload.status, "OPEN")
    resolved_priority = _normalize_priority(payload.priority, "MEDIUM")

    is_hazard_input = payload.is_hazard_escalated or (raw_priority == "URGENT")
    hazard_reason_input = payload.hazard_reason
    if is_hazard_input and not (hazard_reason_input or "").strip() and raw_priority == "URGENT":
        hazard_reason_input = (payload.description or resolved_subject or "Urgent safety hazard escalated").strip()

    is_hazard, hazard_reason = _validate_hazard(
        is_hazard_input, hazard_reason_input
    )

    raw_ticket_number = (payload.ticket_number or "").strip()
    resolved_ticket_number = (
        raw_ticket_number
        if raw_ticket_number and raw_ticket_number.lower() != "string"
        else f"TK-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    )

    valid_product_id, valid_category_id = await _resolve_product_and_category(
        db=db,
        product_id=payload.product_id,
        product_code=payload.product_code,
        category_id=payload.category_id,
        category_code=payload.category_code,
    )

    new_ticket = Ticket(
        ticket_number=resolved_ticket_number,
        product_id=valid_product_id,
        category_id=valid_category_id,
        subject=resolved_subject,
        description=payload.description,
        serial_number=payload.serial_number,
        firmware_version=payload.firmware_version,
        is_hazard_escalated=is_hazard,
        hazard_reason=hazard_reason,
        status=resolved_status,
        priority=resolved_priority,
        created_by=str(payload.created_by) if payload.created_by is not None else current_user["email"],
        assigned_to=str(payload.assigned_to) if payload.assigned_to is not None else None,
        intended_recipient=payload.intended_recipient.strip() if payload.intended_recipient else None,
        internal_notes=payload.internal_notes,
        approved_commercial_decision=payload.approved_commercial_decision,
    )

    db.add(new_ticket)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Ticket number '{resolved_ticket_number}' already exists",
        )
    await db.refresh(new_ticket)

    serialized = _serialize_ticket(new_ticket)
    return {
        **serialized,
        "message": "Ticket created successfully",
        "data": serialized,
    }


# 2. GET /api/tickets: Lấy danh sách ticket (STAFF trở lên)
@router.get("", status_code=200)
async def get_tickets(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1, le=100),
    product_id: Optional[UUID] = None,
    category_id: Optional[UUID] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    is_hazard_escalated: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    query = select(Ticket)
    if product_id:
        query = query.where(Ticket.product_id == product_id)
    if category_id:
        query = query.where(Ticket.category_id == category_id)
    if status:
        query = query.where(Ticket.status == _normalize_status(status))
    if priority:
        query = query.where(Ticket.priority == _normalize_priority(priority))
    if is_hazard_escalated is not None:
        query = query.where(Ticket.is_hazard_escalated == is_hazard_escalated)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    query = query.order_by(Ticket.created_at.desc(), Ticket.id.desc()).offset(page * size).limit(size)
    result = await db.execute(query)
    tickets = result.scalars().all()
    items = [_serialize_ticket(t) for t in tickets]

    return {
        "page": page,
        "size": size,
        "total": total,
        "items": items,
    }


# 3. GET /api/tickets/{ticket_id}: Lấy chi tiết ticket (STAFF trở lên)
@router.get("/options", status_code=200)
async def get_ticket_options(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    # Ensure a fresh installation has the same defaults as ticket creation.
    await _resolve_product_and_category(db)
    await db.commit()
    products = (await db.execute(select(Product).order_by(Product.name))).scalars()
    categories = (await db.execute(select(Category).order_by(Category.name))).scalars()
    return {
        "products": [{"id": str(item.id), "name": item.name} for item in products],
        "categories": [{"id": str(item.id), "name": item.name} for item in categories],
    }


@router.get("/{ticket_id}", status_code=200)
async def get_ticket_detail(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    result = await db.execute(select(Ticket).where(Ticket.id == ticket_id))
    ticket = result.scalars().first()

    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    return _serialize_ticket(ticket)


# 4. PUT & PATCH /api/tickets/{ticket_id}: Cập nhật ticket (STAFF trở lên)
@router.put("/{ticket_id}", status_code=200)
@router.patch("/{ticket_id}", status_code=200)
async def update_ticket(
    ticket_id: UUID,
    payload: TicketUpdateSchema,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    result = await db.execute(select(Ticket).where(Ticket.id == ticket_id))
    ticket = result.scalars().first()

    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    if payload.approved_commercial_decision is not None and normalize_role(
        current_user.get("role")
    ) not in {"MANAGER", "ADMIN"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only MANAGER or ADMIN may set approved_commercial_decision (SUP 06)",
        )

    old_recipient = ticket_repository.resolve_ticket_recipient(ticket)
    old_hazard = bool(ticket.is_hazard_escalated)
    old_device_or_content = (
        ticket.subject,
        ticket.description,
        ticket.serial_number,
        ticket.firmware_version,
        ticket.product_id,
    )

    new_subject = payload.subject or payload.title
    if new_subject is not None:
        clean_subject = new_subject.strip()
        if not clean_subject:
            raise HTTPException(status_code=422, detail="Subject cannot be empty")
        ticket.subject = clean_subject

    if payload.description is not None:
        ticket.description = payload.description
    if payload.serial_number is not None:
        ticket.serial_number = payload.serial_number
    if payload.firmware_version is not None:
        ticket.firmware_version = payload.firmware_version
    if payload.priority is not None:
        ticket.priority = _normalize_priority(payload.priority)
    if payload.status is not None:
        ticket.status = _normalize_status(payload.status)
    if payload.created_by is not None:
        ticket.created_by = str(payload.created_by)
    if payload.assigned_to is not None:
        ticket.assigned_to = str(payload.assigned_to)
    if payload.intended_recipient is not None:
        ticket.intended_recipient = payload.intended_recipient.strip() or None
    if payload.internal_notes is not None:
        if isinstance(payload.internal_notes, (list, tuple)):
            ticket.internal_notes = "\n".join(str(item) for item in payload.internal_notes if item)
        else:
            ticket.internal_notes = str(payload.internal_notes)
    if payload.approved_commercial_decision is not None:
        ticket.approved_commercial_decision = payload.approved_commercial_decision

    if payload.is_hazard_escalated is not None or payload.hazard_reason is not None:
        target_hazard = (
            payload.is_hazard_escalated
            if payload.is_hazard_escalated is not None
            else ticket.is_hazard_escalated
        )
        target_reason = (
            payload.hazard_reason
            if payload.hazard_reason is not None
            else ticket.hazard_reason
        )
        is_hazard, hazard_reason = _validate_hazard(target_hazard, target_reason)
        ticket.is_hazard_escalated = is_hazard
        ticket.hazard_reason = hazard_reason

    if payload.product_id is not None or payload.category_id is not None:
        valid_prod, valid_cat = await _resolve_product_and_category(
            db=db,
            product_id=payload.product_id or ticket.product_id,
            category_id=payload.category_id or ticket.category_id,
        )
        ticket.product_id = valid_prod
        ticket.category_id = valid_cat

    now_dt = datetime.now(timezone.utc)
    emergency_meta: Optional[dict[str, Any]] = None

    # CRM-147 / DEMO-05 & REV 07: Manual emergency hazard escalation routing, duty engineer assignment & package sync
    if ticket.is_hazard_escalated and (
        payload.is_hazard_escalated is True or not old_hazard or not (ticket.assigned_to or "").strip()
    ):
        if not (ticket.assigned_to or "").strip():
            ticket.assigned_to = await _resolve_active_duty_engineer(db)

        from app.api.v1.camunda_workflow import _APPROVAL_CACHE, cache_copilot_package
        from app.camunda.worker import start_ticket_triage_process
        from app.services.copilot_engine import build_manual_fallback

        desc_for_proc = (
            f"{ticket.subject}\n{ticket.description}".strip()
            if ticket.description
            else ticket.subject
        )
        proc = await start_ticket_triage_process(
            ticket_id=str(ticket.id),
            ticket_description=desc_for_proc,
            intent="TECHNICAL_ESCALATION",
            is_hazard_escalated=True,
        )
        worker_out = (proc.get("worker_result") or {}) if isinstance(proc, dict) else {}
        emergency_meta = {
            "is_hazard_escalated": True,
            "process_instance_id": (
                proc.get("process_instance_id")
                if isinstance(proc, dict) and proc.get("process_instance_id")
                else f"local-hazard-{ticket.id}"
            ),
            "process_status": (proc.get("status") if isinstance(proc, dict) else None) or "ESCALATED_HAZARD",
            "triage_queue": worker_out.get("triage_queue") or "EMERGENCY_SAFETY_ESCALATION",
            "service_task_id": (proc.get("service_task_id") if isinstance(proc, dict) else None)
            or "Task_HazardEscalation",
            "handoff_target": "Kỹ sư an toàn trực ca",
            "handoff_contact": ticket.assigned_to,
            "requires_technical_approver": True,
            "restart_guidance": "BLOCKED",
            "routed_at": (proc.get("started_at") if isinstance(proc, dict) else None) or now_dt.isoformat(),
        }

        latest_pkg = await ticket_repository.get_latest_package_for_ticket(db, ticket.id)
        if latest_pkg is not None:
            proc_meta = (
                dict(latest_pkg.procedural_metadata)
                if isinstance(latest_pkg.procedural_metadata, dict)
                else {}
            )
            proc_meta["emergency_escalation"] = emergency_meta
            latest_pkg.procedural_metadata = proc_meta
            latest_pkg.updated_at = now_dt
        else:
            hazard_summary = f"Chuyển cấp an toàn khẩn cấp: {ticket.hazard_reason or ticket.subject}"
            latest_pkg = CopilotPackage(
                ticket_id=ticket.id,
                intent="TECHNICAL_ESCALATION",
                case_summary=hazard_summary,
                missing_facts=[],
                citations=[],
                next_step=(
                    f"Đã chuyển cấp khẩn cho {ticket.assigned_to} ({emergency_meta['triage_queue']}). "
                    "Ngắt nguồn an toàn và không hướng dẫn tự khởi động lại."
                ),
                draft="",
                draft_response="",
                approval_status="PENDING",
                package_status="HOLD",
                hold_reason=hazard_summary,
                hold_reason_code="SAFETY_HAZARD_DETECTED",
                manual_fallback=build_manual_fallback(desc_for_proc),
                procedural_metadata={"emergency_escalation": emergency_meta},
                outcome_status="draft",
            )
            db.add(latest_pkg)
            await db.flush()

        cache_key = str(ticket.id)
        if cache_key not in _APPROVAL_CACHE:
            cache_copilot_package(
                cache_key,
                {
                    "ticket_id": cache_key,
                    "intent": latest_pkg.intent or "TECHNICAL_ESCALATION",
                    "internal_summary": latest_pkg.case_summary,
                    "draft": latest_pkg.draft_response or latest_pkg.draft or "",
                    "draft_response": latest_pkg.draft_response or latest_pkg.draft or "",
                    "citations": list(latest_pkg.citations or []),
                    "missing_facts": list(latest_pkg.missing_facts or []),
                    "next_step": latest_pkg.next_step,
                    "status": str(latest_pkg.package_status or "HOLD").upper(),
                    "hold_reason": latest_pkg.hold_reason,
                    "hold_reason_code": latest_pkg.hold_reason_code,
                    "manual_fallback": latest_pkg.manual_fallback,
                    "procedural_metadata": dict(latest_pkg.procedural_metadata or {}),
                    "is_hazard_escalated": True,
                },
            )
        cached_entry = _APPROVAL_CACHE[cache_key]
        cached_meta = (
            dict(cached_entry.get("procedural_metadata"))
            if isinstance(cached_entry.get("procedural_metadata"), dict)
            else {}
        )
        cached_meta["emergency_escalation"] = emergency_meta
        cached_entry["is_hazard_escalated"] = True
        cached_entry["procedural_metadata"] = cached_meta
        cached_entry["whitelist_verification"] = cached_meta
        cached_entry["emergency_escalation"] = emergency_meta
        cached_entry["is_approval_valid"] = False
        cached_entry["can_export"] = False

    new_recipient = ticket_repository.resolve_ticket_recipient(ticket)
    new_device_or_content = (
        ticket.subject,
        ticket.description,
        ticket.serial_number,
        ticket.firmware_version,
        ticket.product_id,
    )

    # CRM-92 / CRM-147 / REV 07: Auto-invalidate active approval when hazard-escalated, recipient, device, or symptom changes.
    inv_reason: Optional[str] = None
    if ticket.is_hazard_escalated and (payload.is_hazard_escalated is True or not old_hazard):
        inv_reason = (
            f"Phê duyệt bị vô hiệu hóa do ticket chuyển cấp an toàn khẩn cấp: "
            f"{ticket.hazard_reason or 'Safety hazard escalated'} (REV 07)."
        )
    elif new_recipient != old_recipient:
        inv_reason = (
            f"Phê duyệt bị vô hiệu hóa do thay đổi người nhận ticket "
            f"('{old_recipient}' -> '{new_recipient}') (REV 07)."
        )
    elif new_device_or_content != old_device_or_content:
        inv_reason = (
            "Phê duyệt bị vô hiệu hóa do thay đổi thông tin thiết bị hoặc nội dung sự cố trên ticket (REV 07)."
        )

    if inv_reason:
        await ticket_repository.invalidate_ticket_approvals(db, ticket_id, inv_reason)
        from app.api.v1.camunda_workflow import _APPROVAL_CACHE

        if str(ticket_id) in _APPROVAL_CACHE and (
            _APPROVAL_CACHE[str(ticket_id)].get("approval_status") == "APPROVED"
            or ticket.is_hazard_escalated
        ):
            _APPROVAL_CACHE[str(ticket_id)]["invalidation_reason"] = inv_reason

    ticket.updated_at = now_dt
    await db.commit()
    await db.refresh(ticket)

    serialized = _serialize_ticket(ticket)
    if emergency_meta is not None:
        serialized["emergency_escalation"] = emergency_meta
        serialized["process_instance_id"] = emergency_meta["process_instance_id"]
    return {
        **serialized,
        "message": "Ticket updated successfully",
        "data": serialized,
    }


# 5. PATCH /api/tickets/{ticket_id}/approve hoặc /copilot/approve: Chỉ ENGINEER (REV 02: đồng bộ quyền xuất PDF)
@router.patch("/{ticket_id}/approve", status_code=200)
@router.patch("/{ticket_id}/copilot/approve", status_code=200)
async def approve_ticket_response(
    ticket_id: str,
    payload: Optional[dict[str, Any]] = Body(default=None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.ENGINEER)),
):
    from app.api.v1.camunda_workflow import (
        _APPROVAL_CACHE,
        _public_text,
        _review,
        enforce_no_unresolved_placeholders,
    )
    from app.camunda.worker import ProcessAlreadyReviewedError, complete_human_approval, get_process_status
    from app.schemas.copilot import OutcomeStatusEnum
    from app.services.copilot_engine import strip_internal_citation_tags
    from app.services.procedural_whitelist import enforce_whitelist_approval_integrity

    approver_val = None
    edited_draft = None
    recipient_val = None
    policy_val = None
    if payload:
        approver_val = (
            payload.get("approved_by")
            or payload.get("approvedBy")
            or payload.get("approver_id")
            or payload.get("approverId")
        )
        for draft_key in (
            "draft",
            "edited_draft",
            "editedDraft",
            "approved_text",
            "approvedText",
            "draft_response",
            "draftResponse",
        ):
            if draft_key in payload and payload[draft_key] is not None:
                edited_draft = str(payload[draft_key])
                break
        recipient_val = (
            payload.get("intended_recipient")
            or payload.get("intendedRecipient")
            or payload.get("recipient")
            or payload.get("customer_email")
            or payload.get("customerEmail")
        )
        policy_val = payload.get("policy_version") or payload.get("policyVersion")
    approver_str = str(approver_val) if approver_val else current_user["email"]

    parsed_uuid: Optional[UUID] = None
    try:
        parsed_uuid = UUID(str(ticket_id))
    except ValueError:
        parsed_uuid = None

    ticket = None
    if db is not None:
        if parsed_uuid is not None:
            result = await db.execute(select(Ticket).where(Ticket.id == parsed_uuid))
            ticket = result.scalars().first()
        if ticket is None:
            result = await db.execute(select(Ticket).where(Ticket.ticket_number == str(ticket_id)))
            ticket = result.scalars().first()

    if ticket is None:
        # Fallback for non-DB / string business keys routed via alias
        if str(ticket_id) in _APPROVAL_CACHE:
            return await _review(
                str(ticket_id),
                approved=True,
                reviewer=approver_str,
                reason=None,
                draft=edited_draft,
                intended_recipient=str(recipient_val) if recipient_val else None,
                policy_version=str(policy_val) if policy_val else None,
                db=db,
            )
        raise HTTPException(status_code=404, detail="Ticket not found")

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    if bool(getattr(ticket, "is_hazard_escalated", False)):
        raise HTTPException(
            status_code=409,
            detail="Ticket is hazard-escalated and cannot be approved for customer export",
        )
    pkg_res = await db.execute(
        select(CopilotPackage)
        .where(CopilotPackage.ticket_id == ticket.id)
        .order_by(CopilotPackage.updated_at.desc(), CopilotPackage.created_at.desc())
    )
    pkg = pkg_res.scalars().first()
    if pkg is not None and pkg.package_status == "HOLD":
        raise HTTPException(status_code=409, detail="Copilot package is on hold")
    if pkg is not None:
        existing_draft_text = pkg.draft_response or pkg.draft or ""
        final_draft_text = edited_draft if edited_draft is not None else existing_draft_text
        enforce_whitelist_approval_integrity(
            final_draft=final_draft_text,
            procedural_metadata=getattr(pkg, "procedural_metadata", None),
            existing_draft=existing_draft_text,
        )
        if final_draft_text:
            enforce_no_unresolved_placeholders(final_draft_text, stage="approve")

    was_invalidated_or_expired = False
    if pkg is not None:
        exp_flag, _ = ticket_repository.is_approval_expired(
            getattr(pkg, "approval_expires_at", None),
            getattr(pkg, "reviewed_at", None),
            now=now_dt,
        )
        was_invalidated_or_expired = bool(getattr(pkg, "invalidation_reason", None) or exp_flag)

    try:
        proc = await complete_human_approval(
            str(ticket.id),
            approved=True,
            reviewer=approver_str,
            approved_at=now_iso,
        )
    except ProcessAlreadyReviewedError as exc:
        if not was_invalidated_or_expired:
            raise HTTPException(status_code=409, detail=str(exc))
        proc = await get_process_status(str(ticket.id))

    if recipient_val and not getattr(ticket, "intended_recipient", None):
        ticket.intended_recipient = str(recipient_val).strip()

    # CRM-147 / REV 05: Approval is strictly separated from ticket resolution (do NOT auto-set RESOLVED).
    ticket.assigned_to = approver_str
    ticket.updated_at = now_dt

    expires_dt = ticket_repository.compute_approval_expiry(now_dt)
    locked_recipient = (
        str(recipient_val).strip()
        if recipient_val
        else (ticket_repository.resolve_ticket_recipient(ticket) or str(ticket.id))
    )
    locked_policy = str(policy_val).strip() if policy_val else ticket_repository.get_current_policy_version()
    locked_hash: Optional[str] = None
    locked_sources: dict[str, str] = {}
    synced_citations: list[dict[str, Any]] = []

    if pkg is not None:
        pkg.approval_status = "APPROVED"
        pkg.reviewed_by = approver_str
        pkg.reviewed_at = now_dt
        pkg.review_note = None
        if edited_draft is not None:
            clean_edited = strip_internal_citation_tags(edited_draft)
            pkg.draft = clean_edited
            pkg.draft_response = clean_edited
        else:
            clean_existing = strip_internal_citation_tags(pkg.draft_response or pkg.draft or "")
            pkg.draft = clean_existing
            pkg.draft_response = clean_existing

        customer_text = _public_text(pkg.draft_response or pkg.draft or "")
        locked_hash = ticket_repository.compute_text_sha256(customer_text)
        synced_citations, locked_sources = await ticket_repository.sync_citations_and_source_versions(
            db, pkg.citations
        )
        pkg.citations = synced_citations
        pkg.intended_recipient = locked_recipient
        pkg.approved_text_hash = locked_hash
        pkg.source_versions = locked_sources
        pkg.policy_version = locked_policy
        pkg.approval_expires_at = expires_dt
        pkg.invalidation_reason = None
        pkg.outcome_status = OutcomeStatusEnum.APPROVED.value
        pkg.outcome_evidence = ticket_repository.build_outcome_transition_evidence(
            pkg.outcome_evidence,
            new_status=OutcomeStatusEnum.APPROVED.value,
            actor=approver_str,
            timestamp=now_iso,
        )

    key = str(ticket.id)
    if key in _APPROVAL_CACHE:
        _APPROVAL_CACHE[key]["approval_status"] = "APPROVED"
        _APPROVAL_CACHE[key]["approved_by"] = approver_str
        _APPROVAL_CACHE[key]["approved_at"] = now_iso
        _APPROVAL_CACHE[key]["rejection_reason"] = None
        _APPROVAL_CACHE[key]["intended_recipient"] = locked_recipient
        _APPROVAL_CACHE[key]["approved_text_hash"] = locked_hash
        _APPROVAL_CACHE[key]["citations"] = list(synced_citations) if synced_citations else _APPROVAL_CACHE[key].get("citations", [])
        _APPROVAL_CACHE[key]["source_versions"] = locked_sources
        _APPROVAL_CACHE[key]["policy_version"] = locked_policy
        _APPROVAL_CACHE[key]["approval_expires_at"] = expires_dt.isoformat()
        _APPROVAL_CACHE[key]["invalidation_reason"] = None
        _APPROVAL_CACHE[key]["outcome_status"] = OutcomeStatusEnum.APPROVED.value
        if edited_draft:
            clean_cached_draft = strip_internal_citation_tags(edited_draft)
            _APPROVAL_CACHE[key]["draft"] = clean_cached_draft
            _APPROVAL_CACHE[key]["draft_response"] = clean_cached_draft

    await db.commit()
    await db.refresh(ticket)

    serialized = _serialize_ticket(ticket)
    return {
        **serialized,
        "approval_status": "APPROVED",
        "approved_by": approver_str,
        "approved_at": now_iso,
        "rejection_reason": None,
        "intended_recipient": locked_recipient,
        "approved_text_hash": locked_hash,
        "citations": synced_citations,
        "source_versions": locked_sources,
        "policy_version": locked_policy,
        "approval_expires_at": expires_dt.isoformat(),
        "invalidation_reason": None,
        "outcome_status": OutcomeStatusEnum.APPROVED.value,
        "persisted": pkg is not None,
        "process_status": proc["status"] if proc else None,
        "process_instance_id": proc.get("process_instance_id") if proc else None,
        "message": "Ticket response approved successfully.",
        "data": serialized,
    }


# 5b. Alias GET /api/tickets/{ticket_id}/copilot & /copilot/approval (CRM-58)
@router.get("/{ticket_id}/copilot", status_code=200)
@router.get("/{ticket_id}/copilot/approval", status_code=200)
async def get_ticket_copilot_approval_alias(
    ticket_id: str,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    from app.api.v1.camunda_workflow import get_approval_state

    response.headers["Cache-Control"] = "no-store"
    return await get_approval_state(str(ticket_id), db=db, current_user=current_user)


# 5c. Alias PATCH /api/tickets/{ticket_id}/copilot/reject (CRM-58: Chỉ ENGINEER, MANAGER)
@router.patch("/{ticket_id}/copilot/reject", status_code=200)
async def reject_ticket_copilot_alias(
    ticket_id: str,
    payload: dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.ENGINEER, UserRole.MANAGER)),
):
    from pydantic import ValidationError
    from app.api.v1.camunda_workflow import RejectRequest, _review

    try:
        parsed = RejectRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors())

    reviewer = parsed.rejected_by or current_user["email"]
    return await _review(
        str(ticket_id),
        approved=False,
        reviewer=reviewer,
        reason=parsed.rejection_reason,
        draft=parsed.draft,
        db=db,
    )


# 5d. Alias GET /api/tickets/{ticket_id}/copilot/export (CRM-58 + CRM-59 + CRM-92)
@router.get("/{ticket_id}/copilot/export", status_code=200)
async def export_ticket_copilot_pdf_alias(
    ticket_id: str,
    intended_recipient: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.ADMIN)),
):
    from app.api.v1.camunda_workflow import export_approved_response

    return await export_approved_response(
        ticket_id=str(ticket_id),
        intended_recipient=intended_recipient,
        db=db,
        current_user=current_user,
    )


# 5e. Alias GET & PATCH /api/tickets/{ticket_id}/copilot/outcome (CRM-92 / REV 05)
@router.get("/{ticket_id}/copilot/outcome", status_code=200)
async def get_ticket_copilot_outcome_alias(
    ticket_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    from app.api.v1.camunda_workflow import get_copilot_outcome

    return await get_copilot_outcome(ticket_id=str(ticket_id), db=db, current_user=current_user)


@router.patch("/{ticket_id}/copilot/outcome", status_code=200)
async def update_ticket_copilot_outcome_alias(
    ticket_id: str,
    payload: OutcomeUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    from app.api.v1.camunda_workflow import update_copilot_outcome

    return await update_copilot_outcome(
        ticket_id=str(ticket_id),
        payload=payload,
        db=db,
        current_user=current_user,
    )


# 6. DELETE /api/tickets/{ticket_id}: Xóa ticket (Chỉ MANAGER, ADMIN)
@router.delete("/{ticket_id}", status_code=204)
async def delete_ticket(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.MANAGER, UserRole.ADMIN)),
):
    result = await db.execute(select(Ticket).where(Ticket.id == ticket_id))
    ticket = result.scalars().first()

    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    await db.execute(delete(TicketNote).where(TicketNote.ticket_id == ticket_id))
    await db.delete(ticket)
    await db.commit()
    return Response(status_code=204)


# 7. POST /api/tickets/{ticket_id}/copilot/generate: Sinh Support Package cho ticket (STAFF trở lên)
@router.post("/{ticket_id}/copilot/generate", response_model=SupportPackageOut)
async def generate_ticket_copilot_package(
    ticket_id: UUID,
    payload: Optional[CopilotAnalyzeRequest] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role(UserRole.STAFF, UserRole.ENGINEER, UserRole.MANAGER, UserRole.ADMIN)),
):
    """Sinh Support Package hoàn chỉnh cho ticket (SUP-01 - SUP-08, SEC-04)."""
    from app.repositories import revocation_repository
    from app.services import auth_service
    from models import KnowledgePassage

    ticket = await db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    raw_role = str(current_user.get("role") or "").strip()
    normalized_caller = dict(current_user)
    normalized_caller["role"] = auth_service.DB_TO_AUTH_ROLE.get(raw_role.upper(), raw_role.lower())

    candidate_case_ids = [
        cid
        for cid in dict.fromkeys(
            [
                str(ticket_id),
                str(getattr(ticket, "id", "") or ""),
                str(getattr(ticket, "ticket_number", "") or ""),
            ]
        )
        if cid
    ]
    try:
        revoked_case_id = next(
            (cid for cid in candidate_case_ids if revocation_repository.is_case_revoked(cid)),
            None,
        )
        allowed_cases = normalized_caller.get("allowed_cases")
        if revoked_case_id is not None:
            effective_case_id = revoked_case_id
        elif allowed_cases is not None:
            effective_case_id = next(
                (cid for cid in candidate_case_ids if cid in allowed_cases),
                candidate_case_ids[0],
            )
        else:
            effective_case_id = str(getattr(ticket, "ticket_number", None) or ticket.id)

        effective_account_id = getattr(ticket, "account_id", None) or getattr(ticket, "account_key", None)
        auth_service.verify_retrieval_access(
            normalized_caller,
            case_id=effective_case_id,
            account_id=effective_account_id,
        )
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    if str(ticket.status).upper() in {"RESOLVED", "CLOSED", "AI_SOLVED"}:
        raise HTTPException(status_code=409, detail="Ticket has already been resolved")
    latest_reviewed = (
        await db.execute(
            select(CopilotPackage)
            .where(
                CopilotPackage.ticket_id == ticket_id,
                func.lower(CopilotPackage.approval_status).in_(("approved", "rejected")),
            )
            .order_by(CopilotPackage.updated_at.desc(), CopilotPackage.created_at.desc())
            .limit(1)
        )
    ).scalars().first()
    if latest_reviewed is not None:
        exp_flag, _ = ticket_repository.is_approval_expired(
            getattr(latest_reviewed, "approval_expires_at", None),
            getattr(latest_reviewed, "reviewed_at", None),
        )
        if not getattr(latest_reviewed, "invalidation_reason", None) and not exp_flag:
            raise HTTPException(status_code=409, detail="Copilot package has already been reviewed")
    if payload and payload.ticket_description and payload.ticket_description.strip():
        description = payload.ticket_description
    else:
        description = f"{ticket.subject}\n{ticket.description}" if ticket.description else ticket.subject
        extra_parts: list[str] = []
        fw = (getattr(ticket, "firmware_version", None) or "").strip()
        sn = (getattr(ticket, "serial_number", None) or "").strip()
        desc_lower = description.lower()
        if fw and fw.lower() != "string" and fw.lower() not in desc_lower:
            extra_parts.append(f"Firmware: {fw}")
        if sn and sn.lower() != "string" and sn.lower() not in desc_lower:
            extra_parts.append(f"Serial: {sn}")
        if extra_parts:
            description = f"{description}\n" + "\n".join(extra_parts)

    from app.services.copilot_engine import (
        get_ai_generation_disabled_reason,
        is_ai_generation_enabled,
        strip_internal_citation_tags,
    )

    # CRM-119 / SEC-08 / CRM-136: Enforce HTTP 503 kill-switch parity with POST /api/copilot/analyze
    try:
        ai_enabled = await is_ai_generation_enabled(db)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AI_KILL_SWITCH_UNAVAILABLE",
                "status": "HOLD",
                "reason": "Cannot verify AI emergency control because the database is unavailable.",
                "message": "Không thể xác minh trạng thái Kill Switch. Hệ thống đã chặn yêu cầu AI để đảm bảo an toàn.",
                "manual_fallback": {
                    "path": "/api/knowledge",
                    "instruction": "Tra cứu tài liệu kỹ thuật đã được phê duyệt hoặc chuyển cấp kỹ sư trực.",
                },
            },
        ) from exc

    if not ai_enabled:
        reason = (await get_ai_generation_disabled_reason(db) or "").strip()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AI_EMERGENCY_DISABLED",
                "status": "HOLD",
                "reason": reason or "AI generation has been disabled by an administrator.",
                "message": "Không gửi yêu cầu tới AI provider. Vui lòng tra cứu Kho tri thức thủ công hoặc chuyển cấp kỹ sư trực.",
                "manual_fallback": {
                    "path": "/api/knowledge",
                    "instruction": "Tra cứu tài liệu kỹ thuật đã được phê duyệt theo model, mã lỗi và Serial thiết bị.",
                },
            },
        )

    try:
        package = await run_copilot_pipeline(
            ticket_description=description,
            ticket_id=ticket_id,
            db=db,
            product_id=ticket.product_id,
            limit=(payload.limit or 3) if payload else 3,
            internal_notes=payload.internal_notes if payload else None,
            approved_commercial_decision=payload.approved_commercial_decision if payload else None,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AI_KILL_SWITCH_UNAVAILABLE",
                "status": "HOLD",
                "reason": "Cannot verify AI emergency control.",
                "message": "Không thể xác minh trạng thái Kill Switch. Yêu cầu AI đã bị chặn.",
                "manual_fallback": {
                    "path": "/api/knowledge",
                    "instruction": "Tra cứu tài liệu kỹ thuật đã được phê duyệt hoặc chuyển cấp kỹ sư trực.",
                },
            },
        ) from exc
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # CRM-91 / SEC-04: If retrieval yielded 0 citations solely because matching approved
    # knowledge sources were revoked, reject generation immediately with 403 Forbidden.
    if not package.is_hazard_escalated and not package.citations:
        try:
            revoked_sources = revocation_repository.list_revocations().get("sources", [])
        except revocation_repository.RevocationStoreUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        if revoked_sources:
            revoked_ids = {str(r["target_id"]).strip() for r in revoked_sources if r.get("target_id")}
            kp_stmt = select(KnowledgePassage).where(KnowledgePassage.is_approved.is_(True))
            if ticket.product_id is not None:
                kp_stmt = kp_stmt.where(KnowledgePassage.product_id == ticket.product_id)
            kp_rows = (await db.execute(kp_stmt)).scalars().all()
            desc_lower = description.lower()
            for kp in kp_rows:
                matched_revoked = None
                if str(kp.id) in revoked_ids:
                    matched_revoked = str(kp.id)
                elif kp.document_code and kp.document_code in revoked_ids:
                    matched_revoked = kp.document_code
                if matched_revoked:
                    from app.services.retriever import extract_search_tokens

                    toks = extract_search_tokens(description)
                    probes = [t.lower() for t in (toks["codes"] + toks["phrases"] + toks["keywords"][:5])]
                    haystack = f"{kp.document_name or ''} {kp.section_name or ''} {kp.passage_content or ''}".lower()
                    if not probes or any(p in haystack for p in probes) or (kp.document_code and kp.document_code.lower() in desc_lower):
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Knowledge source '{matched_revoked}' has been withdrawn or revoked",
                        )

    clean_draft = strip_internal_citation_tags(
        package.draft_response or package.customer_draft or package.draft
    )
    package.draft = clean_draft
    package.customer_draft = clean_draft
    package.draft_response = clean_draft
    if not (package.is_hazard_escalated and package.draft_reply == ""):
        package.draft_reply = strip_internal_citation_tags(package.draft_reply or clean_draft)

    try:
        from app.api.v1.camunda_workflow import cache_copilot_package
        from app.camunda.worker import start_ticket_triage_process

        pkg_dict = package.model_dump(mode="json")
        cache_copilot_package(str(ticket_id), pkg_dict)
        await start_ticket_triage_process(
            ticket_id=str(ticket_id),
            ticket_description=description,
            intent=pkg_dict["intent"],
            is_hazard_escalated=bool(pkg_dict.get("is_hazard_escalated", False)),
        )
    except Exception:
        pass
    return package
