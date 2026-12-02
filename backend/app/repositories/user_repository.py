"""Account lookup cache for a single backend process."""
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
        "id": user_id or f"00000000-0000-0000-0000-{len(_USERS) + 1:012d}",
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


_seed_admin()
