from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.repositories import revocation_repository
from app.services import auth_service

bearer_scheme = HTTPBearer(auto_error=False)

CRM40_TO_LEGACY_ROLE: dict[str, str] = {
    "STAFF": "support_agent",
    "ENGINEER": "technical_approver",
    "MANAGER": "knowledge_steward",
    "ADMIN": "administrator",
}
LEGACY_TO_CRM40_ROLE: dict[str, str] = {
    legacy: crm for crm, legacy in CRM40_TO_LEGACY_ROLE.items()
}


def normalize_to_legacy_role(role: Any) -> str:
    """Normalize either CRM-40 (STAFF/ENGINEER/MANAGER/ADMIN) or legacy auth role to legacy vocabulary."""
    raw = getattr(role, "value", role)
    if raw is None:
        return ""
    cleaned = str(raw).strip()
    if not cleaned:
        return ""
    upper = cleaned.upper()
    if upper in CRM40_TO_LEGACY_ROLE:
        return CRM40_TO_LEGACY_ROLE[upper]
    lower = cleaned.lower()
    if lower in LEGACY_TO_CRM40_ROLE:
        return lower
    return lower


def normalize_to_crm_role(role: Any) -> str:
    """Normalize either legacy auth role or CRM-40 role to CRM-40 vocabulary (STAFF/ENGINEER/MANAGER/ADMIN)."""
    raw = getattr(role, "value", role)
    if raw is None:
        return ""
    cleaned = str(raw).strip()
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if lower in LEGACY_TO_CRM40_ROLE:
        return LEGACY_TO_CRM40_ROLE[lower]
    upper = cleaned.upper()
    if upper in CRM40_TO_LEGACY_ROLE:
        return upper
    return upper


def get_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    """Return the raw Bearer token string from the Authorization header, or raise 401."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """Extract and validate the current user from the Bearer token, or raise 401/503."""
    if not revocation_repository.is_authoritative_check_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authoritative authorization service unavailable; failing closed",
        )
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        user = auth_service.get_user_from_token(credentials.credentials)
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if user is None:
        raise unauthorized
    return user


def require_role(*allowed_roles: Any) -> Callable[..., dict]:
    """Dependency that restricts endpoint access to users with one of `allowed_roles`.

    Accepts both legacy roles (`administrator`, `knowledge_steward`, `technical_approver`,
    `support_agent`) and CRM-40 roles (`ADMIN`, `MANAGER`, `ENGINEER`, `STAFF`).
    Raises 401 if unauthenticated and 403 Forbidden if the user's role is not allowed.
    """
    normalized_allowed = tuple(normalize_to_legacy_role(r) for r in allowed_roles)
    unknown = set(normalized_allowed) - set(settings.valid_roles)
    if not normalized_allowed or unknown:
        raise ValueError(
            f"Invalid role(s): {sorted(unknown) or 'none provided'}. "
            f"Valid roles: {settings.valid_roles}"
        )

    def checker(current_user: dict = Depends(get_current_user)) -> dict:
        caller_legacy_role = normalize_to_legacy_role(current_user.get("role"))
        if caller_legacy_role not in normalized_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: insufficient permissions",
            )
        return current_user

    return checker
