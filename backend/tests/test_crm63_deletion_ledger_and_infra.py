"""CRM-63: Unit tests cho deletion_ledgers & Docker Compose Infrastructure.

Kiểm tra:
1. Schema deletion_ledgers đồng bộ trong schema.sql, 001_initial_schema.sql,
   004_deletion_ledgers.sql và ORM model DeletionLedger.
2. Luồng thu hồi tài liệu tạo bản ghi deletion_ledger và invalidation trong < 5 phút.
3. Nguồn bị thu hồi bị chặn ở revocation_repository.
4. docker-compose.yml khai báo đủ 4 service chính với volume và CAMUNDA_URL.
5. Script backup_db.sh và restore_db.sh tồn tại, có LF line-ending.
6. Tài liệu DR Drill tồn tại.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]  # support-resolution-ai/
BACKEND_DIR = Path(__file__).resolve().parents[1]  # backend/

SCHEMA_SQL         = REPO_ROOT / "docs" / "database" / "schema.sql"
MIGRATION_001      = BACKEND_DIR / "migrations" / "001_initial_schema.sql"
MIGRATION_004      = BACKEND_DIR / "migrations" / "004_deletion_ledgers.sql"
DOCKER_COMPOSE     = REPO_ROOT / "docker-compose.yml"
BACKUP_SH          = REPO_ROOT / "scripts" / "backup_db.sh"
RESTORE_SH         = REPO_ROOT / "scripts" / "restore_db.sh"
DR_DRILL_DOC       = REPO_ROOT / "docs" / "ops" / "disaster-recovery-drill.md"


# ===========================================================================
# 1. Schema synchronisation tests
# ===========================================================================

class TestDeletionLedgerSchema:
    """Bảng deletion_ledgers phải xuất hiện đúng trong tất cả file SQL."""

    REQUIRED_COLUMNS = [
        "id", "entity_type", "entity_id", "action", "reason",
        "requested_by", "requested_at", "sla_deadline_at", "invalidated_at",
        "status", "audit_metadata",
    ]

    def _assert_table_in_sql(self, sql_file: Path):
        assert sql_file.exists(), f"File không tồn tại: {sql_file}"
        content = sql_file.read_text(encoding="utf-8")
        assert "deletion_ledgers" in content, (
            f"Không tìm thấy 'deletion_ledgers' trong {sql_file.name}"
        )

    def test_schema_sql_has_deletion_ledgers(self):
        self._assert_table_in_sql(SCHEMA_SQL)

    def test_schema_sql_has_required_columns(self):
        content = SCHEMA_SQL.read_text(encoding="utf-8")
        # Find the deletion_ledgers table block
        start = content.find("deletion_ledgers")
        assert start != -1
        block = content[start:start + 3000]
        for col in self.REQUIRED_COLUMNS:
            assert col in block, f"Cột '{col}' thiếu trong schema.sql (deletion_ledgers)"

    def test_migration_001_has_deletion_ledgers(self):
        self._assert_table_in_sql(MIGRATION_001)

    def test_migration_004_exists_and_has_deletion_ledgers(self):
        assert MIGRATION_004.exists(), "File migration 004_deletion_ledgers.sql không tồn tại"
        content = MIGRATION_004.read_text(encoding="utf-8")
        assert "deletion_ledgers" in content
        assert "CREATE TABLE IF NOT EXISTS" in content, (
            "Migration 004 phải dùng CREATE TABLE IF NOT EXISTS (idempotent)"
        )
        assert "sla_deadline_at" in content
        assert "INTERVAL '5 minutes'" in content

    def test_schema_has_sla_index(self):
        content = SCHEMA_SQL.read_text(encoding="utf-8")
        assert "idx_deletion_entity" in content
        assert "idx_deletion_status" in content
        assert "idx_deletion_requested_at" in content

    def test_migration_004_idempotent(self):
        """Phải chứa IF NOT EXISTS để idempotent."""
        content = MIGRATION_004.read_text(encoding="utf-8")
        assert "IF NOT EXISTS" in content

    def test_schema_entity_type_values(self):
        content = SCHEMA_SQL.read_text(encoding="utf-8")
        for val in ["DOCUMENT", "KNOWLEDGE_PASSAGE", "CUSTOMER_DATA", "TICKET"]:
            assert val in content, f"Thiếu entity_type value '{val}' trong schema"

    def test_schema_action_values(self):
        content = SCHEMA_SQL.read_text(encoding="utf-8")
        for val in ["WITHDRAW", "DELETE_REQUEST", "TOMBSTONE"]:
            assert val in content, f"Thiếu action value '{val}' trong schema"

    def test_schema_status_values(self):
        content = SCHEMA_SQL.read_text(encoding="utf-8")
        for val in ["PENDING", "COMPLETED", "FAILED"]:
            # These can appear anywhere in the file, just need to exist near deletion_ledgers
            assert val in content


# ===========================================================================
# 2. ORM Model tests (SQLite in-memory — no Postgres required)
# ===========================================================================

class TestDeletionLedgerModel:
    """DeletionLedger ORM model phải hoạt động trên SQLite in-memory."""

    @pytest.fixture
    def model_cls(self):
        """Import DeletionLedger sau khi app đã đăng ký Base."""
        # Đảm bảo app.main.Base đã được khởi tạo
        try:
            from app import main as _main_mod  # noqa: registers Base
            from models import DeletionLedger
        except Exception:
            pytest.skip("Không import được DeletionLedger (cần môi trường backend)")
        return DeletionLedger

    def test_model_has_required_columns(self, model_cls):
        required = [
            "id", "entity_type", "entity_id", "action", "reason",
            "requested_by", "requested_at", "sla_deadline_at",
            "invalidated_at", "status", "audit_metadata",
        ]
        mapper_cols = {c.key for c in model_cls.__mapper__.columns}
        for col in required:
            assert col in mapper_cols, f"DeletionLedger thiếu cột: {col}"

    def test_model_sla_computed_on_init(self, model_cls):
        """sla_deadline_at phải được tính tự động trong Python khi tạo instance."""
        now = datetime.now(timezone.utc)
        ledger = model_cls(
            entity_type="DOCUMENT",
            entity_id="doc-001",
            action="WITHDRAW",
            reason="Test withdrawal reason",
            requested_by="admin@test.vn",
            requested_at=now,
        )
        assert ledger.sla_deadline_at is not None
        expected_sla = now + timedelta(minutes=5)
        # Cho phép sai số 1 giây
        diff = abs((ledger.sla_deadline_at - expected_sla).total_seconds())
        assert diff < 1, f"sla_deadline_at sai: {ledger.sla_deadline_at} != {expected_sla}"

    def test_model_default_status_pending(self, model_cls):
        ledger = model_cls(
            entity_type="TICKET",
            entity_id="ticket-999",
            action="TOMBSTONE",
            reason="Ticket closed per customer request",
            requested_by="manager@test.vn",
        )
        assert ledger.status == "PENDING"

    def test_model_tablename(self, model_cls):
        assert model_cls.__tablename__ == "deletion_ledgers"


# ===========================================================================
# 3. Deletion Ledger Service / Invalidation tests
# ===========================================================================

class TestDeletionLedgerService:
    """Luồng thu hồi tài liệu phải hoạt động trong < 5 phút và chặn nguồn."""

    @pytest.fixture(autouse=True)
    def reset_stores(self):
        """Dọn dẹp trước và sau mỗi test."""
        try:
            from app.repositories import revocation_repository
            from app.services.deletion_ledger_service import reset_ledger
            revocation_repository.reset_all()
            reset_ledger()
            yield
            revocation_repository.reset_all()
            reset_ledger()
        except ImportError:
            yield

    def test_request_deletion_creates_ledger_entry(self):
        from app.services.deletion_ledger_service import request_deletion, get_ledger_entry

        entry = request_deletion(
            entity_type="KNOWLEDGE_PASSAGE",
            entity_id="passage-abc-123",
            action="WITHDRAW",
            reason="Thông tin không còn chính xác sau cập nhật firmware",
            requested_by="admin@songnhat.vn",
        )
        assert entry["id"] is not None
        assert entry["entity_type"] == "KNOWLEDGE_PASSAGE"
        assert entry["entity_id"] == "passage-abc-123"
        assert entry["action"] == "WITHDRAW"
        assert entry["status"] == "COMPLETED"

        # Có thể tra cứu lại
        fetched = get_ledger_entry(entry["id"])
        assert fetched is not None
        assert fetched["id"] == entry["id"]

    def test_invalidation_completes_within_sla(self):
        """invalidated_at phải <= sla_deadline_at (SLA 5 phút)."""
        from app.services.deletion_ledger_service import request_deletion

        entry = request_deletion(
            entity_type="DOCUMENT",
            entity_id="doc-sla-test",
            action="DELETE_REQUEST",
            reason="Yêu cầu xóa dữ liệu từ khách hàng theo GDPR",
            requested_by="manager@songnhat.vn",
        )
        assert entry["invalidated_at"] is not None
        assert entry["sla_met"] is True

        invalidated_at = datetime.fromisoformat(entry["invalidated_at"])
        sla_deadline = datetime.fromisoformat(entry["sla_deadline_at"])
        requested_at = datetime.fromisoformat(entry["requested_at"])

        # Thời gian xử lý phải < 5 phút
        elapsed = (invalidated_at - requested_at).total_seconds()
        assert elapsed < 300, f"Thời gian invalidation {elapsed}s vượt SLA 300s"
        assert invalidated_at <= sla_deadline, (
            f"SLA vi phạm: invalidated_at={invalidated_at} > sla_deadline={sla_deadline}"
        )

    def test_source_revoked_in_revocation_repository(self):
        """Sau khi request_deletion, source phải bị chặn ở revocation_repository."""
        from app.repositories import revocation_repository
        from app.services.deletion_ledger_service import request_deletion

        entity_id = "passage-to-revoke-xyz"
        assert not revocation_repository.is_source_revoked(entity_id), (
            "Source chưa được revoke nhưng đã bị đánh dấu — test isolation lỗi"
        )

        request_deletion(
            entity_type="KNOWLEDGE_PASSAGE",
            entity_id=entity_id,
            action="WITHDRAW",
            reason="Thu hồi tài liệu theo lệnh của ban kỹ thuật",
            requested_by="admin@songnhat.vn",
        )

        assert revocation_repository.is_source_revoked(entity_id), (
            f"Source '{entity_id}' phải bị revoke sau khi request_deletion"
        )

    def test_invalid_entity_type_raises(self):
        from app.services.deletion_ledger_service import request_deletion

        with pytest.raises(ValueError, match="entity_type"):
            request_deletion(
                entity_type="INVALID_TYPE",
                entity_id="something",
                action="WITHDRAW",
                reason="Test invalid entity type",
                requested_by="admin@test.vn",
            )

    def test_invalid_action_raises(self):
        from app.services.deletion_ledger_service import request_deletion

        with pytest.raises(ValueError, match="action"):
            request_deletion(
                entity_type="DOCUMENT",
                entity_id="doc-123",
                action="INVALID_ACTION",
                reason="Test invalid action",
                requested_by="admin@test.vn",
            )

    def test_customer_data_deletion_request(self):
        """Luồng xóa dữ liệu khách hàng."""
        from app.repositories import revocation_repository
        from app.services.deletion_ledger_service import request_deletion

        entry = request_deletion(
            entity_type="CUSTOMER_DATA",
            entity_id="customer-cpl-456",
            action="DELETE_REQUEST",
            reason="Khách hàng yêu cầu xóa toàn bộ dữ liệu cá nhân (GDPR Art.17)",
            requested_by="manager@songnhat.vn",
            audit_metadata={"gdpr_request_id": "GDPR-2026-001", "ticket": "CRM-99"},
        )
        assert entry["status"] == "COMPLETED"
        assert entry["audit_metadata"]["gdpr_request_id"] == "GDPR-2026-001"
        assert revocation_repository.is_source_revoked("customer-cpl-456")

    def test_list_ledger_entries(self):
        """list_ledger_entries phải trả về tất cả entries đã tạo."""
        from app.services.deletion_ledger_service import list_ledger_entries, request_deletion

        for i in range(3):
            request_deletion(
                entity_type="TICKET",
                entity_id=f"ticket-list-test-{i}",
                action="TOMBSTONE",
                reason=f"Tombstone test entry {i}",
                requested_by="admin@test.vn",
            )

        entries = list_ledger_entries()
        assert len(entries) >= 3

        entries_ticket = list_ledger_entries(entity_type="TICKET")
        assert len(entries_ticket) >= 3

        entries_completed = list_ledger_entries(status="COMPLETED")
        for e in entries_completed:
            assert e["status"] == "COMPLETED"


# ===========================================================================
# 4. docker-compose.yml structure tests
# ===========================================================================

class TestDockerCompose:
    """docker-compose.yml phải khai báo đủ 4 service, volume và CAMUNDA_URL."""

    @pytest.fixture(scope="class")
    def compose_content(self):
        assert DOCKER_COMPOSE.exists(), f"Không tìm thấy: {DOCKER_COMPOSE}"
        return DOCKER_COMPOSE.read_text(encoding="utf-8")

    def test_has_4_main_services(self, compose_content):
        for service in ["db:", "camunda:", "backend:", "frontend:"]:
            assert service in compose_content, f"Service '{service}' thiếu trong docker-compose.yml"

    def test_db_service_has_pgdata_volume(self, compose_content):
        assert "pgdata" in compose_content

    def test_camunda_service_has_port(self, compose_content):
        assert "8088" in compose_content or "CAMUNDA_PORT" in compose_content

    def test_camunda_has_bpmn_mount(self, compose_content):
        assert "ticket-triage.bpmn" in compose_content

    def test_backend_has_camunda_url(self, compose_content):
        assert "CAMUNDA_URL" in compose_content
        assert "camunda:8080" in compose_content

    def test_backend_depends_on_db_and_camunda(self, compose_content):
        # Tìm phần backend service
        backend_start = compose_content.find("  backend:")
        backend_block = compose_content[backend_start:backend_start + 1500]
        assert "camunda" in backend_block, "backend phải depends_on camunda"
        assert "db" in backend_block, "backend phải depends_on db"
        assert "service_healthy" in backend_block

    def test_frontend_has_healthcheck(self, compose_content):
        frontend_start = compose_content.find("  frontend:")
        frontend_block = compose_content[frontend_start:frontend_start + 800]
        assert "healthcheck" in frontend_block, "frontend phải có healthcheck"

    def test_explicit_network_declared(self, compose_content):
        assert "songnhat-net" in compose_content

    def test_named_volumes_declared(self, compose_content):
        assert "pgdata:" in compose_content
        assert "camunda_data:" in compose_content
        assert "backend_data:" in compose_content

    def test_db_has_backup_mount(self, compose_content):
        assert "./backups" in compose_content or "backups" in compose_content

    def test_camunda_healthcheck(self, compose_content):
        assert "engine-rest/engine" in compose_content

    def test_db_healthcheck(self, compose_content):
        assert "pg_isready" in compose_content

    def test_compose_uses_yaml_import_or_inline(self, compose_content):
        """Camunda config phải nằm trong docker-compose.yml (gộp vào, không dùng extends)."""
        assert "operaton/operaton" in compose_content, (
            "Camunda image 'operaton/operaton' phải được khai báo trực tiếp trong docker-compose.yml"
        )


# ===========================================================================
# 5. Script files tests
# ===========================================================================

class TestScriptFiles:
    """backup_db.sh và restore_db.sh phải tồn tại, có LF line-ending."""

    def test_backup_sh_exists(self):
        assert BACKUP_SH.exists(), f"Không tìm thấy: {BACKUP_SH}"

    def test_restore_sh_exists(self):
        assert RESTORE_SH.exists(), f"Không tìm thấy: {RESTORE_SH}"

    def test_backup_sh_no_crlf(self):
        content = BACKUP_SH.read_bytes()
        assert b"\r\n" not in content, "backup_db.sh có CRLF line-endings — phải dùng LF"

    def test_restore_sh_no_crlf(self):
        content = RESTORE_SH.read_bytes()
        assert b"\r\n" not in content, "restore_db.sh có CRLF line-endings — phải dùng LF"

    def test_backup_sh_has_shebang(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert content.startswith("#!/"), "backup_db.sh phải có shebang line"
        assert "bash" in content.split("\n")[0] or "sh" in content.split("\n")[0]

    def test_restore_sh_has_shebang(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        assert content.startswith("#!/"), "restore_db.sh phải có shebang line"

    def test_backup_sh_has_set_euo(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert "set -euo pipefail" in content, "backup_db.sh phải dùng 'set -euo pipefail'"

    def test_restore_sh_has_set_euo(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        assert "set -euo pipefail" in content, "restore_db.sh phải dùng 'set -euo pipefail'"

    def test_backup_sh_uses_pg_dump(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert "pg_dump" in content

    def test_restore_sh_uses_pg_restore(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        assert "pg_restore" in content or "psql" in content

    def test_backup_sh_has_retention(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert "RETENTION_DAYS" in content, "backup_db.sh phải có logic dọn backup cũ (RETENTION_DAYS)"

    def test_backup_sh_has_checksum(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert "sha256" in content.lower(), "backup_db.sh phải tạo file checksum SHA256"

    def test_restore_sh_has_latest_flag(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        assert "--latest" in content, "restore_db.sh phải hỗ trợ cờ --latest"

    def test_restore_sh_has_yes_flag(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        assert "--yes" in content, "restore_db.sh phải hỗ trợ cờ --yes (non-interactive)"

    def test_restore_sh_measures_elapsed_time(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        assert "ELAPSED" in content, "restore_db.sh phải đo thời gian phục hồi (ELAPSED)"

    def test_restore_sh_has_health_check(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        # Must check at least one main table after restore
        assert any(t in content for t in ["knowledge_passages", "deletion_ledgers", "users", "tickets"]), (
            "restore_db.sh phải có health check query sau restore"
        )

    def test_restore_sh_has_rto_check(self):
        content = RESTORE_SH.read_text(encoding="utf-8")
        # 4 hours = 14400 seconds
        assert "14400" in content, "restore_db.sh phải kiểm tra RTO < 4h (14400s)"

    def test_backup_sh_has_docker_exec_mode(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert "docker exec" in content, "backup_db.sh phải hỗ trợ docker exec mode"

    def test_backup_sh_has_direct_mode(self):
        content = BACKUP_SH.read_text(encoding="utf-8")
        assert "DATABASE_URL" in content or "PGHOST" in content, (
            "backup_db.sh phải hỗ trợ direct pg_dump qua DATABASE_URL/PGHOST"
        )


# ===========================================================================
# 6. DR Drill documentation test
# ===========================================================================

class TestDRDrillDocument:
    """disaster-recovery-drill.md phải tồn tại và chứa các nội dung quan trọng."""

    @pytest.fixture(scope="class")
    def doc_content(self):
        assert DR_DRILL_DOC.exists(), f"Không tìm thấy: {DR_DRILL_DOC}"
        return DR_DRILL_DOC.read_text(encoding="utf-8")

    def test_dr_drill_exists(self):
        assert DR_DRILL_DOC.exists()

    def test_doc_mentions_rpo(self, doc_content):
        assert "RPO" in doc_content

    def test_doc_mentions_rto(self, doc_content):
        assert "RTO" in doc_content

    def test_doc_mentions_4_containers(self, doc_content):
        for svc in ["songnhat-db", "songnhat-camunda", "songnhat-backend", "songnhat-frontend"]:
            assert svc in doc_content, f"Tài liệu DR Drill thiếu tên container '{svc}'"

    def test_doc_mentions_sla_5_minutes(self, doc_content):
        assert "5 phút" in doc_content or "5 minutes" in doc_content

    def test_doc_mentions_deletion_ledgers(self, doc_content):
        assert "deletion_ledgers" in doc_content

    def test_doc_mentions_backup_sh(self, doc_content):
        assert "backup_db.sh" in doc_content

    def test_doc_mentions_restore_sh(self, doc_content):
        assert "restore_db.sh" in doc_content

    def test_doc_mentions_cron(self, doc_content):
        assert "cron" in doc_content.lower() or "cronjob" in doc_content.lower()

    def test_doc_has_drill_steps(self, doc_content):
        """Phải có ít nhất 4 bước trong runbook."""
        step_count = len(re.findall(r"### Bước \d+|^## \d+\.", doc_content, re.MULTILINE))
        assert step_count >= 4, f"DR Drill cần ít nhất 4 bước runbook, chỉ tìm thấy {step_count}"

    def test_doc_has_result_table(self, doc_content):
        """Phải có bảng kết quả đo thời gian."""
        assert "RTO" in doc_content
        # Bảng markdown thường có |
        assert "|" in doc_content


# ===========================================================================
# 7. Integration smoke test: schema files consistency
# ===========================================================================

class TestSchemaConsistency:
    """Kiểm tra tính nhất quán giữa các file schema."""

    def test_deletion_ledgers_in_all_sql_files(self):
        """deletion_ledgers phải xuất hiện trong tất cả 3 file SQL."""
        files = [SCHEMA_SQL, MIGRATION_001, MIGRATION_004]
        for f in files:
            assert f.exists(), f"File không tồn tại: {f}"
            content = f.read_text(encoding="utf-8")
            assert "deletion_ledgers" in content, (
                f"'deletion_ledgers' thiếu trong {f.name}"
            )

    def test_sla_5_minutes_consistent(self):
        """Tất cả các file SQL phải dùng INTERVAL '5 minutes'."""
        # schema.sql và 004 phải có
        for f in [SCHEMA_SQL, MIGRATION_004]:
            content = f.read_text(encoding="utf-8")
            assert "5 minutes" in content, (
                f"INTERVAL '5 minutes' thiếu trong {f.name}"
            )

    def test_gitignore_excludes_dump_files(self):
        """backups/ phải bị exclude trong .gitignore."""
        gitignore_root = REPO_ROOT / ".gitignore"
        gitignore_backups = REPO_ROOT / "backups" / ".gitignore"

        found = False
        for gi in [gitignore_root, gitignore_backups]:
            if gi.exists():
                content = gi.read_text(encoding="utf-8")
                if ".dump" in content or "*.dump" in content:
                    found = True
                    break
        assert found, "File *.dump phải bị loại trừ trong .gitignore"
