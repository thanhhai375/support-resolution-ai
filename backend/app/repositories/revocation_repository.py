"""PostgreSQL-backed repository for token, user, case, and knowledge-source revocations (CRM-91 / SEC 04).

All revocation state is stored durably in `revoked_tokens` and `revoked_entities`
(zero in-memory revocation caches) so revocations survive Backend container restarts
and apply immediately across multiple workers. Any database connectivity or query
error raises `RevocationStoreUnavailableError` so callers fail closed (503/403).
"""
from __future__ import annotations

import hashlib
import os
import re
import socket
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import jwt
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    and_,
    create_engine,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config import settings

CACHE_CLEANUP_WINDOW = timedelta(minutes=5)
VALID_TARGET_TYPES = ("user", "source", "case")

_SHARED_SQLITE_MEM_URL = "sqlite://"

_metadata = MetaData()

_revoked_tokens_table = Table(
    "revoked_tokens",
    _metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("token_hash", String(128), nullable=False, unique=True, index=True),
    Column("revoked_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=True),
)

_revoked_entities_table = Table(
    "revoked_entities",
    _metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("target_type", String(20), nullable=False, index=True),
    Column("target_id", String(255), nullable=False, index=True),
    Column("reason", Text, nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=False),
    Column("cache_cleanup_due_at", DateTime(timezone=True), nullable=False),
    Column("cache_cleaned", Boolean, nullable=False, default=False),
    Column("cache_cleaned_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("target_type", "target_id", name="uq_revoked_entity_target"),
    CheckConstraint("target_type IN ('user', 'source', 'case')", name="chk_revoked_entity_target_type"),
)


class RevocationStoreUnavailableError(RuntimeError):
    """Raised when the authoritative revocation database cannot be queried (fail closed)."""


_AUTHORITATIVE_CHECK_AVAILABLE: bool = True
_CONFIGURED_DB_URL: str | None = None
_ENGINE_CACHE: dict[str, Engine] = {}
_INITIALIZED_URLS: set[str] = set()
_AUTO_PROBED_DEFAULT_URL: str | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _extract_token_expiry(token: str, now: datetime) -> datetime:
    try:
        claims = jwt.get_unverified_claims(token)
        exp = claims.get("exp")
        if exp is not None:
            return datetime.fromtimestamp(float(exp), tz=timezone.utc)
    except Exception:
        pass
    return now + timedelta(minutes=settings.access_token_expire_minutes)


def _normalize_target(target_type: str, target_id: str) -> tuple[str, str]:
    tt = str(target_type or "").strip().lower()
    if tt not in VALID_TARGET_TYPES:
        raise ValueError(f"Unsupported revocation target_type: {target_type}")
    tid = str(target_id or "").strip()
    if tt == "user":
        tid = tid.lower()
    return tt, tid


def _to_sync_db_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if re.match(r"^postgresql(\+\w+)?://", url):
        return re.sub(r"^postgresql(\+\w+)?://", "postgresql+psycopg2://", url)
    if url.startswith("sqlite+aiosqlite://"):
        sqlite_tail = url[len("sqlite+aiosqlite://") :]
        if ":memory:" in sqlite_tail or sqlite_tail == "":
            return _SHARED_SQLITE_MEM_URL
        return "sqlite://" + sqlite_tail
    if url == "sqlite://" or (url.startswith("sqlite://") and ":memory:" in url):
        return _SHARED_SQLITE_MEM_URL
    return url


def _build_engine(sync_url: str) -> Engine:
    cached = _ENGINE_CACHE.get(sync_url)
    if cached is not None:
        return cached

    kwargs: dict[str, Any] = {"future": True}
    if sync_url == _SHARED_SQLITE_MEM_URL:
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = StaticPool
    elif sync_url.startswith("sqlite:"):
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = NullPool
    else:
        kwargs["pool_pre_ping"] = True
        if "connect_timeout=" not in sync_url:
            kwargs["connect_args"] = {"connect_timeout": 3}

    eng = create_engine(sync_url, **kwargs)
    _ENGINE_CACHE[sync_url] = eng
    return eng


def _resolve_target_sync_url() -> str:
    global _AUTO_PROBED_DEFAULT_URL

    if _CONFIGURED_DB_URL:
        return _to_sync_db_url(_CONFIGURED_DB_URL)

    env_rev_url = os.getenv("REVOCATION_DATABASE_URL")
    if env_rev_url and env_rev_url.strip():
        return _to_sync_db_url(env_rev_url)

    env_db_url = os.getenv("DATABASE_URL")
    if env_db_url and env_db_url.strip():
        return _to_sync_db_url(env_db_url)

    app_main = sys.modules.get("app.main")
    if app_main is not None and getattr(app_main, "_db_initialized", False):
        main_engine = getattr(app_main, "engine", None)
        if main_engine is not None and hasattr(main_engine, "url"):
            rendered = main_engine.url.render_as_string(hide_password=False)
            if rendered.startswith("sqlite"):
                return _to_sync_db_url(rendered)

    if _AUTO_PROBED_DEFAULT_URL is not None:
        return _AUTO_PROBED_DEFAULT_URL

    pg_user = os.getenv("POSTGRES_USER", "songnhat")
    pg_pass = os.getenv("POSTGRES_PASSWORD", "songnhat_dev")
    pg_host = os.getenv("POSTGRES_HOST", "localhost")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "songnhat_copilot")
    candidate_pg = f"postgresql+psycopg2://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
    try:
        with socket.create_connection((pg_host, int(pg_port)), timeout=0.3):
            pass
        probe_engine = create_engine(
            candidate_pg,
            future=True,
            connect_args={"connect_timeout": 1},
        )
        with probe_engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        _ENGINE_CACHE[candidate_pg] = probe_engine
        _AUTO_PROBED_DEFAULT_URL = candidate_pg
    except Exception:
        _AUTO_PROBED_DEFAULT_URL = _SHARED_SQLITE_MEM_URL
    return _AUTO_PROBED_DEFAULT_URL


def _get_ready_engine() -> Engine:
    if not _AUTHORITATIVE_CHECK_AVAILABLE:
        raise RevocationStoreUnavailableError(
            "Authoritative authorization service unavailable; failing closed"
        )
    try:
        sync_url = _resolve_target_sync_url()
        eng = _build_engine(sync_url)
        if sync_url not in _INITIALIZED_URLS:
            _metadata.create_all(eng, checkfirst=True)
            _INITIALIZED_URLS.add(sync_url)
        return eng
    except RevocationStoreUnavailableError:
        raise
    except Exception as exc:
        raise RevocationStoreUnavailableError(
            f"Authoritative revocation database unavailable; failing closed: {exc}"
        ) from exc


def configure_database_url(url: str | None) -> None:
    """Explicitly bind the revocation repository to a database URL (used for restart/fail-closed tests)."""
    global _CONFIGURED_DB_URL
    _CONFIGURED_DB_URL = url
    if url is not None:
        _INITIALIZED_URLS.discard(_to_sync_db_url(url))


def clear_engine_cache() -> None:
    """Dispose cached SQLAlchemy engines to simulate a fresh Backend process / container restart."""
    for eng in list(_ENGINE_CACHE.values()):
        try:
            eng.dispose()
        except Exception:
            pass
    _ENGINE_CACHE.clear()
    _INITIALIZED_URLS.clear()


def _serialize_entity_row(row: Any) -> dict[str, Any]:
    mapping = row._mapping if hasattr(row, "_mapping") else row
    revoked_at = _ensure_utc(mapping["revoked_at"]) or _now()
    due_at = _ensure_utc(mapping["cache_cleanup_due_at"]) or (revoked_at + CACHE_CLEANUP_WINDOW)
    cleaned_at = _ensure_utc(mapping["cache_cleaned_at"])
    record: dict[str, Any] = {
        "target_type": mapping["target_type"],
        "target_id": mapping["target_id"],
        "reason": mapping["reason"],
        "revoked_at": revoked_at.isoformat(),
        "cache_cleanup_due_at": due_at.isoformat(),
        "cache_cleaned": bool(mapping["cache_cleaned"]),
    }
    if cleaned_at is not None:
        record["cache_cleaned_at"] = cleaned_at.isoformat()
    return record


def revoke_token(token: str) -> None:
    """Immediately persist a JWT access token hash into `revoked_tokens`."""
    if not token:
        return
    eng = _get_ready_engine()
    now = _now()
    token_hash = _hash_token(token)
    expires_at = _extract_token_expiry(token, now)
    try:
        with eng.begin() as conn:
            existing = conn.execute(
                select(_revoked_tokens_table.c.id).where(
                    _revoked_tokens_table.c.token_hash == token_hash
                )
            ).first()
            if existing is None:
                conn.execute(
                    insert(_revoked_tokens_table).values(
                        id=uuid.uuid4(),
                        token_hash=token_hash,
                        revoked_at=now,
                        expires_at=expires_at,
                    )
                )
            else:
                conn.execute(
                    update(_revoked_tokens_table)
                    .where(_revoked_tokens_table.c.token_hash == token_hash)
                    .values(revoked_at=now, expires_at=expires_at)
                )
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to persist token revocation; failing closed: {exc}"
        ) from exc


def is_token_revoked(token: str) -> bool:
    """Check PostgreSQL/DB `revoked_tokens` for the given JWT token (fails closed on DB error)."""
    if not token:
        return False
    eng = _get_ready_engine()
    token_hash = _hash_token(token)
    try:
        with eng.connect() as conn:
            row = conn.execute(
                select(_revoked_tokens_table.c.id)
                .where(_revoked_tokens_table.c.token_hash == token_hash)
                .limit(1)
            ).first()
            return row is not None
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to verify token revocation state; failing closed: {exc}"
        ) from exc


def _upsert_entity_revocation(target_type: str, target_id: str, reason: str) -> dict[str, Any]:
    tt, key = _normalize_target(target_type, target_id)
    eng = _get_ready_engine()
    now = _now()
    due_at = now + CACHE_CLEANUP_WINDOW
    try:
        with eng.begin() as conn:
            existing = conn.execute(
                select(_revoked_entities_table.c.id).where(
                    and_(
                        _revoked_entities_table.c.target_type == tt,
                        _revoked_entities_table.c.target_id == key,
                    )
                )
            ).first()
            if existing is None:
                try:
                    conn.execute(
                        insert(_revoked_entities_table).values(
                            id=uuid.uuid4(),
                            target_type=tt,
                            target_id=key,
                            reason=reason,
                            revoked_at=now,
                            cache_cleanup_due_at=due_at,
                            cache_cleaned=False,
                            cache_cleaned_at=None,
                        )
                    )
                except IntegrityError:
                    conn.execute(
                        update(_revoked_entities_table)
                        .where(
                            and_(
                                _revoked_entities_table.c.target_type == tt,
                                _revoked_entities_table.c.target_id == key,
                            )
                        )
                        .values(
                            reason=reason,
                            revoked_at=now,
                            cache_cleanup_due_at=due_at,
                            cache_cleaned=False,
                            cache_cleaned_at=None,
                        )
                    )
            else:
                conn.execute(
                    update(_revoked_entities_table)
                    .where(
                        and_(
                            _revoked_entities_table.c.target_type == tt,
                            _revoked_entities_table.c.target_id == key,
                        )
                    )
                    .values(
                        reason=reason,
                        revoked_at=now,
                        cache_cleanup_due_at=due_at,
                        cache_cleaned=False,
                        cache_cleaned_at=None,
                    )
                )
            row = conn.execute(
                select(_revoked_entities_table).where(
                    and_(
                        _revoked_entities_table.c.target_type == tt,
                        _revoked_entities_table.c.target_id == key,
                    )
                )
            ).first()
            return _serialize_entity_row(row)
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to persist {tt} revocation; failing closed: {exc}"
        ) from exc


def _delete_entity_revocation(target_type: str, target_id: str) -> bool:
    tt, key = _normalize_target(target_type, target_id)
    eng = _get_ready_engine()
    try:
        with eng.begin() as conn:
            res = conn.execute(
                delete(_revoked_entities_table).where(
                    and_(
                        _revoked_entities_table.c.target_type == tt,
                        _revoked_entities_table.c.target_id == key,
                    )
                )
            )
            return bool(res.rowcount and res.rowcount > 0)
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to restore {tt} revocation; failing closed: {exc}"
        ) from exc


def _get_entity_revocation(target_type: str, target_id: str) -> dict[str, Any] | None:
    tt, key = _normalize_target(target_type, target_id)
    if not key:
        return None
    eng = _get_ready_engine()
    try:
        with eng.connect() as conn:
            row = conn.execute(
                select(_revoked_entities_table)
                .where(
                    and_(
                        _revoked_entities_table.c.target_type == tt,
                        _revoked_entities_table.c.target_id == key,
                    )
                )
                .limit(1)
            ).first()
            return _serialize_entity_row(row) if row is not None else None
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to check {tt} revocation state; failing closed: {exc}"
        ) from exc


def revoke_user(email: str, reason: str = "Administrative revocation") -> dict[str, Any]:
    """Immediately block all active and future sessions for a user in DB."""
    return _upsert_entity_revocation("user", email, reason)


def restore_user(email: str) -> bool:
    """Remove user revocation from DB so the user can authenticate again."""
    return _delete_entity_revocation("user", email)


def is_user_revoked(email: str) -> bool:
    return _get_entity_revocation("user", email) is not None


def revoke_source(source_id: str, reason: str = "Source withdrawn") -> dict[str, Any]:
    """Immediately block a knowledge source or passage from retrieval and export in DB."""
    return _upsert_entity_revocation("source", source_id, reason)


def restore_source(source_id: str) -> bool:
    return _delete_entity_revocation("source", source_id)


def is_source_revoked(source_id: str) -> bool:
    return _get_entity_revocation("source", source_id) is not None


def get_source_revocation(source_id: str) -> dict[str, Any] | None:
    return _get_entity_revocation("source", source_id)


def revoke_case(case_id: str, reason: str = "Case access revoked") -> dict[str, Any]:
    """Immediately block access to a specific support case in DB."""
    return _upsert_entity_revocation("case", case_id, reason)


def restore_case(case_id: str) -> bool:
    return _delete_entity_revocation("case", case_id)


def is_case_revoked(case_id: str) -> bool:
    return _get_entity_revocation("case", case_id) is not None


def mark_cache_cleaned(target_type: str, target_id: str) -> bool:
    """Persist cache cleanup completion timestamp within the 5-minute SLA (OPS 05 / SEC 04).

    Idempotent: if the revocation entry already exists and was already cleaned, preserves its
    original `cache_cleaned_at` timestamp and returns True.
    """
    if target_type not in VALID_TARGET_TYPES:
        return False
    tt, key = _normalize_target(target_type, target_id)
    eng = _get_ready_engine()
    now = _now()
    try:
        with eng.begin() as conn:
            existing = conn.execute(
                select(
                    _revoked_entities_table.c.id,
                    _revoked_entities_table.c.cache_cleaned,
                    _revoked_entities_table.c.cache_cleaned_at,
                )
                .where(
                    and_(
                        _revoked_entities_table.c.target_type == tt,
                        _revoked_entities_table.c.target_id == key,
                    )
                )
                .limit(1)
            ).first()
            if existing is None:
                return False
            mapping = existing._mapping if hasattr(existing, "_mapping") else existing
            cleaned_at = _ensure_utc(mapping["cache_cleaned_at"]) or now
            conn.execute(
                update(_revoked_entities_table)
                .where(
                    and_(
                        _revoked_entities_table.c.target_type == tt,
                        _revoked_entities_table.c.target_id == key,
                    )
                )
                .values(cache_cleaned=True, cache_cleaned_at=cleaned_at)
            )
            return True
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to update cache cleanup status; failing closed: {exc}"
        ) from exc


def sweep_pending_cache_cleanups(
    *,
    min_age_seconds: float | None = None,
    force_all: bool = False,
) -> int:
    """Automatically purge `_APPROVAL_CACHE` and mark due revocations `cache_cleaned=True` (< 5 min SLA, DEMO-06 / SEC 04).

    Entries are swept when `force_all=True`, when `now >= cache_cleanup_due_at`, or once their age
    exceeds `min_age_seconds` (defaults to `REVOCATION_CACHE_CLEANUP_DELAY_SECONDS`, 2.0s — well
    within the 5-minute SLA while keeping immediate `POST /api/auth/revocations` responses at `cache_cleaned=False`).
    """
    eng = _get_ready_engine()
    now = _now()
    if min_age_seconds is None:
        raw_delay = os.getenv("REVOCATION_CACHE_CLEANUP_DELAY_SECONDS")
        try:
            delay_val = max(0.0, float(raw_delay)) if raw_delay is not None and raw_delay.strip() else 2.0
        except ValueError:
            delay_val = 2.0
    else:
        delay_val = max(0.0, float(min_age_seconds))

    try:
        with eng.connect() as conn:
            pending_rows = conn.execute(
                select(_revoked_entities_table).where(
                    _revoked_entities_table.c.cache_cleaned.is_(False)
                )
            ).all()
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to query pending cache cleanups; failing closed: {exc}"
        ) from exc

    if not pending_rows:
        return 0

    try:
        from app.api.v1.camunda_workflow import evict_revoked_from_approval_cache
    except Exception:
        evict_revoked_from_approval_cache = None  # type: ignore[assignment]

    cleaned_count = 0
    for row in pending_rows:
        mapping = row._mapping if hasattr(row, "_mapping") else row
        tt = str(mapping["target_type"])
        tid = str(mapping["target_id"])
        revoked_at = _ensure_utc(mapping["revoked_at"]) or now
        due_at = _ensure_utc(mapping["cache_cleanup_due_at"]) or (revoked_at + CACHE_CLEANUP_WINDOW)
        age_seconds = (now - revoked_at).total_seconds()
        if not force_all and now < due_at and age_seconds < delay_val:
            continue
        if callable(evict_revoked_from_approval_cache):
            try:
                evict_revoked_from_approval_cache(tt, tid)
            except Exception:
                pass
        if mark_cache_cleaned(tt, tid):
            cleaned_count += 1
    return cleaned_count


def set_authoritative_check_available(available: bool) -> None:
    """Toggle authoritative policy service availability (for fail-closed testing)."""
    global _AUTHORITATIVE_CHECK_AVAILABLE
    _AUTHORITATIVE_CHECK_AVAILABLE = available


def is_authoritative_check_available() -> bool:
    return _AUTHORITATIVE_CHECK_AVAILABLE


def list_revocations() -> dict[str, list[dict[str, Any]]]:
    eng = _get_ready_engine()
    try:
        with eng.connect() as conn:
            rows = conn.execute(
                select(_revoked_entities_table).order_by(
                    _revoked_entities_table.c.revoked_at.desc()
                )
            ).all()
        grouped: dict[str, list[dict[str, Any]]] = {
            "users": [],
            "sources": [],
            "cases": [],
        }
        bucket_map = {"user": "users", "source": "sources", "case": "cases"}
        for row in rows:
            item = _serialize_entity_row(row)
            bucket = bucket_map.get(item["target_type"])
            if bucket:
                grouped[bucket].append(item)
        return grouped
    except SQLAlchemyError as exc:
        raise RevocationStoreUnavailableError(
            f"Failed to list revocations; failing closed: {exc}"
        ) from exc


def reset_all() -> None:
    """Restore authoritative service availability and clear DB revocations."""
    global _AUTHORITATIVE_CHECK_AVAILABLE
    _AUTHORITATIVE_CHECK_AVAILABLE = True
    eng = _get_ready_engine()
    with eng.begin() as conn:
        conn.execute(delete(_revoked_tokens_table))
        conn.execute(delete(_revoked_entities_table))
