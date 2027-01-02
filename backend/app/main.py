"""Single FastAPI entry point for the Support Resolution Copilot backend.

Database setup and legacy CRM routers are consolidated here so every backend
module imports the same Base, engine and get_db dependency.
"""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from uuid import UUID

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.middleware.audit_logging import AuditLoggingMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings

from app.api.deps import get_current_user, require_role as _require_role
from app.services import auth_service

_copilot_access = _require_role(
    "support_agent", "technical_approver", "knowledge_steward", "administrator"
)
_CRM40_ROLE_TO_LEGACY = {
    "STAFF": "support_agent",
    "ENGINEER": "technical_approver",
    "MANAGER": "knowledge_steward",
    "ADMIN": "administrator",
}


def _copilot_role_guard(current_user: dict = Depends(get_current_user)):
    normalized_user = dict(current_user)
    normalized_user["role"] = _CRM40_ROLE_TO_LEGACY.get(
        normalized_user.get("role"), normalized_user.get("role")
    )
    return _copilot_access(normalized_user)


# Load backend/.env regardless of the process working directory.
BACKEND_DIR = Path(__file__).resolve().parent.parent
env_path = BACKEND_DIR / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

try:
    from app.migrations.runner import run_migrations
except ImportError:
    try:
        from migrations.runner import run_migrations
    except ImportError:
        run_migrations = None

_pg_user = os.getenv("POSTGRES_USER", "songnhat")
_pg_pass = os.getenv("POSTGRES_PASSWORD", "songnhat_dev")
_pg_host = os.getenv("POSTGRES_HOST", "localhost")
_pg_port = os.getenv("POSTGRES_PORT", "5432")
_pg_db = os.getenv("POSTGRES_DB", "songnhat_copilot")
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+asyncpg://{_pg_user}:{_pg_pass}@{_pg_host}:{_pg_port}/{_pg_db}",
)
# Compose commonly supplies postgresql://; async SQLAlchemy requires an async driver.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+asyncpg://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+asyncpg://" + DATABASE_URL[len("postgresql://"):]
elif DATABASE_URL == "sqlite://":
    DATABASE_URL = "sqlite+aiosqlite:///:memory:"
elif DATABASE_URL.startswith("sqlite:///"):
    DATABASE_URL = "sqlite+aiosqlite:///" + DATABASE_URL[len("sqlite:///"):]

# The one canonical SQLAlchemy metadata registry for all backend models.
Base = declarative_base()


def _create_engine(url: str):
    kwargs = {"echo": False, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_async_engine(url, **kwargs)


try:
    engine = _create_engine(DATABASE_URL)
except Exception:
    # Local fallback when PostgreSQL's async driver is not installed.
    DATABASE_URL = "sqlite+aiosqlite:///:memory:"
    engine = _create_engine(DATABASE_URL)

AsyncSessionLocal = sessionmaker(
    bind=engine, class_=AsyncSession, expire_on_commit=False
)
logger = logging.getLogger(__name__)
_db_initialized = False


async def ensure_db_initialized():
    """Run database migrations once for the shared application engine."""
    global _db_initialized, engine, AsyncSessionLocal, DATABASE_URL
    if _db_initialized:
        return

    # Import/register ORM models and API routers only after app.main has finished
    # defining Base/get_db; this avoids the models -> app.main circular import.
    register_backend_components()

    if run_migrations:
        try:
            await run_migrations(engine)
        except Exception as exc:
            if "postgresql" in str(getattr(engine, "url", "")):
                logger.warning(
                    "Không thể kết nối PostgreSQL (%s). Chuyển sang SQLite in-memory.",
                    exc,
                )
                await engine.dispose()
                DATABASE_URL = "sqlite+aiosqlite:///:memory:"
                engine = _create_engine(DATABASE_URL)
                AsyncSessionLocal = sessionmaker(
                    bind=engine, class_=AsyncSession, expire_on_commit=False
                )
                await run_migrations(engine)
            else:
                raise
    _db_initialized = True


async def get_db():
    await ensure_db_initialized()
    async with AsyncSessionLocal() as session:
        yield session


# Existing request schemas retained for compatibility with backend clients.
class TicketCreateRequest(BaseModel):
    title: str
    description: str
    category_id: Optional[UUID] = None
    priority: Optional[str] = "medium"
    created_by: UUID


class TicketApprovalRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    approver_id: UUID = Field(..., alias="approverId")
    approved_text: str = Field(..., alias="approvedText")


async def _revocation_cache_sweeper_loop(interval_seconds: float) -> None:
    """Background sweeper ensuring revoked targets finish cache cleanup within < 5 minutes (DEMO-06 / SEC 04)."""
    import asyncio
    from app.repositories import revocation_repository

    while True:
        try:
            await asyncio.sleep(interval_seconds)
            if revocation_repository.is_authoritative_check_available():
                revocation_repository.sweep_pending_cache_cleanups()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.debug("Revocation cache sweeper tick skipped: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio

    await ensure_db_initialized()
    from sqlalchemy import select
    from models import User
    from app.repositories import user_repository

    async with AsyncSessionLocal() as session:
        users = await session.execute(select(User).where(User.is_active.is_(True)))
        for user in users.scalars():
            if user.email.lower() == settings.seed_admin_email.lower():
                continue
            user_repository.cache_persisted_user(
                user_id=str(user.id), email=user.email, password_hash=user.hashed_password,
                full_name=user.full_name or user.email, role=auth_service.DB_TO_AUTH_ROLE[user.role.value],
            )

    raw_interval = os.getenv("REVOCATION_CACHE_SWEEP_INTERVAL_SECONDS", "5")
    try:
        sweep_interval = max(1.0, min(60.0, float(raw_interval)))
    except ValueError:
        sweep_interval = 5.0
    sweeper_task = asyncio.create_task(_revocation_cache_sweeper_loop(sweep_interval))
    try:
        yield
    finally:
        sweeper_task.cancel()
        try:
            await sweeper_task
        except asyncio.CancelledError:
            pass
        await engine.dispose()


app = FastAPI(
    title="Support Resolution Copilot API",
    version="2.0.0",
    lifespan=lifespan,
)


from app.services.procedural_whitelist import AnnexBAlteredProcedureError


@app.exception_handler(AnnexBAlteredProcedureError)
async def annex_b_exception_handler(request: Request, exc: AnnexBAlteredProcedureError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "error_code": exc.error_code,
            "code": exc.error_code,
            "message": exc.detail,
        },
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(AuditLoggingMiddleware)


@app.get("/")
def root():
    return {"message": "SongNhat Copilot Backend is running successfully!"}



_backend_components_registered = False


def register_backend_components():
    """Register every API module once, after the canonical Base is available."""
    global _backend_components_registered
    if _backend_components_registered:
        return

    import models  # noqa: F401 — register ORM tables on Base.metadata
    from routers import copilot, knowledge, tickets
    from app.api.v1 import auth
    from app.api.v1.ingestion import router as ingestion_router
    from app.api.v1.camunda_workflow import (
        approval_router as copilot_approval_router,
        router as camunda_workflow_router,
    )

    app.include_router(tickets.router)

    # The Camunda router owns POST /api/copilot/analyze (same pipeline + DB + Camunda start)
    # so it must be registered BEFORE the legacy copilot router, which has the same path.
    # Both use the CRM-40 role guard, so analyze/status stay authenticated.
    app.include_router(camunda_workflow_router, dependencies=[Depends(_copilot_role_guard)])
    app.include_router(copilot.router, dependencies=[Depends(_copilot_role_guard)])
    app.include_router(knowledge.router)
    app.include_router(auth.router, prefix="/api")
    app.include_router(ingestion_router)
    app.include_router(copilot_approval_router)

    # CRM-63: Deletion Ledger endpoints (ADMIN/MANAGER only)
    from app.api.v1.deletion_ledger import router as deletion_ledger_router
    app.include_router(deletion_ledger_router)

    # CRM-78: Admin Exit Export (OPS 08) & Dashboard KPIs (CRM-71)
    from app.api.v1.admin import router as admin_router
    app.include_router(admin_router)

    # CRM-115: RFP Dashboard Summary API (Queue, REV 05, Batch Freshness & Metering)
    from app.api.v1.dashboard import router as dashboard_router
    app.include_router(dashboard_router)

    bearer = HTTPBearer(auto_error=False)

    @app.delete("/api/auth/revoke", status_code=204, tags=["auth"])
    def revoke_current_access_token(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
        current_user: dict = Depends(get_current_user),
    ):
        if credentials is None or not credentials.credentials:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        auth_service.revoke_token(credentials.credentials)
        return None

    _backend_components_registered = True
register_backend_components()

if __name__ == "__main__":
    # Register routes before serving when run directly via this module.
    register_backend_components()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
