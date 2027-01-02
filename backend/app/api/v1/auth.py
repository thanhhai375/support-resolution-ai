from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_bearer_token, get_current_user, require_role
from app.core.config import settings
from app.core.security import hash_password
from app.main import get_db
from app.repositories import revocation_repository, user_repository
from app.schemas.auth import (
    AccessCheckResponse,
    CacheCleanupRequest,
    ExportAccessCheckRequest,
    LoginRequest,
    ManagedUserResponse,
    RegisterRequest,
    RetrievalAccessCheckRequest,
    RevocationRecordResponse,
    RevokeTargetRequest,
    TokenResponse,
    UpdateManagedUserRequest,
    UserResponse,
)
from app.services import auth_service
from models import User, UserRole

router = APIRouter(prefix="/auth", tags=["auth"])

_admin_role_checker = require_role("administrator")


def _require_admin_user(current_user: dict = Depends(get_current_user)) -> dict:
    """Allow only ADMIN / administrator accounts to manage users."""
    normalized = dict(current_user)
    raw_role = str(getattr(normalized.get("role"), "value", normalized.get("role")) or "").strip()
    normalized["role"] = auth_service.DB_TO_AUTH_ROLE.get(raw_role.upper(), raw_role.lower())
    return _admin_role_checker(normalized)


def _resolve_legacy_and_crm_role(raw_role: str) -> tuple[str, str]:
    cleaned = str(raw_role or "").strip()
    upper = cleaned.upper()
    lower = cleaned.lower()
    if upper in auth_service.DB_TO_AUTH_ROLE:
        return auth_service.DB_TO_AUTH_ROLE[upper], upper
    if lower in auth_service.AUTH_TO_DB_ROLE:
        return lower, auth_service.AUTH_TO_DB_ROLE[lower]
    raise HTTPException(
        status_code=422,
        detail=f"Invalid role '{raw_role}'. Allowed roles: STAFF, ENGINEER, MANAGER, ADMIN",
    )


def _serialize_managed_user(user: dict) -> ManagedUserResponse:
    legacy_role, crm_role = _resolve_legacy_and_crm_role(user["role"])
    try:
        active = not revocation_repository.is_user_revoked(user["email"])
    except revocation_repository.RevocationStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    full_name = user.get("full_name") or user["email"]
    protected = user["email"].lower() == settings.seed_admin_email.lower()
    return ManagedUserResponse(
        id=str(user["id"]),
        email=user["email"],
        full_name=full_name,
        fullName=full_name,
        role=crm_role,  # type: ignore[arg-type]
        legacy_role=legacy_role,
        is_active=active,
        isActive=active,
        is_protected=protected,
    )


async def _sync_user_update_to_db(
    email: str,
    *,
    crm_role: str | None,
    is_active: bool | None,
    db: AsyncSession | None,
) -> None:
    """Best-effort sync of role and active status into PostgreSQL `users` table when available."""
    if db is None or not hasattr(db, "execute"):
        return
    try:
        stmt = select(User).where(User.email == email.lower())
        row = (await db.execute(stmt)).scalars().first()
        if row is None:
            return
        if crm_role is not None:
            row.role = UserRole(crm_role)
        if is_active is not None:
            row.is_active = is_active
        await db.commit()
    except Exception:
        if hasattr(db, "rollback"):
            await db.rollback()


@router.post("/register", response_model=UserResponse, status_code=201)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)) -> UserResponse:
    if not settings.allow_public_registration:
        raise HTTPException(status_code=403, detail="Public registration is disabled")
    return await _create_account(body, "support_agent", db)


async def _create_account(body: RegisterRequest, role: str, db: AsyncSession) -> UserResponse:
    name = body.full_name.strip()
    if not name or len(body.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="Invalid name or password length")
    if user_repository.get_user_by_email(body.email):
        raise HTTPException(status_code=409, detail="Email already registered")
    account = User(
        email=body.email.lower(), hashed_password=hash_password(body.password),
        full_name=name, role=UserRole(auth_service.AUTH_TO_DB_ROLE[role]),
    )
    db.add(account)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from exc
    await db.refresh(account)
    user = user_repository.cache_persisted_user(
        user_id=str(account.id), email=account.email, password_hash=account.hashed_password, full_name=name, role=role,
    )
    return UserResponse.model_validate(user)


class AdminAccountRequest(RegisterRequest):
    role: str


@router.get("/users", response_model=list[ManagedUserResponse])
async def list_users(
    role: str | None = Query(default=None, description="Optional filter by role (STAFF, ENGINEER, MANAGER, ADMIN)"),
    is_active: bool | None = Query(default=None, description="Optional filter by active/revoked status"),
    q: str | None = Query(default=None, description="Optional search by name or email"),
    _: dict = Depends(_require_admin_user),
) -> list[ManagedUserResponse]:
    """List user accounts, 4-role assignments, and active/locked state (CRM-77, ADMIN only)."""
    items = [_serialize_managed_user(u) for u in user_repository.list_users()]

    if role is not None and role.strip() and role.strip().upper() != "ALL":
        _, target_crm_role = _resolve_legacy_and_crm_role(role)
        items = [u for u in items if u.role == target_crm_role]

    if is_active is not None:
        items = [u for u in items if u.is_active == is_active]

    if q is not None and q.strip():
        needle = q.strip().lower()
        items = [
            u
            for u in items
            if needle in u.email.lower() or needle in u.full_name.lower()
        ]
    return items


@router.post("/users", response_model=UserResponse, status_code=201)
async def create_user(
    body: AdminAccountRequest,
    _: dict = Depends(_require_admin_user),
    db: AsyncSession = Depends(get_db),
):
    legacy_role, _ = _resolve_legacy_and_crm_role(body.role)
    return await _create_account(body, legacy_role, db)


async def _apply_managed_user_update(
    identifier: str,
    body: UpdateManagedUserRequest,
    current_user: dict,
    db: AsyncSession | None,
) -> ManagedUserResponse:
    if body.role is None and body.is_active is None:
        raise HTTPException(
            status_code=422,
            detail="At least one of 'role' or 'is_active' must be provided",
        )

    target = user_repository.get_user_by_identifier(identifier)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User '{identifier}' not found",
        )

    target_email = target["email"].lower()
    if target_email == settings.seed_admin_email.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Protected root administrator account cannot be modified",
        )

    caller_email = str(current_user.get("email") or "").lower()
    if target_email == caller_email:
        if body.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrator cannot lock their own active account",
            )
        if body.role is not None and _resolve_legacy_and_crm_role(body.role)[1] != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrator cannot demote their own active account",
            )

    updated_crm_role: str | None = None
    if body.role is not None:
        legacy_role, updated_crm_role = _resolve_legacy_and_crm_role(body.role)
        user_repository.update_user_role(target["email"], legacy_role)

    if body.is_active is not None:
        try:
            if body.is_active is False:
                auth_service.revoke_target(
                    "user",
                    target["email"],
                    body.reason or "Account locked by administrator",
                )
            else:
                auth_service.restore_target("user", target["email"])
        except (
            auth_service.PolicyServiceUnavailableError,
            revocation_repository.RevocationStoreUnavailableError,
        ) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    await _sync_user_update_to_db(
        target["email"],
        crm_role=updated_crm_role,
        is_active=body.is_active,
        db=db,
    )
    return _serialize_managed_user(target)


@router.patch("/users", response_model=ManagedUserResponse)
async def update_managed_user_from_body(
    body: UpdateManagedUserRequest,
    current_user: dict = Depends(_require_admin_user),
    db: AsyncSession = Depends(get_db),
) -> ManagedUserResponse:
    """Update user role (4 roles) and/or lock/unlock account via revocation_repository (CRM-77, ADMIN only)."""
    if not body.user_id or not body.user_id.strip():
        raise HTTPException(
            status_code=422,
            detail="Field 'user_id', 'id', or 'email' is required",
        )
    return await _apply_managed_user_update(body.user_id.strip(), body, current_user, db)


@router.patch("/users/{user_identifier}", response_model=ManagedUserResponse)
async def update_managed_user_by_identifier(
    user_identifier: str,
    body: UpdateManagedUserRequest,
    current_user: dict = Depends(_require_admin_user),
    db: AsyncSession = Depends(get_db),
) -> ManagedUserResponse:
    """Update user role (4 roles) and/or lock/unlock account by user ID or email (CRM-77, ADMIN only)."""
    return await _apply_managed_user_update(user_identifier, body, current_user, db)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest) -> TokenResponse:
    try:
        token = auth_service.login(body.email, body.password)
    except auth_service.PolicyServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except auth_service.AccessRevokedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        )
    except auth_service.InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=token)


@router.post("/logout")
def logout(
    token: str = Depends(get_bearer_token),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Revoke the caller's active JWT token immediately."""
    try:
        auth_service.revoke_token(token)
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return {"message": "Token revoked", "email": current_user["email"]}


@router.get("/me", response_model=UserResponse)
def me(current_user: dict = Depends(get_current_user)) -> UserResponse:
    return UserResponse(**{k: current_user[k] for k in ("id", "email", "role", "full_name")})


@router.get("/admin/ping")
def admin_ping(current_user: dict = Depends(require_role("administrator"))) -> dict:
    """Administrator-only health check endpoint; returns 403 for non-admin roles."""
    return {"message": "pong", "email": current_user["email"]}


@router.post("/revocations", response_model=RevocationRecordResponse)
async def create_revocation(
    body: RevokeTargetRequest,
    current_user: dict = Depends(
        require_role("administrator", "knowledge_steward")
    ),
) -> RevocationRecordResponse:
    """Revoke a user, case, or knowledge source immediately (SEC 04 & REV 07).

    `knowledge_steward` may only revoke `source` targets; `administrator` may
    revoke `user`, `source`, or `case` targets.
    """
    if current_user["role"] == "knowledge_steward" and body.target_type != "source":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="knowledge_steward may only revoke knowledge sources",
        )
    try:
        record = auth_service.revoke_target(body.target_type, body.target_id, body.reason)
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # CRM-147 / DEMO-06 / SEC 04: Immediately evict matching entries from _APPROVAL_CACHE
    # while keeping `cache_cleaned = False` in the immediate response for OPS 05 compatibility.
    try:
        from app.api.v1.camunda_workflow import evict_revoked_from_approval_cache

        evict_revoked_from_approval_cache(body.target_type, body.target_id)
    except Exception:
        pass

    if body.target_type == "source":
        try:
            import app.main as app_main
            from app.repositories import ticket_repository

            if getattr(app_main, "_db_initialized", False) or get_db in app_main.app.dependency_overrides:
                async with app_main.AsyncSessionLocal() as session:
                    inv_count = await ticket_repository.invalidate_approvals_citing_source(
                        session,
                        body.target_id,
                        f"Phê duyệt bị vô hiệu hóa do nguồn trích dẫn '{body.target_id}' đã bị thu hồi: {body.reason} (REV 07).",
                    )
                    if inv_count > 0:
                        await session.commit()
        except Exception:
            pass

    return RevocationRecordResponse(**record)


@router.post("/revocations/restore")
def restore_revocation(
    body: CacheCleanupRequest,
    _: dict = Depends(require_role("administrator")),
) -> dict:
    try:
        restored = auth_service.restore_target(body.target_type, body.target_id)
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return {"restored": restored, "target_type": body.target_type, "target_id": body.target_id}


@router.post("/revocations/cache-cleanup")
def complete_cache_cleanup(
    body: CacheCleanupRequest,
    _: dict = Depends(require_role("administrator", "knowledge_steward")),
) -> dict:
    try:
        from app.api.v1.camunda_workflow import evict_revoked_from_approval_cache

        evict_revoked_from_approval_cache(body.target_type, body.target_id)
    except Exception:
        pass
    try:
        cleaned = revocation_repository.mark_cache_cleaned(body.target_type, body.target_id)
    except revocation_repository.RevocationStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Revocation record not found",
        )
    return {"cache_cleaned": True, "target_type": body.target_type, "target_id": body.target_id}


@router.get("/revocations")
def list_revocations(
    _: dict = Depends(require_role("administrator")),
) -> dict:
    try:
        revocation_repository.sweep_pending_cache_cleanups()
        return revocation_repository.list_revocations()
    except revocation_repository.RevocationStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.post("/access/retrieval-check", response_model=AccessCheckResponse)
def retrieval_access_check(
    body: RetrievalAccessCheckRequest,
    current_user: dict = Depends(get_current_user),
) -> AccessCheckResponse:
    """Verify role, account, case, and source permissions before retrieval (SEC 01)."""
    try:
        auth_service.verify_retrieval_access(
            current_user,
            case_id=body.case_id,
            account_id=body.account_id,
            source_ids=body.source_ids,
        )
    except auth_service.PolicyServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        )
    return AccessCheckResponse(
        allowed=True,
        stage="retrieval",
        user_email=current_user["email"],
        role=current_user["role"],
        case_id=body.case_id,
    )


@router.post("/access/export-check", response_model=AccessCheckResponse)
def export_access_check(
    body: ExportAccessCheckRequest,
    current_user: dict = Depends(get_current_user),
) -> AccessCheckResponse:
    """Re-verify permissions and revocations immediately before customer export (SEC 01 / SEC 04 / REV 03)."""
    try:
        auth_service.verify_export_access(
            current_user,
            case_id=body.case_id,
            account_id=body.account_id,
            source_ids=body.source_ids,
            approved_by_role=body.approved_by_role,
            requires_technical_approval=body.requires_technical_approval,
        )
    except auth_service.PolicyServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        )
    return AccessCheckResponse(
        allowed=True,
        stage="export",
        user_email=current_user["email"],
        role=current_user["role"],
        case_id=body.case_id,
    )
