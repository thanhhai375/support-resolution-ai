"""Account lookup cache for a single backend process."""
import uuid

from app.core.config import settings
from app.core.security import hash_password

_USERS: dict[str, dict] = {}


def add_user(
    email: str,
    password: str,
    *,
    full_name: str,
    role: str,
    user_id: str | None = None,
    allowed_accounts: list[str] | None = None,
    allowed_cases: list[str] | None = None,
) -> dict:
    key = email.lower()
    user = {
        "id": user_id or str(uuid.uuid5(uuid.NAMESPACE_DNS, key)),
        "email": key,
        "full_name": full_name,
        "role": role,
        "password_hash": hash_password(password),
        "allowed_accounts": list(allowed_accounts) if allowed_accounts is not None else None,
        "allowed_cases": list(allowed_cases) if allowed_cases is not None else None,
    }
    _USERS[key] = user
    return user


def get_user_by_email(email: str) -> dict | None:
    return _USERS.get(email.lower())


def get_user_by_id(user_id: str) -> dict | None:
    target = str(user_id).strip()
    for user in _USERS.values():
        if str(user.get("id")) == target:
            return user
    return None


def get_user_by_identifier(identifier: str) -> dict | None:
    clean = str(identifier).strip()
    if not clean:
        return None
    by_email = get_user_by_email(clean)
    if by_email is not None:
        return by_email
    return get_user_by_id(clean)


def cache_persisted_user(
    *, user_id: str, email: str, password_hash: str, full_name: str, role: str
) -> dict:
    user = {
        "id": user_id,
        "email": email.lower(),
        "full_name": full_name,
        "role": role,
        "password_hash": password_hash,
        "allowed_accounts": None,
        "allowed_cases": None,
    }
    _USERS[user["email"]] = user
    return user


def list_users() -> list[dict]:
    return [
        {key: user[key] for key in ("id", "email", "full_name", "role")}
        for user in sorted(_USERS.values(), key=lambda account: account["email"])
    ]


def update_user_role(email: str, role: str) -> dict | None:
    user = _USERS.get(email.lower())
    if user is None:
        return None
    user["role"] = role
    return user


def _seed_admin() -> None:
    add_user(
        settings.seed_admin_email,
        settings.seed_admin_password,
        full_name="Administrator",
        role="administrator",
        user_id="00000000-0000-0000-0000-000000000001",
    )
    default_accounts = [
        ("staff@example.com", "Staff@123", "Staff Test", "support_agent", "00000000-0000-0000-0000-000000000002"),
        ("engineer@example.com", "Engineer@123", "Engineer Test", "technical_approver", "00000000-0000-0000-0000-000000000003"),
        ("manager@example.com", "Manager@123", "Manager Test", "knowledge_steward", "00000000-0000-0000-0000-000000000004"),
    ]
    for email, password, full_name, role, uid in default_accounts:
        if email.lower() not in _USERS:
            add_user(email, password, full_name=full_name, role=role, user_id=uid)

def _seed_test_users() -> None:
    # STAFF
    add_user(
        "staff@example.com",
        "Staff@123",
        full_name="Support Staff",
        role="support_agent",
        user_id="00000000-0000-0000-0000-000000000002",
    )

    # ENGINEER
    add_user(
        "engineer@example.com",
        "Engineer@123",
        full_name="Technical Engineer",
        role="technical_approver",
        user_id="00000000-0000-0000-0000-000000000003",
    )

    # MANAGER
    add_user(
        "manager@example.com",
        "Manager@123",
        full_name="Support Manager",
        role="knowledge_steward",
        user_id="00000000-0000-0000-0000-000000000004",
    )


_seed_admin()
_seed_test_users()