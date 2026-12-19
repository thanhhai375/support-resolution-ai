"""Copilot Telemetry & Persistent Monthly Budget Repository (CRM-95 / CRM-106 / OPS 06).

All monthly call, package, and token counters as well as per-package call counters
are stored durably in PostgreSQL (`ai_usage_meters`, `ai_package_usage_meters`) with
SQLite compatibility for local testing, surviving Backend process restarts.
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import threading
import uuid
import weakref
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    JSON,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    and_,
    create_engine,
    delete,
    event,
    inspect as sa_inspect,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.pool import NullPool, StaticPool

# Giữ biến tương thích ngược cho các test mô phỏng xóa RAM (`telemetry._TELEMETRY_LOG.clear()`).
# Tuyệt đối KHÔNG dùng danh sách RAM này làm nguồn đọc số liệu ngân sách.
_TELEMETRY_LOG: List[Dict[str, Any]] = []

_SHARED_SQLITE_MEM_URL = "sqlite://"
_SQLITE_WRITE_LOCK = threading.Lock()

_CONFIGURED_DB_URL: Optional[str] = None
_ENGINE_CACHE: Dict[str, Engine] = {}
_INITIALIZED_URLS: set[str] = set()
_INITIALIZED_ENGINE_IDS: set[int] = set()
_INITIALIZED_ENGINE_REFS: Dict[int, Any] = {}
_PROBED_PG_URLS: Dict[str, bool] = {}
_AUTO_PROBED_DEFAULT_URL: Optional[str] = None

_metadata = MetaData()

_ai_usage_meters_table = Table(
    "ai_usage_meters",
    _metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("year_month", String(7), nullable=False, unique=True, index=True),
    Column("package_count", Integer, nullable=False, default=0),
    Column("call_count", Integer, nullable=False, default=0),
    Column("total_calls", Integer, nullable=False, default=0),
    Column("success_calls", Integer, nullable=False, default=0),
    Column("failed_calls", Integer, nullable=False, default=0),
    Column("retry_calls", Integer, nullable=False, default=0),
    Column("hold_calls", Integer, nullable=False, default=0),
    Column("input_tokens", Integer, nullable=False, default=0),
    Column("output_tokens", Integer, nullable=False, default=0),
    Column("estimated_cost_vnd", Numeric(14, 2), nullable=False, default=Decimal("0.00")),
    Column("total_cost_vnd", Numeric(14, 2), nullable=False, default=Decimal("0.00")),
    Column("extra_status_counts", JSON, nullable=False, default=dict),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("year_month", name="uq_ai_usage_meters_year_month"),
    CheckConstraint(
        "package_count >= 0 AND call_count >= 0 AND total_calls >= 0 "
        "AND success_calls >= 0 AND failed_calls >= 0 AND retry_calls >= 0 "
        "AND hold_calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0",
        name="chk_ai_usage_meters_non_negative",
    ),
)

_ai_package_usage_table = Table(
    "ai_package_usage_meters",
    _metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("year_month", String(7), nullable=False, index=True),
    Column("package_key", String(150), nullable=False, index=True),
    Column("is_counted_package", Boolean, nullable=False, default=False),
    Column("call_count", Integer, nullable=False, default=0),
    Column("success_calls", Integer, nullable=False, default=0),
    Column("failed_calls", Integer, nullable=False, default=0),
    Column("retry_calls", Integer, nullable=False, default=0),
    Column("hold_calls", Integer, nullable=False, default=0),
    Column("input_tokens", Integer, nullable=False, default=0),
    Column("output_tokens", Integer, nullable=False, default=0),
    Column("estimated_cost_vnd", Numeric(14, 2), nullable=False, default=Decimal("0.00")),
    Column("last_status", String(40), nullable=True),
    Column("last_reason_code", String(100), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("year_month", "package_key", name="uq_ai_package_usage_month_key"),
    CheckConstraint(
        "call_count >= 0 AND success_calls >= 0 AND failed_calls >= 0 "
        "AND retry_calls >= 0 AND hold_calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0",
        name="chk_ai_package_usage_non_negative",
    ),
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _current_month_key() -> str:
    now = _now()
    return f"{now.year:04d}-{now.month:02d}"


def _normalize_status(raw_status: Optional[str]) -> str:
    st = str(raw_status or "SUCCESS").strip().upper()
    if st in {"COMPLETED", "SUCCESS"}:
        return "SUCCESS"
    if st in {"HOLD", "HOLD_BLOCKED"}:
        return "HOLD_BLOCKED"
    if st == "RETRY":
        return "RETRY"
    if st == "FAILED":
        return "FAILED"
    return st or "UNKNOWN"


def _normalize_package_key(ticket_id: Optional[Any], package_id: Optional[Any] = None) -> Optional[str]:
    target = package_id if package_id is not None else ticket_id
    if target is None:
        return None
    key = str(target).strip()
    return key[:150] if key else None


def _to_sync_db_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if re.match(r"^postgresql(\+\w+)?://", url):
        return re.sub(r"^postgresql(\+\w+)?://", "postgresql+psycopg2://", url)
    if re.match(r"^sqlite(\+\w+)?://", url):
        sqlite_tail = re.sub(r"^sqlite(\+\w+)?://", "", url)
        unquoted_tail = unquote(sqlite_tail)
        if ":memory:" in unquoted_tail or "mode=memory" in unquoted_tail or unquoted_tail.strip("/") == "":
            return _SHARED_SQLITE_MEM_URL
        return "sqlite://" + sqlite_tail
    return url


def _get_usage_meter_tables() -> tuple[Table, Table]:
    """Return ORM tables (AIUsageMeter.__table__, AIPackageUsageMeter.__table__) with Core fallback."""
    try:
        from models import AIPackageUsageMeter, AIUsageMeter

        return AIUsageMeter.__table__, AIPackageUsageMeter.__table__
    except Exception:
        try:
            from backend.models import AIPackageUsageMeter, AIUsageMeter

            return AIUsageMeter.__table__, AIPackageUsageMeter.__table__
        except Exception:
            return _ai_usage_meters_table, _ai_package_usage_table


def _extract_sync_bind_from_db(db: Optional[Any]) -> Optional[Any]:
    """Extract a synchronous SQLAlchemy Engine/Connection from `db` (returns None for AsyncSession)."""
    if db is None:
        return None
    try:
        bind = None
        if isinstance(db, Engine):
            bind = db
        elif hasattr(db, "get_bind"):
            try:
                bind = db.get_bind()
            except Exception:
                bind = None
        if bind is None:
            bind = getattr(db, "bind", None)
        if bind is None:
            return None
        dialect = getattr(bind, "dialect", None)
        if dialect is None or bool(getattr(dialect, "is_async", False)):
            return None
        return bind
    except Exception:
        return None


def _ensure_sqlite_cost_columns(target_eng: Any) -> None:
    """Idempotently add `estimated_cost_vnd` / `total_cost_vnd` columns on existing SQLite tables."""
    try:
        with target_eng.begin() as conn:
            usage_cols = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(ai_usage_meters)").fetchall()
            }
            if usage_cols:
                for col_name, col_ddl in (
                    ("estimated_cost_vnd", "NUMERIC(14,2) NOT NULL DEFAULT 0"),
                    ("total_cost_vnd", "NUMERIC(14,2) NOT NULL DEFAULT 0"),
                ):
                    if col_name not in usage_cols:
                        conn.exec_driver_sql(
                            f"ALTER TABLE ai_usage_meters ADD COLUMN {col_name} {col_ddl}"
                        )

            pkg_cols = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(ai_package_usage_meters)").fetchall()
            }
            if pkg_cols and "estimated_cost_vnd" not in pkg_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0"
                )
    except Exception:
        pass


def _ensure_tables_on_bind(bind: Any, *, force: bool = False) -> None:
    """Idempotently create `ai_usage_meters` and `ai_package_usage_meters` (plus VND cost columns) on a sync bind."""
    if bind is None:
        return
    dialect = getattr(bind, "dialect", None)
    if dialect is None or bool(getattr(dialect, "is_async", False)):
        return

    target_eng = getattr(bind, "engine", bind)
    dialect_name = getattr(dialect, "name", "")

    def _is_tracked(obj: Any) -> bool:
        if id(obj) not in _INITIALIZED_ENGINE_IDS:
            return False
        ref = _INITIALIZED_ENGINE_REFS.get(id(obj))
        return ref is not None and ref() is obj

    if force or dialect_name == "sqlite" or not (_is_tracked(bind) or _is_tracked(target_eng)):
        meter_tbl, pkg_meter_tbl = _get_usage_meter_tables()
        meter_tbl.create(bind=target_eng, checkfirst=True)
        pkg_meter_tbl.create(bind=target_eng, checkfirst=True)
        if meter_tbl is not _ai_usage_meters_table:
            _ai_usage_meters_table.create(bind=target_eng, checkfirst=True)
        if pkg_meter_tbl is not _ai_package_usage_table:
            _ai_package_usage_table.create(bind=target_eng, checkfirst=True)
        if dialect_name == "sqlite":
            _ensure_sqlite_cost_columns(target_eng)
        for obj in (bind, target_eng):
            _INITIALIZED_ENGINE_IDS.add(id(obj))
            try:
                _INITIALIZED_ENGINE_REFS[id(obj)] = weakref.ref(obj)
            except TypeError:
                pass


def _extract_sync_url_from_db(db: Optional[Any]) -> Optional[str]:
    if db is None:
        return None
    try:
        bind = None
        if hasattr(db, "url") or hasattr(db, "sync_engine"):
            bind = db
        if bind is None:
            bind = getattr(db, "bind", None)
        if bind is None:
            sync_sess = getattr(db, "sync_session", None)
            if sync_sess is not None:
                bind = getattr(sync_sess, "bind", None)
                if bind is None and hasattr(sync_sess, "get_bind"):
                    try:
                        bind = sync_sess.get_bind()
                    except Exception:
                        bind = None
        if bind is None and hasattr(db, "get_bind"):
            try:
                bind = db.get_bind()
            except Exception:
                bind = None
        if bind is None:
            return None
        url_obj = (
            getattr(bind, "url", None)
            or getattr(getattr(bind, "sync_engine", None), "url", None)
            or getattr(getattr(bind, "engine", None), "url", None)
        )
        if url_obj is None:
            return None
        rendered = (
            url_obj.render_as_string(hide_password=False)
            if hasattr(url_obj, "render_as_string")
            else str(url_obj)
        )
        if not rendered:
            return None
        return _to_sync_db_url(rendered)
    except Exception:
        return None


def _is_pg_url_reachable(sync_pg_url: str) -> bool:
    cached = _PROBED_PG_URLS.get(sync_pg_url)
    if cached is not None:
        return cached
    try:
        parsed = urlparse(sync_pg_url)
        host = parsed.hostname or "localhost"
        port = int(parsed.port or 5432)
        with socket.create_connection((host, port), timeout=0.3):
            pass
        probe_engine = create_engine(
            sync_pg_url,
            future=True,
            connect_args={"connect_timeout": 2},
        )
        with probe_engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        _ENGINE_CACHE[sync_pg_url] = probe_engine
        _PROBED_PG_URLS[sync_pg_url] = True
        return True
    except Exception:
        _PROBED_PG_URLS[sync_pg_url] = False
        return False


def _build_engine(sync_url: str) -> Engine:
    cached = _ENGINE_CACHE.get(sync_url)
    if cached is not None:
        return cached

    kwargs: Dict[str, Any] = {"future": True}
    if sync_url == _SHARED_SQLITE_MEM_URL or ":memory:" in sync_url or "mode=memory" in sync_url:
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = StaticPool
    elif sync_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        kwargs["poolclass"] = NullPool
    else:
        kwargs["pool_pre_ping"] = True
        if "connect_timeout=" not in sync_url:
            kwargs["connect_args"] = {"connect_timeout": 5}

    eng = create_engine(sync_url, **kwargs)
    if (
        sync_url.startswith("sqlite")
        and sync_url != _SHARED_SQLITE_MEM_URL
        and ":memory:" not in sync_url
        and "mode=memory" not in sync_url
    ):

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=10000")
            except Exception:
                pass
            finally:
                cursor.close()

    _ENGINE_CACHE[sync_url] = eng
    return eng


def _resolve_target_sync_url(db: Optional[Any] = None) -> str:
    global _AUTO_PROBED_DEFAULT_URL

    if _CONFIGURED_DB_URL:
        return _to_sync_db_url(_CONFIGURED_DB_URL)

    extracted = _extract_sync_url_from_db(db)
    if extracted:
        if extracted.startswith("postgresql") and not _is_pg_url_reachable(extracted):
            return _SHARED_SQLITE_MEM_URL
        return extracted

    env_tel_url = os.getenv("COPILOT_TELEMETRY_DATABASE_URL")
    if env_tel_url and env_tel_url.strip():
        candidate = _to_sync_db_url(env_tel_url)
        if candidate.startswith("postgresql") and not _is_pg_url_reachable(candidate):
            return _SHARED_SQLITE_MEM_URL
        return candidate

    env_db_url = os.getenv("DATABASE_URL")
    if env_db_url and env_db_url.strip():
        candidate = _to_sync_db_url(env_db_url)
        if candidate.startswith("postgresql"):
            if _is_pg_url_reachable(candidate):
                return candidate
            return _SHARED_SQLITE_MEM_URL
        return candidate

    app_main = sys.modules.get("app.main")
    if app_main is not None and getattr(app_main, "_db_initialized", False):
        main_engine = getattr(app_main, "engine", None)
        if main_engine is not None and hasattr(main_engine, "url"):
            rendered = main_engine.url.render_as_string(hide_password=False)
            candidate = _to_sync_db_url(rendered)
            if candidate.startswith("sqlite"):
                return candidate
            if candidate.startswith("postgresql") and _is_pg_url_reachable(candidate):
                return candidate

    if _AUTO_PROBED_DEFAULT_URL is not None:
        return _AUTO_PROBED_DEFAULT_URL

    pg_user = os.getenv("POSTGRES_USER", "songnhat")
    pg_pass = os.getenv("POSTGRES_PASSWORD", "songnhat_dev")
    pg_host = os.getenv("POSTGRES_HOST", "localhost")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "songnhat_copilot")
    candidate_pg = f"postgresql+psycopg2://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"
    if _is_pg_url_reachable(candidate_pg):
        _AUTO_PROBED_DEFAULT_URL = candidate_pg
    else:
        _AUTO_PROBED_DEFAULT_URL = _SHARED_SQLITE_MEM_URL
    return _AUTO_PROBED_DEFAULT_URL


def _get_sync_engine(db: Optional[Any] = None) -> Engine:
    """Resolve a synchronous SQLAlchemy `Engine` from `db` (sync Session/Engine or AsyncSession/AsyncEngine)
    and idempotently ensure `ai_usage_meters` & `ai_package_usage_meters` (including VND cost columns) exist on it.
    """
    if not _CONFIGURED_DB_URL:
        sync_bind = _extract_sync_bind_from_db(db)
        if sync_bind is not None:
            target_eng = getattr(sync_bind, "engine", sync_bind)
            if isinstance(target_eng, Engine):
                _ensure_tables_on_bind(target_eng)
                return target_eng

    sync_url = _resolve_target_sync_url(db)
    sync_engine = _build_engine(sync_url)
    _ensure_tables_on_bind(sync_engine)
    _INITIALIZED_URLS.add(sync_url)
    return sync_engine


def _ensure_usage_meter_tables(db: Optional[Any] = None) -> Engine:
    """Ensure `ai_usage_meters` and `ai_package_usage_meters` exist on the resolved sync `Engine`."""
    sync_bind = _extract_sync_bind_from_db(db)
    if sync_bind is not None:
        _ensure_tables_on_bind(sync_bind)
    sync_engine = _get_sync_engine(db)
    _ensure_tables_on_bind(sync_engine)
    return sync_engine


def _get_ready_engine(db: Optional[Any] = None) -> Engine:
    return _get_sync_engine(db)


def configure_database_url(url: Optional[str]) -> None:
    """Explicitly bind the telemetry budget repository to a database URL."""
    global _CONFIGURED_DB_URL
    _CONFIGURED_DB_URL = url
    if url is not None:
        _INITIALIZED_URLS.discard(_to_sync_db_url(url))


def clear_engine_cache() -> None:
    """Dispose cached SQLAlchemy engines to simulate a fresh Backend process restart."""
    global _AUTO_PROBED_DEFAULT_URL
    for eng in list(_ENGINE_CACHE.values()):
        try:
            eng.dispose()
        except Exception:
            pass
    _ENGINE_CACHE.clear()
    _INITIALIZED_URLS.clear()
    _INITIALIZED_ENGINE_IDS.clear()
    _INITIALIZED_ENGINE_REFS.clear()
    _PROBED_PG_URLS.clear()
    _AUTO_PROBED_DEFAULT_URL = None


def reset_telemetry_counters(db: Optional[Any] = None) -> None:
    """Xóa bộ đếm telemetry trong DB và RAM (dùng cho kiểm thử tự động)."""
    _ensure_usage_meter_tables(db)
    _TELEMETRY_LOG.clear()
    eng = _get_ready_engine(db)
    with _SQLITE_WRITE_LOCK:
        with eng.begin() as conn:
            conn.execute(delete(_ai_package_usage_table))
            conn.execute(delete(_ai_usage_meters_table))


def _record_postgresql(
    eng: Engine,
    *,
    month: str,
    pkg_key: Optional[str],
    canonical_status: str,
    eligible_pkg: bool,
    d_total: int,
    d_success: int,
    d_failed: int,
    d_retry: int,
    d_hold: int,
    d_in_tok: int,
    d_out_tok: int,
    d_cost: Decimal,
    reason_code: Optional[str],
    now: datetime,
) -> None:
    with eng.begin() as conn:
        if pkg_key is not None:
            prev_row = conn.execute(
                select(_ai_package_usage_table.c.is_counted_package)
                .where(
                    and_(
                        _ai_package_usage_table.c.year_month == month,
                        _ai_package_usage_table.c.package_key == pkg_key,
                    )
                )
                .with_for_update()
            ).first()

            if prev_row is None:
                inserted = False
                try:
                    with conn.begin_nested():
                        conn.execute(
                            insert(_ai_package_usage_table).values(
                                id=uuid.uuid4(),
                                year_month=month,
                                package_key=pkg_key,
                                is_counted_package=bool(eligible_pkg),
                                call_count=d_total,
                                success_calls=d_success,
                                failed_calls=d_failed,
                                retry_calls=d_retry,
                                hold_calls=d_hold,
                                input_tokens=d_in_tok,
                                output_tokens=d_out_tok,
                                estimated_cost_vnd=d_cost,
                                last_status=canonical_status,
                                last_reason_code=reason_code,
                                created_at=now,
                                updated_at=now,
                            )
                        )
                    inserted = True
                except IntegrityError:
                    inserted = False

                if inserted:
                    was_counted = False
                    now_counted = bool(eligible_pkg)
                else:
                    locked_row = conn.execute(
                        select(_ai_package_usage_table.c.is_counted_package)
                        .where(
                            and_(
                                _ai_package_usage_table.c.year_month == month,
                                _ai_package_usage_table.c.package_key == pkg_key,
                            )
                        )
                        .with_for_update()
                    ).first()
                    was_counted = bool(locked_row[0]) if locked_row is not None else False
                    now_counted = was_counted or bool(eligible_pkg)
                    conn.execute(
                        update(_ai_package_usage_table)
                        .where(
                            and_(
                                _ai_package_usage_table.c.year_month == month,
                                _ai_package_usage_table.c.package_key == pkg_key,
                            )
                        )
                        .values(
                            is_counted_package=now_counted,
                            call_count=_ai_package_usage_table.c.call_count + d_total,
                            success_calls=_ai_package_usage_table.c.success_calls + d_success,
                            failed_calls=_ai_package_usage_table.c.failed_calls + d_failed,
                            retry_calls=_ai_package_usage_table.c.retry_calls + d_retry,
                            hold_calls=_ai_package_usage_table.c.hold_calls + d_hold,
                            input_tokens=_ai_package_usage_table.c.input_tokens + d_in_tok,
                            output_tokens=_ai_package_usage_table.c.output_tokens + d_out_tok,
                            estimated_cost_vnd=_ai_package_usage_table.c.estimated_cost_vnd + d_cost,
                            last_status=canonical_status,
                            last_reason_code=reason_code,
                            updated_at=now,
                        )
                    )
            else:
                was_counted = bool(prev_row[0])
                now_counted = was_counted or bool(eligible_pkg)
                conn.execute(
                    update(_ai_package_usage_table)
                    .where(
                        and_(
                            _ai_package_usage_table.c.year_month == month,
                            _ai_package_usage_table.c.package_key == pkg_key,
                        )
                    )
                    .values(
                        is_counted_package=now_counted,
                        call_count=_ai_package_usage_table.c.call_count + d_total,
                        success_calls=_ai_package_usage_table.c.success_calls + d_success,
                        failed_calls=_ai_package_usage_table.c.failed_calls + d_failed,
                        retry_calls=_ai_package_usage_table.c.retry_calls + d_retry,
                        hold_calls=_ai_package_usage_table.c.hold_calls + d_hold,
                        input_tokens=_ai_package_usage_table.c.input_tokens + d_in_tok,
                        output_tokens=_ai_package_usage_table.c.output_tokens + d_out_tok,
                        estimated_cost_vnd=_ai_package_usage_table.c.estimated_cost_vnd + d_cost,
                        last_status=canonical_status,
                        last_reason_code=reason_code,
                        updated_at=now,
                    )
                )
            d_pkg = 1 if (now_counted and not was_counted) else 0
        else:
            d_pkg = 1 if canonical_status in {"SUCCESS", "FAILED"} else 0

        # Atomic PostgreSQL upsert: INSERT INTO ai_usage_meters ... ON CONFLICT (year_month) DO UPDATE SET ...
        extra_init = (
            {canonical_status: 1}
            if canonical_status not in {"SUCCESS", "FAILED", "RETRY", "HOLD_BLOCKED"}
            else {}
        )
        pg_stmt = pg_insert(_ai_usage_meters_table).values(
            id=uuid.uuid4(),
            year_month=month,
            package_count=d_pkg,
            call_count=d_total,
            total_calls=d_total,
            success_calls=d_success,
            failed_calls=d_failed,
            retry_calls=d_retry,
            hold_calls=d_hold,
            input_tokens=d_in_tok,
            output_tokens=d_out_tok,
            estimated_cost_vnd=d_cost,
            total_cost_vnd=d_cost,
            extra_status_counts=extra_init,
            created_at=now,
            updated_at=now,
        )
        pg_upsert = pg_stmt.on_conflict_do_update(
            index_elements=["year_month"],
            set_={
                "package_count": _ai_usage_meters_table.c.package_count + pg_stmt.excluded.package_count,
                "call_count": _ai_usage_meters_table.c.call_count + pg_stmt.excluded.call_count,
                "total_calls": _ai_usage_meters_table.c.total_calls + pg_stmt.excluded.total_calls,
                "success_calls": _ai_usage_meters_table.c.success_calls + pg_stmt.excluded.success_calls,
                "failed_calls": _ai_usage_meters_table.c.failed_calls + pg_stmt.excluded.failed_calls,
                "retry_calls": _ai_usage_meters_table.c.retry_calls + pg_stmt.excluded.retry_calls,
                "hold_calls": _ai_usage_meters_table.c.hold_calls + pg_stmt.excluded.hold_calls,
                "input_tokens": _ai_usage_meters_table.c.input_tokens + pg_stmt.excluded.input_tokens,
                "output_tokens": _ai_usage_meters_table.c.output_tokens + pg_stmt.excluded.output_tokens,
                "estimated_cost_vnd": _ai_usage_meters_table.c.estimated_cost_vnd + pg_stmt.excluded.estimated_cost_vnd,
                "total_cost_vnd": _ai_usage_meters_table.c.total_cost_vnd + pg_stmt.excluded.total_cost_vnd,
                "updated_at": pg_stmt.excluded.updated_at,
            },
        )
        conn.execute(pg_upsert)

        if extra_init:
            cur_extra_row = conn.execute(
                select(_ai_usage_meters_table.c.extra_status_counts)
                .where(_ai_usage_meters_table.c.year_month == month)
                .with_for_update()
            ).first()
            cur_extra = dict((cur_extra_row[0] if cur_extra_row else None) or {})
            # Note: if row was just inserted, extra_init already set count=1; only increment if row pre-existed
            total_row = conn.execute(
                select(
                    _ai_usage_meters_table.c.total_calls,
                    _ai_usage_meters_table.c.success_calls,
                    _ai_usage_meters_table.c.failed_calls,
                    _ai_usage_meters_table.c.retry_calls,
                    _ai_usage_meters_table.c.hold_calls,
                ).where(_ai_usage_meters_table.c.year_month == month)
            ).first()
            if total_row is not None:
                expected_extra_sum = int(total_row[0]) - (
                    int(total_row[1]) + int(total_row[2]) + int(total_row[3]) + int(total_row[4])
                )
                if sum(int(v) for v in cur_extra.values()) < expected_extra_sum:
                    cur_extra[canonical_status] = int(cur_extra.get(canonical_status, 0)) + 1
                    conn.execute(
                        update(_ai_usage_meters_table)
                        .where(_ai_usage_meters_table.c.year_month == month)
                        .values(extra_status_counts=cur_extra)
                    )


def _record_sqlite(
    eng: Engine,
    *,
    month: str,
    pkg_key: Optional[str],
    canonical_status: str,
    eligible_pkg: bool,
    d_total: int,
    d_success: int,
    d_failed: int,
    d_retry: int,
    d_hold: int,
    d_in_tok: int,
    d_out_tok: int,
    d_cost: Decimal,
    reason_code: Optional[str],
    now: datetime,
) -> None:
    with _SQLITE_WRITE_LOCK:
        with eng.begin() as conn:
            if pkg_key is not None:
                prev_row = conn.execute(
                    select(_ai_package_usage_table.c.is_counted_package).where(
                        and_(
                            _ai_package_usage_table.c.year_month == month,
                            _ai_package_usage_table.c.package_key == pkg_key,
                        )
                    )
                ).first()
                if prev_row is None:
                    was_counted = False
                    now_counted = bool(eligible_pkg)
                    conn.execute(
                        insert(_ai_package_usage_table).values(
                            id=uuid.uuid4(),
                            year_month=month,
                            package_key=pkg_key,
                            is_counted_package=now_counted,
                            call_count=d_total,
                            success_calls=d_success,
                            failed_calls=d_failed,
                            retry_calls=d_retry,
                            hold_calls=d_hold,
                            input_tokens=d_in_tok,
                            output_tokens=d_out_tok,
                            estimated_cost_vnd=d_cost,
                            last_status=canonical_status,
                            last_reason_code=reason_code,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                else:
                    was_counted = bool(prev_row[0])
                    now_counted = was_counted or bool(eligible_pkg)
                    conn.execute(
                        update(_ai_package_usage_table)
                        .where(
                            and_(
                                _ai_package_usage_table.c.year_month == month,
                                _ai_package_usage_table.c.package_key == pkg_key,
                            )
                        )
                        .values(
                            is_counted_package=now_counted,
                            call_count=_ai_package_usage_table.c.call_count + d_total,
                            success_calls=_ai_package_usage_table.c.success_calls + d_success,
                            failed_calls=_ai_package_usage_table.c.failed_calls + d_failed,
                            retry_calls=_ai_package_usage_table.c.retry_calls + d_retry,
                            hold_calls=_ai_package_usage_table.c.hold_calls + d_hold,
                            input_tokens=_ai_package_usage_table.c.input_tokens + d_in_tok,
                            output_tokens=_ai_package_usage_table.c.output_tokens + d_out_tok,
                            estimated_cost_vnd=_ai_package_usage_table.c.estimated_cost_vnd + d_cost,
                            last_status=canonical_status,
                            last_reason_code=reason_code,
                            updated_at=now,
                        )
                    )
                d_pkg = 1 if (now_counted and not was_counted) else 0
            else:
                d_pkg = 1 if canonical_status in {"SUCCESS", "FAILED"} else 0

            is_extra = canonical_status not in {"SUCCESS", "FAILED", "RETRY", "HOLD_BLOCKED"}
            existing_month = conn.execute(
                select(
                    _ai_usage_meters_table.c.id,
                    _ai_usage_meters_table.c.extra_status_counts,
                ).where(_ai_usage_meters_table.c.year_month == month)
            ).first()

            if existing_month is None:
                extra_init = {canonical_status: 1} if is_extra else {}
                conn.execute(
                    insert(_ai_usage_meters_table).values(
                        id=uuid.uuid4(),
                        year_month=month,
                        package_count=d_pkg,
                        call_count=d_total,
                        total_calls=d_total,
                        success_calls=d_success,
                        failed_calls=d_failed,
                        retry_calls=d_retry,
                        hold_calls=d_hold,
                        input_tokens=d_in_tok,
                        output_tokens=d_out_tok,
                        estimated_cost_vnd=d_cost,
                        total_cost_vnd=d_cost,
                        extra_status_counts=extra_init,
                        created_at=now,
                        updated_at=now,
                    )
                )
            else:
                update_values: Dict[str, Any] = {
                    "package_count": _ai_usage_meters_table.c.package_count + d_pkg,
                    "call_count": _ai_usage_meters_table.c.call_count + d_total,
                    "total_calls": _ai_usage_meters_table.c.total_calls + d_total,
                    "success_calls": _ai_usage_meters_table.c.success_calls + d_success,
                    "failed_calls": _ai_usage_meters_table.c.failed_calls + d_failed,
                    "retry_calls": _ai_usage_meters_table.c.retry_calls + d_retry,
                    "hold_calls": _ai_usage_meters_table.c.hold_calls + d_hold,
                    "input_tokens": _ai_usage_meters_table.c.input_tokens + d_in_tok,
                    "output_tokens": _ai_usage_meters_table.c.output_tokens + d_out_tok,
                    "estimated_cost_vnd": _ai_usage_meters_table.c.estimated_cost_vnd + d_cost,
                    "total_cost_vnd": _ai_usage_meters_table.c.total_cost_vnd + d_cost,
                    "updated_at": now,
                }
                if is_extra:
                    raw_extra = existing_month[1]
                    if isinstance(raw_extra, str):
                        try:
                            cur_extra = json.loads(raw_extra)
                        except Exception:
                            cur_extra = {}
                    elif isinstance(raw_extra, dict):
                        cur_extra = dict(raw_extra)
                    else:
                        cur_extra = {}
                    cur_extra[canonical_status] = int(cur_extra.get(canonical_status, 0)) + 1
                    update_values["extra_status_counts"] = cur_extra

                conn.execute(
                    update(_ai_usage_meters_table)
                    .where(_ai_usage_meters_table.c.year_month == month)
                    .values(**update_values)
                )


def record_llm_telemetry(
    db: Optional[Any] = None,
    ticket_id: Optional[Any] = None,
    status: str = "SUCCESS",
    input_tokens: int = 0,
    output_tokens: int = 0,
    reason_code: Optional[str] = None,
    package_id: Optional[Any] = None,
    estimated_cost_vnd: Optional[float] = None,
) -> Dict[str, Any]:
    """Ghi nhận nguyên tử telemetry & chi phí VND vào DB cho mọi lượt thực thi (SUCCESS, FAILED, RETRY, HOLD_BLOCKED)."""
    _ensure_usage_meter_tables(db)
    now = _now()
    month = f"{now.year:04d}-{now.month:02d}"
    canonical_status = _normalize_status(status)
    pkg_key = _normalize_package_key(ticket_id, package_id=package_id)

    d_total = 1
    d_success = 1 if canonical_status == "SUCCESS" else 0
    d_failed = 1 if canonical_status == "FAILED" else 0
    d_retry = 1 if canonical_status == "RETRY" else 0
    d_hold = 1 if canonical_status == "HOLD_BLOCKED" else 0
    d_in_tok = max(0, int(input_tokens or 0))
    d_out_tok = max(0, int(output_tokens or 0))
    cost_float = round(max(0.0, float(estimated_cost_vnd or 0.0)), 2)
    d_cost = Decimal(f"{cost_float:.2f}")
    eligible_pkg = canonical_status in {"SUCCESS", "FAILED", "RETRY"}

    eng = _get_ready_engine(db)
    if eng.dialect.name == "postgresql":
        _record_postgresql(
            eng,
            month=month,
            pkg_key=pkg_key,
            canonical_status=canonical_status,
            eligible_pkg=eligible_pkg,
            d_total=d_total,
            d_success=d_success,
            d_failed=d_failed,
            d_retry=d_retry,
            d_hold=d_hold,
            d_in_tok=d_in_tok,
            d_out_tok=d_out_tok,
            d_cost=d_cost,
            reason_code=reason_code,
            now=now,
        )
    else:
        _record_sqlite(
            eng,
            month=month,
            pkg_key=pkg_key,
            canonical_status=canonical_status,
            eligible_pkg=eligible_pkg,
            d_total=d_total,
            d_success=d_success,
            d_failed=d_failed,
            d_retry=d_retry,
            d_hold=d_hold,
            d_in_tok=d_in_tok,
            d_out_tok=d_out_tok,
            d_cost=d_cost,
            reason_code=reason_code,
            now=now,
        )

    entry = {
        "id": str(uuid.uuid4()),
        "month": month,
        "year_month": month,
        "ticket_id": pkg_key,
        "status": canonical_status,
        "input_tokens": d_in_tok,
        "output_tokens": d_out_tok,
        "estimated_cost_vnd": cost_float,
        "reason_code": reason_code,
        "created_at": now.isoformat(),
    }
    _TELEMETRY_LOG.append(entry)
    return entry


def get_monthly_call_count(db: Optional[Any] = None) -> int:
    """Đếm tổng số lượt gọi/kiểm soát LLM trong tháng hiện tại trực tiếp từ bảng `ai_usage_meters`."""
    _ensure_usage_meter_tables(db)
    month = _current_month_key()
    eng = _get_ready_engine(db)
    with eng.connect() as conn:
        row = conn.execute(
            select(_ai_usage_meters_table.c.total_calls).where(
                _ai_usage_meters_table.c.year_month == month
            )
        ).first()
        return int(row[0] or 0) if row is not None else 0


def get_monthly_package_count(db: Optional[Any] = None) -> int:
    """Đếm tổng số gói hỗ trợ đã sinh/thực thi trong tháng hiện tại trực tiếp từ bảng `ai_usage_meters`."""
    _ensure_usage_meter_tables(db)
    month = _current_month_key()
    eng = _get_ready_engine(db)
    with eng.connect() as conn:
        row = conn.execute(
            select(_ai_usage_meters_table.c.package_count).where(
                _ai_usage_meters_table.c.year_month == month
            )
        ).first()
        return int(row[0] or 0) if row is not None else 0


def get_monthly_estimated_cost_vnd(db: Optional[Any] = None) -> float:
    """Đọc trực tiếp tổng chi phí VND ước tính (`estimated_cost_vnd`) đã dùng trong tháng từ `ai_usage_meters`."""
    eng = _ensure_usage_meter_tables(db)
    month = _current_month_key()
    stmt = select(
        _ai_usage_meters_table.c.estimated_cost_vnd,
        _ai_usage_meters_table.c.total_cost_vnd,
    ).where(_ai_usage_meters_table.c.year_month == month)
    try:
        with eng.connect() as conn:
            row = conn.execute(stmt).first()
    except (OperationalError, ProgrammingError):
        _ensure_tables_on_bind(eng, force=True)
        with eng.connect() as conn:
            row = conn.execute(stmt).first()
    if row is None:
        return 0.0
    est_val = float(row[0] or 0.0)
    tot_val = float(row[1] or 0.0)
    return round(max(est_val, tot_val), 2)


def is_package_counted_in_month(ticket_id: Optional[Any], db: Optional[Any] = None) -> bool:
    """Kiểm tra một `ticket_id` / `package_id` đã được tính vào `package_count` của tháng hiện tại hay chưa."""
    _ensure_usage_meter_tables(db)
    pkg_key = _normalize_package_key(ticket_id)
    if pkg_key is None:
        return False
    month = _current_month_key()
    eng = _get_ready_engine(db)
    with eng.connect() as conn:
        row = conn.execute(
            select(_ai_package_usage_table.c.is_counted_package).where(
                and_(
                    _ai_package_usage_table.c.year_month == month,
                    _ai_package_usage_table.c.package_key == pkg_key,
                )
            )
        ).first()
        return bool(row[0]) if row is not None else False


def get_package_call_count(ticket_id: Optional[Any], db: Optional[Any] = None) -> int:
    """Đếm số lượt gọi mô hình đã thực hiện cho một `ticket_id` / `package` từ DB (kèm đối soát `copilot_packages`)."""
    _ensure_usage_meter_tables(db)
    pkg_key = _normalize_package_key(ticket_id)
    if pkg_key is None:
        return 0
    month = _current_month_key()
    eng = _get_ready_engine(db)
    with eng.connect() as conn:
        row = conn.execute(
            select(
                _ai_package_usage_table.c.success_calls,
                _ai_package_usage_table.c.failed_calls,
                _ai_package_usage_table.c.retry_calls,
            ).where(
                and_(
                    _ai_package_usage_table.c.year_month == month,
                    _ai_package_usage_table.c.package_key == pkg_key,
                )
            )
        ).first()
        if row is not None:
            executed_calls = int(row[0] or 0) + int(row[1] or 0) + int(row[2] or 0)
            if executed_calls > 0:
                return executed_calls

        # Đối soát fallback với bảng `copilot_packages` nếu gói đã tồn tại từ trước khi bật bảng meter
        try:
            parsed_uuid = uuid.UUID(pkg_key)
        except ValueError:
            parsed_uuid = None

        if parsed_uuid is not None and sa_inspect(conn).has_table("copilot_packages"):
            param_val: Any = parsed_uuid if eng.dialect.name == "postgresql" else parsed_uuid.hex
            cp_rows = conn.execute(
                text("SELECT token_usage FROM copilot_packages WHERE ticket_id = :tid"),
                {"tid": param_val},
            ).fetchall()
            if not cp_rows and eng.dialect.name != "postgresql":
                cp_rows = conn.execute(
                    text("SELECT token_usage FROM copilot_packages WHERE ticket_id = :tid"),
                    {"tid": str(parsed_uuid)},
                ).fetchall()
            max_persisted_calls = 0
            for (raw_usage,) in cp_rows:
                usage_dict = raw_usage
                if isinstance(raw_usage, str):
                    try:
                        usage_dict = json.loads(raw_usage)
                    except Exception:
                        usage_dict = {}
                if isinstance(usage_dict, dict):
                    max_persisted_calls = max(max_persisted_calls, int(usage_dict.get("calls_used") or 0))
            if max_persisted_calls > 0:
                return max_persisted_calls

    return 0


def get_telemetry_summary(db: Optional[Any] = None) -> Dict[str, Any]:
    """Trả về thống kê telemetry & ngân sách tháng hiện tại đọc trực tiếp từ DB (`ai_usage_meters`)."""
    eng = _ensure_usage_meter_tables(db)
    month = _current_month_key()
    stmt = select(
        _ai_usage_meters_table.c.package_count,
        _ai_usage_meters_table.c.total_calls,
        _ai_usage_meters_table.c.success_calls,
        _ai_usage_meters_table.c.failed_calls,
        _ai_usage_meters_table.c.retry_calls,
        _ai_usage_meters_table.c.hold_calls,
        _ai_usage_meters_table.c.input_tokens,
        _ai_usage_meters_table.c.output_tokens,
        _ai_usage_meters_table.c.extra_status_counts,
        _ai_usage_meters_table.c.estimated_cost_vnd,
        _ai_usage_meters_table.c.total_cost_vnd,
    ).where(_ai_usage_meters_table.c.year_month == month)
    try:
        with eng.connect() as conn:
            row = conn.execute(stmt).first()
    except (OperationalError, ProgrammingError):
        _ensure_tables_on_bind(eng, force=True)
        with eng.connect() as conn:
            row = conn.execute(stmt).first()

    if row is None:
        return {
            "month": month,
            "year_month": month,
            "total_calls": 0,
            "call_count": 0,
            "package_count": 0,
            "success_calls": 0,
            "failed_calls": 0,
            "retry_calls": 0,
            "hold_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_vnd": 0.0,
            "total_cost_vnd": 0.0,
            "by_status": {},
        }

    package_count = int(row[0] or 0)
    total_calls = int(row[1] or 0)
    success_calls = int(row[2] or 0)
    failed_calls = int(row[3] or 0)
    retry_calls = int(row[4] or 0)
    hold_calls = int(row[5] or 0)
    input_tokens = int(row[6] or 0)
    output_tokens = int(row[7] or 0)
    raw_extra = row[8]
    est_cost = round(max(float(row[9] or 0.0), float(row[10] or 0.0)), 2)

    by_status: Dict[str, int] = {}
    if success_calls > 0:
        by_status["SUCCESS"] = success_calls
    if failed_calls > 0:
        by_status["FAILED"] = failed_calls
    if retry_calls > 0:
        by_status["RETRY"] = retry_calls
    if hold_calls > 0:
        by_status["HOLD_BLOCKED"] = hold_calls

    if raw_extra:
        extra_dict = raw_extra
        if isinstance(raw_extra, str):
            try:
                extra_dict = json.loads(raw_extra)
            except Exception:
                extra_dict = {}
        if isinstance(extra_dict, dict):
            for st_key, st_val in extra_dict.items():
                if int(st_val or 0) > 0:
                    by_status[str(st_key)] = int(st_val)

    return {
        "month": month,
        "year_month": month,
        "total_calls": total_calls,
        "call_count": total_calls,
        "package_count": package_count,
        "success_calls": success_calls,
        "failed_calls": failed_calls,
        "retry_calls": retry_calls,
        "hold_calls": hold_calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "estimated_cost_vnd": est_cost,
        "total_cost_vnd": est_cost,
        "by_status": by_status,
    }


def reconcile_with_copilot_packages(
    db: Optional[Any] = None,
    *,
    year_month: Optional[str] = None,
) -> Dict[str, Any]:
    """Đối soát số liệu `ai_usage_meters` với bảng `copilot_packages` trong cùng kỳ tháng."""
    _ensure_usage_meter_tables(db)
    month = year_month or _current_month_key()
    summary = get_telemetry_summary(db)
    eng = _get_ready_engine(db)
    persisted_packages = 0
    persisted_completed = 0
    persisted_hold = 0

    with eng.connect() as conn:
        if sa_inspect(conn).has_table("copilot_packages"):
            rows = conn.execute(
                text("SELECT package_status, created_at FROM copilot_packages")
            ).fetchall()
            for pkg_status, created_at in rows:
                created_month: Optional[str] = None
                if hasattr(created_at, "year") and hasattr(created_at, "month"):
                    created_month = f"{created_at.year:04d}-{created_at.month:02d}"
                elif isinstance(created_at, str) and len(created_at) >= 7:
                    created_month = created_at[:7]
                if created_month != month:
                    continue
                persisted_packages += 1
                if str(pkg_status or "COMPLETED").strip().upper() == "HOLD":
                    persisted_hold += 1
                else:
                    persisted_completed += 1

    return {
        "year_month": month,
        "metered_total_calls": summary["total_calls"],
        "metered_package_count": summary["package_count"],
        "copilot_packages_total": persisted_packages,
        "copilot_packages_completed": persisted_completed,
        "copilot_packages_hold": persisted_hold,
    }
