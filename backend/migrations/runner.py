"""Database Migration & Initialization Runner for SongNhat Copilot (Task CRM-43)."""

import asyncio
import inspect
import logging
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Optional
import uuid

from sqlalchemy import func, select, text

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = MIGRATIONS_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def get_migration_sql(filename: str = "002_enable_pg_trgm_knowledge_passages.sql") -> str:
    """Đọc nội dung file migration SQL."""
    filepath = MIGRATIONS_DIR / filename
    if filepath.exists():
        return filepath.read_text(encoding="utf-8")
    return (
        "CREATE EXTENSION IF NOT EXISTS pg_trgm;\n"
        "CREATE INDEX IF NOT EXISTS idx_knowledge_passages_content_trgm\n"
        "ON knowledge_passages USING gin (passage_content gin_trgm_ops);\n"
    )


# CRM-137: Bản cuối cùng (Migration 012) của hàm đồng bộ hai chiều ai_usage_meters — bổ sung
# estimated_cost_vnd <-> total_cost_vnd. Phải khớp từng ký tự với 012_add_estimated_cost_vnd_budget.sql
# (được khóa bằng unit test backend/tests/test_crm137_schema_sync_011_012.py).
_SYNC_AI_USAGE_METERS_FUNCTION_SQL_012 = """
CREATE OR REPLACE FUNCTION sync_ai_usage_meters_columns()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.id IS NULL THEN
        NEW.id := gen_random_uuid();
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.month_key IS NULL AND NEW.year_month IS NOT NULL THEN
            NEW.month_key := NEW.year_month;
        ELSIF NEW.year_month IS NULL AND NEW.month_key IS NOT NULL THEN
            NEW.year_month := NEW.month_key;
        END IF;

        IF COALESCE(NEW.packages_count, 0) = 0 AND COALESCE(NEW.package_count, 0) > 0 THEN
            NEW.packages_count := NEW.package_count;
        ELSIF COALESCE(NEW.package_count, 0) = 0 AND COALESCE(NEW.packages_count, 0) > 0 THEN
            NEW.package_count := NEW.packages_count;
        END IF;

        IF COALESCE(NEW.calls_count, 0) = 0 AND COALESCE(NEW.call_count, 0) > 0 THEN
            NEW.calls_count := NEW.call_count;
        ELSIF COALESCE(NEW.call_count, 0) = 0 AND COALESCE(NEW.calls_count, 0) > 0 THEN
            NEW.call_count := NEW.calls_count;
        END IF;

        IF COALESCE(NEW.hold_packages, 0) = 0 AND COALESCE(NEW.hold_calls, 0) > 0 THEN
            NEW.hold_packages := NEW.hold_calls;
        ELSIF COALESCE(NEW.hold_calls, 0) = 0 AND COALESCE(NEW.hold_packages, 0) > 0 THEN
            NEW.hold_calls := NEW.hold_packages;
        END IF;

        IF COALESCE(NEW.input_tokens_total, 0) = 0 AND COALESCE(NEW.input_tokens, 0) > 0 THEN
            NEW.input_tokens_total := NEW.input_tokens::BIGINT;
        ELSIF COALESCE(NEW.input_tokens, 0) = 0 AND COALESCE(NEW.input_tokens_total, 0) > 0 THEN
            NEW.input_tokens := LEAST(NEW.input_tokens_total, 2147483647)::INTEGER;
        END IF;

        IF COALESCE(NEW.output_tokens_total, 0) = 0 AND COALESCE(NEW.output_tokens, 0) > 0 THEN
            NEW.output_tokens_total := NEW.output_tokens::BIGINT;
        ELSIF COALESCE(NEW.output_tokens, 0) = 0 AND COALESCE(NEW.output_tokens_total, 0) > 0 THEN
            NEW.output_tokens := LEAST(NEW.output_tokens_total, 2147483647)::INTEGER;
        END IF;

        IF COALESCE(NEW.estimated_cost_vnd, 0) = 0 AND COALESCE(NEW.total_cost_vnd, 0) > 0 THEN
            NEW.estimated_cost_vnd := NEW.total_cost_vnd;
        ELSIF COALESCE(NEW.total_cost_vnd, 0) = 0 AND COALESCE(NEW.estimated_cost_vnd, 0) > 0 THEN
            NEW.total_cost_vnd := NEW.estimated_cost_vnd;
        END IF;
    ELSE
        IF NEW.year_month IS DISTINCT FROM OLD.year_month AND NEW.month_key IS NOT DISTINCT FROM OLD.month_key THEN
            NEW.month_key := NEW.year_month;
        ELSIF NEW.month_key IS DISTINCT FROM OLD.month_key AND NEW.year_month IS NOT DISTINCT FROM OLD.year_month THEN
            NEW.year_month := NEW.month_key;
        END IF;

        IF NEW.month_key IS NULL AND NEW.year_month IS NOT NULL THEN
            NEW.month_key := NEW.year_month;
        ELSIF NEW.year_month IS NULL AND NEW.month_key IS NOT NULL THEN
            NEW.year_month := NEW.month_key;
        END IF;

        IF NEW.package_count IS DISTINCT FROM OLD.package_count AND NEW.packages_count IS NOT DISTINCT FROM OLD.packages_count THEN
            NEW.packages_count := NEW.package_count;
        ELSIF NEW.packages_count IS DISTINCT FROM OLD.packages_count AND NEW.package_count IS NOT DISTINCT FROM OLD.package_count THEN
            NEW.package_count := NEW.packages_count;
        END IF;

        IF NEW.call_count IS DISTINCT FROM OLD.call_count AND NEW.calls_count IS NOT DISTINCT FROM OLD.calls_count THEN
            NEW.calls_count := NEW.call_count;
        ELSIF NEW.calls_count IS DISTINCT FROM OLD.calls_count AND NEW.call_count IS NOT DISTINCT FROM OLD.call_count THEN
            NEW.call_count := NEW.calls_count;
        END IF;

        IF NEW.hold_calls IS DISTINCT FROM OLD.hold_calls AND NEW.hold_packages IS NOT DISTINCT FROM OLD.hold_packages THEN
            NEW.hold_packages := NEW.hold_calls;
        ELSIF NEW.hold_packages IS DISTINCT FROM OLD.hold_packages AND NEW.hold_calls IS NOT DISTINCT FROM OLD.hold_calls THEN
            NEW.hold_calls := NEW.hold_packages;
        END IF;

        IF NEW.input_tokens IS DISTINCT FROM OLD.input_tokens AND NEW.input_tokens_total IS NOT DISTINCT FROM OLD.input_tokens_total THEN
            NEW.input_tokens_total := NEW.input_tokens::BIGINT;
        ELSIF NEW.input_tokens_total IS DISTINCT FROM OLD.input_tokens_total AND NEW.input_tokens IS NOT DISTINCT FROM OLD.input_tokens THEN
            NEW.input_tokens := LEAST(NEW.input_tokens_total, 2147483647)::INTEGER;
        END IF;

        IF NEW.output_tokens IS DISTINCT FROM OLD.output_tokens AND NEW.output_tokens_total IS NOT DISTINCT FROM OLD.output_tokens_total THEN
            NEW.output_tokens_total := NEW.output_tokens::BIGINT;
        ELSIF NEW.output_tokens_total IS DISTINCT FROM OLD.output_tokens_total AND NEW.output_tokens IS NOT DISTINCT FROM OLD.output_tokens THEN
            NEW.output_tokens := LEAST(NEW.output_tokens_total, 2147483647)::INTEGER;
        END IF;

        IF NEW.estimated_cost_vnd IS DISTINCT FROM OLD.estimated_cost_vnd AND NEW.total_cost_vnd IS NOT DISTINCT FROM OLD.total_cost_vnd THEN
            NEW.total_cost_vnd := NEW.estimated_cost_vnd;
        ELSIF NEW.total_cost_vnd IS DISTINCT FROM OLD.total_cost_vnd AND NEW.estimated_cost_vnd IS NOT DISTINCT FROM OLD.estimated_cost_vnd THEN
            NEW.estimated_cost_vnd := NEW.total_cost_vnd;
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


async def seed_default_knowledge_data(db: Any) -> None:
    """Tự động nạp bộ dữ liệu kỹ thuật chuẩn (Motors & Drives) nếu bảng knowledge_passages đang trống."""
    try:
        try:
            from models import Category, KnowledgePassage, Product
        except ImportError:
            from backend.models import Category, KnowledgePassage, Product

        # Kiểm tra số lượng bản ghi hiện có
        count_stmt = select(func.count(KnowledgePassage.id))
        count_res = db.execute(count_stmt)
        if inspect.isawaitable(count_res):
            count_res = await count_res
        total_passages = count_res.scalar() or 0
        if total_passages > 0:
            return

        logger.info("Bảng knowledge_passages đang trống. Bắt đầu seed bộ dữ liệu tri thức kỹ thuật chuẩn...")

        # 1. Khởi tạo danh mục sản phẩm (MOTORS và DRIVES)
        prod_map: dict[str, Product] = {}
        defaults = [
            ("MOTORS", "Động cơ (Motors)", "Động cơ điện hạ thế, trung thế và servo SongNhat / ABB."),
            ("DRIVES", "Biến tần (Drives)", "Biến tần công nghiệp và bộ điều khiển truyền động SongNhat / ABB."),
        ]
        for code, name, desc in defaults:
            p_stmt = select(Product).where(func.upper(Product.code) == code)
            p_res = db.execute(p_stmt)
            if inspect.isawaitable(p_res):
                p_res = await p_res
            prod = p_res.scalars().first() if hasattr(p_res, "scalars") else None
            if not prod:
                prod = Product(code=code, name=name, description=desc)
                db.add(prod)
                flush_res = db.flush()
                if inspect.isawaitable(flush_res):
                    await flush_res
            prod_map[code] = prod

        # 2. Khởi tạo danh mục nghiệp vụ
        cat_defaults = [
            ("DOCUMENT_REQUEST", "Yêu cầu tài liệu", "Cung cấp tài liệu, sơ đồ đấu nối và hướng dẫn vận hành."),
            ("SERVICE_PROGRESS", "Tiến độ dịch vụ", "Theo dõi tiến độ sửa chữa, bảo hành thiết bị."),
            ("TECHNICAL_ESCALATION", "Chuyển cấp kỹ thuật", "Xử lý sự cố lỗi kỹ thuật, cảnh báo bất thường."),
        ]
        for cat_code, cat_name, cat_desc in cat_defaults:
            c_stmt = select(Category).where(func.upper(Category.code) == cat_code)
            c_res = db.execute(c_stmt)
            if inspect.isawaitable(c_res):
                c_res = await c_res
            cat = c_res.scalars().first() if hasattr(c_res, "scalars") else None
            if not cat:
                cat = Category(code=cat_code, name=cat_name, description=cat_desc)
                db.add(cat)
                flush_res = db.flush()
                if inspect.isawaitable(flush_res):
                    await flush_res

        now = datetime.now(timezone.utc)
        motors_id = prod_map["MOTORS"].id
        drives_id = prod_map["DRIVES"].id

        # 3. Danh sách các đoạn trích kỹ thuật chuẩn đã phê duyệt
        seed_passages = [
            # --- DRIVES PASSAGES ---
            KnowledgePassage(
                product_id=drives_id,
                document_name="Tài liệu Hướng dẫn Xử lý Lỗi Biến tần SongNhat SN-G120",
                document_code="SN-G120-ERR-01",
                section_number="5.2",
                section_name="Mã lỗi phần cứng và quá dòng",
                page_number=142,
                passage_content=(
                    "Mã lỗi F0022 (Powerstack Fault / Quá dòng phần cứng): Xuất hiện khi "
                    "có dòng ngắn mạch tại IGBT, chạm đất đầu ra động cơ hoặc thời gian "
                    "tăng tốc (P1120) cài đặt quá ngắn so với quán tính tải."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="technical-lead@songnhat.vn",
                passage_metadata={"version": "v2.4", "doc_version": "v2.4", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="Sổ tay Bảo trì & Chẩn đoán Sự cố Truyền động Điện",
                document_code="SOP-MAINT-DRV-02",
                section_number="3.4",
                section_name="Quy trình đo cách điện và thông số tăng tốc",
                page_number=58,
                passage_content=(
                    "Khi lỗi F0022 xảy ra trong quá trình tăng tốc: (1) Kiểm tra cách điện "
                    "cáp động cơ bằng đồng hồ Megohmmeter; (2) Kéo dài thời gian tăng tốc "
                    "P1120; (3) Kiểm tra công suất định mức giữa biến tần và động cơ."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="technical-lead@songnhat.vn",
                passage_metadata={"version": "Rev. C (2024)", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="Quy trình Thu thập Dữ kiện Kỹ thuật SongNhat (SOP-TECH-04)",
                document_code="SOP-TECH-04",
                section_number="2.1",
                section_name="Thu thập dữ liệu lỗi biến tần ngắt mạch",
                page_number=12,
                passage_content=(
                    "Đối với các lỗi ngắt mạch phần cứng trên biến tần, nhân viên hỗ trợ "
                    "cần thu thập Mã Serial (S/N), Phiên bản Firmware, thông số dòng điện "
                    "tại thời điểm ngắt (r0027) và ảnh chụp nhãn động cơ."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="qa-engineer@songnhat.vn",
                passage_metadata={"version": "v1.2", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="Hướng dẫn cài đặt biến tần SD700",
                document_code="SD700-UM-V3",
                section_number="4.2",
                section_name="Cài đặt thông số PID",
                page_number=45,
                passage_content=(
                    "Để cài đặt PID cho ứng dụng bơm: P=2.0, I=0.5, D=0.1. "
                    "Điều chỉnh tăng P nếu hệ thống phản hồi chậm. Giảm I nếu hệ thống dao động."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="drives-specialist@songnhat.vn",
                passage_metadata={"version": "v3.0", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="Hướng dẫn cài đặt biến tần SD700",
                document_code="SD700-UM-V3",
                section_number="5.1",
                section_name="Bảo vệ quá dòng",
                page_number=62,
                passage_content=(
                    "Lỗi OC (Over Current) E001: Kiểm tra (1) tải cơ khí có bị kẹt không, "
                    "(2) cáp động lực đủ tiết diện, (3) cài đặt current limit tại P3.05 "
                    "không vượt 150% định mức."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="drives-specialist@songnhat.vn",
                passage_metadata={"version": "v3.0", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="Tài liệu Hướng dẫn Vận hành & Cài đặt Biến tần SongNhat SN-G120",
                document_code="SN-G120-MAN-01",
                section_number="2.2",
                section_name="Sơ đồ đấu nối mạch động lực và điều khiển",
                page_number=15,
                passage_content=(
                    "Sơ đồ đấu nối mạch động lực và điều khiển: Chân DI0-DI3 nhận tín hiệu "
                    "kích hoạt RUN/STOP, cổng RS485 hỗ trợ giao thức Modbus RTU cho PLC."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="technical-lead@songnhat.vn",
                passage_metadata={"version": "v1.5", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="ABB ACS580 General Purpose Drives Firmware Manual",
                document_code="3AXD50000016097",
                section_number="7.3",
                section_name="Fault Tracing — Overcurrent (2310) & Overvoltage (3210)",
                page_number=312,
                passage_content=(
                    "Fault 2310 (Overcurrent): Output current exceeds internal trip limit. "
                    "Check motor load, acceleration ramp time (parameter 23.12), motor cable insulation, "
                    "and verify motor nameplate data in group 99."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="drives-specialist@songnhat.vn",
                passage_metadata={"version": "FW v2.14", "language": "EN"},
            ),
            KnowledgePassage(
                product_id=drives_id,
                document_name="ABB ACS580 Hardware & Safety Installation Manual",
                document_code="3AXD50000018826",
                section_number="2.1",
                section_name="Electrical Safety & Enclosure Fire Hazard Prevention",
                page_number=19,
                passage_content=(
                    "WARNING: Isolate main power and wait 5 minutes for DC link capacitors to discharge "
                    "before opening the drive cabinet. Smoke or burning odor indicates immediate power "
                    "disconnect and hazard escalation."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="safety-officer@songnhat.vn",
                passage_metadata={"version": "Rev. K (2025)", "language": "EN"},
            ),

            # --- MOTORS PASSAGES ---
            KnowledgePassage(
                product_id=motors_id,
                document_name="ABB M2BAX Low Voltage Cast Iron Motors Manual",
                document_code="3GZF500730-87",
                section_number="4.2",
                section_name="Electrical Connection & Starting Troubleshooting",
                page_number=28,
                passage_content=(
                    "If an ABB M2BAX 3-phase motor fails to start after 380V power is applied, "
                    "verify phase-to-phase voltage balance (tolerance ±5%), inspect thermal overload "
                    "relay trip state, and confirm star/delta terminal link configuration."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="technical-lead@songnhat.vn",
                passage_metadata={"version": "Rev. G (2025)", "language": "EN"},
            ),
            KnowledgePassage(
                product_id=motors_id,
                document_name="ABB M2BAX Bearing Lubrication & Maintenance Guide",
                document_code="3GZF500730-92",
                section_number="6.1",
                section_name="Bearing Temperature & Vibration Limits",
                page_number=41,
                passage_content=(
                    "Maximum continuous bearing housing temperature for M2BAX 90L frame motors "
                    "must not exceed 95°C under rated load. Abnormal noise or vibration above 2.8 mm/s "
                    "requires immediate shaft alignment and grease interval verification."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="technical-lead@songnhat.vn",
                passage_metadata={"version": "Rev. E (2024)", "language": "EN"},
            ),
            KnowledgePassage(
                product_id=motors_id,
                document_name="Catalog động cơ Servo SM Series",
                document_code="SM-CAT-V2",
                section_number="3.1",
                section_name="Thông số vận hành và tần số",
                page_number=18,
                passage_content=(
                    "Dải tần số hoạt động bình thường: 5–60Hz. Tại tần số dưới 5Hz có thể "
                    "xuất hiện rung động do mô-men không ổn định. Tăng ramp time lên tối thiểu "
                    "5 giây để giảm rung."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="knowledge_steward@songnhat.vn",
                passage_metadata={"version": "Rev. 2", "language": "VI"},
            ),
            KnowledgePassage(
                product_id=motors_id,
                document_name="Catalog động cơ Servo SM Series",
                document_code="SM-CAT-V2",
                section_number="6.3",
                section_name="Bảo vệ nhiệt độ",
                page_number=89,
                passage_content=(
                    "Bảo vệ quá nhiệt kích hoạt tại 155°C (Class F). Nhiệt độ môi trường tối đa cho phép: "
                    "40°C. Trên 40°C cần giảm tải 2%/°C. Fault nhấp nháy 3 lần = lỗi thermal overload."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="knowledge_steward@songnhat.vn",
                passage_metadata={"version": "Rev. 2", "language": "VI"},
            ),

            # --- DRAFT RECORD (is_approved=False) để kiểm tra bộ lọc an toàn ---
            KnowledgePassage(
                product_id=drives_id,
                document_name="Bản thảo nội bộ Chưa phê duyệt — SongNhat Testing",
                document_code="DRAFT-TEST-99",
                section_number="9.9",
                section_name="Ghi chú thử nghiệm nội bộ",
                page_number=1,
                passage_content="Ghi chú thử nghiệm nội bộ chưa phê duyệt — Tuyệt đối không được xuất hiện trong citations.",
                is_approved=False,
                passage_metadata={"version": "draft-0.1"},
            ),
        ]

        db.add_all(seed_passages)
        c_res = db.commit()
        if inspect.isawaitable(c_res):
            await c_res
        logger.info("Đã seed thành công %d bản ghi tri thức kỹ thuật vào CSDL.", len(seed_passages))
    except Exception as exc:
        logger.warning("Không thể seed dữ liệu mẫu vào knowledge_passages: %s", exc)
        if hasattr(db, "rollback"):
            rb = db.rollback()
            if inspect.isawaitable(rb):
                await rb


async def run_migrations(engine: Any) -> None:
    """Tự động kiểm tra và thực thi migration pg_trgm + GIN index và cấu trúc bảng lúc khởi động app."""
    try:
        try:
            from models import Base
        except ImportError:
            from backend.models import Base

        dialect_name = getattr(engine.dialect, "name", "")
        logger.info("Kiểm tra migration CSDL cho dialect: %s", dialect_name)

        if dialect_name == "postgresql":
            # Tạo bảng nếu chưa có
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

                # Thực thi migration pg_trgm và GIN index
                logger.info("Thực thi migration pg_trgm & GIN index cho PostgreSQL...")
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm;"))
                await conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS idx_knowledge_product "
                        "ON knowledge_passages(product_id);"
                    )
                )
                await conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS idx_knowledge_passages_content_trgm "
                        "ON knowledge_passages USING gin (passage_content gin_trgm_ops);"
                    )
                )
                await conn.execute(
                    text(
                        "DO $$ BEGIN "
                        "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_knowledge_passage_identity') THEN "
                        "ALTER TABLE knowledge_passages ADD CONSTRAINT uq_knowledge_passage_identity "
                        "UNIQUE NULLS NOT DISTINCT (document_code, section_number, page_number, product_id); "
                        "END IF; END $$;"
                    )
                )

                # CRM-42 / CRM-150 (WP-02): Đảm bảo tạo đủ 4 bảng ingestion trên PostgreSQL
                logger.info("Thực thi migration WP-02 ingestion: run_ingestion_batches, import_quarantine, case_events, customer_product_links...")
                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS run_ingestion_batches ("
                    "    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    batch_id          VARCHAR(255) NOT NULL,"
                    "    source_file       VARCHAR(255) NOT NULL,"
                    "    import_type       VARCHAR(20)  NOT NULL DEFAULT 'increment',"
                    "    started_at        TIMESTAMPTZ  NOT NULL,"
                    "    finished_at       TIMESTAMPTZ,"
                    "    total_rows        INTEGER      NOT NULL DEFAULT 0,"
                    "    accepted_rows     INTEGER      NOT NULL DEFAULT 0,"
                    "    quarantined_rows  INTEGER      NOT NULL DEFAULT 0,"
                    "    inserted_rows     INTEGER      NOT NULL DEFAULT 0,"
                    "    reconciliation_ok BOOLEAN      NOT NULL DEFAULT FALSE,"
                    "    created_at        TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    CONSTRAINT uq_ingestion_batch UNIQUE (batch_id, source_file),"
                    "    CONSTRAINT chk_ingestion_import_type CHECK (import_type IN ('snapshot', 'increment', 'tombstone'))"
                    ");"
                ))
                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS import_quarantine ("
                    "    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    batch_id          VARCHAR(255) NOT NULL,"
                    "    source_file       VARCHAR(255) NOT NULL,"
                    "    import_type       VARCHAR(20)  NOT NULL DEFAULT 'increment',"
                    "    row_index         INTEGER      NOT NULL,"
                    "    source_key        VARCHAR(255) NOT NULL,"
                    "    quarantine_reason VARCHAR(50)  NOT NULL,"
                    "    errors            JSONB        NOT NULL DEFAULT '[]'::JSONB,"
                    "    raw_row           JSONB        NOT NULL DEFAULT '{}'::JSONB,"
                    "    quarantined_at    TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    tombstone_reason  VARCHAR(500),"
                    "    authorized_by     VARCHAR(150),"
                    "    is_tombstone      BOOLEAN      NOT NULL DEFAULT FALSE,"
                    "    CONSTRAINT uq_quarantine_entry UNIQUE (batch_id, source_file, row_index),"
                    "    CONSTRAINT chk_quarantine_reason CHECK (quarantine_reason IN ("
                    "        'SCHEMA_VIOLATION', 'MISSING_REQUIRED_FIELD', 'STALE_VERSION', 'DUPLICATE_KEY',"
                    "        'IDENTITY_CONFLICT', 'INVALID_PROVENANCE', 'TOMBSTONE', 'UNKNOWN'"
                    "    ))"
                    ");"
                ))
                for ddl_wp02_quarantine_idx in (
                    "CREATE INDEX IF NOT EXISTS idx_quarantine_source_file ON import_quarantine(source_file);",
                    "CREATE INDEX IF NOT EXISTS idx_quarantine_batch_id ON import_quarantine(batch_id, source_file);",
                    "CREATE INDEX IF NOT EXISTS idx_quarantine_source_key ON import_quarantine(source_key);",
                    "CREATE INDEX IF NOT EXISTS idx_quarantine_reason ON import_quarantine(quarantine_reason);",
                ):
                    await conn.execute(text(ddl_wp02_quarantine_idx))

                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS case_events ("
                    "    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    event_id           VARCHAR(100) NOT NULL,"
                    "    case_key           VARCHAR(100) NOT NULL,"
                    "    account_key        VARCHAR(100) NOT NULL,"
                    "    product_code       VARCHAR(50)  NOT NULL,"
                    "    serial_number      VARCHAR(150),"
                    "    event_author_role  VARCHAR(50)  NOT NULL,"
                    "    original_text      TEXT         NOT NULL,"
                    "    event_time         TIMESTAMPTZ  NOT NULL,"
                    "    is_customer_report BOOLEAN      NOT NULL DEFAULT FALSE,"
                    "    batch_id           VARCHAR(255) NOT NULL,"
                    "    record_version     INTEGER      NOT NULL DEFAULT 1,"
                    "    owner              VARCHAR(150) NOT NULL,"
                    "    access_label       VARCHAR(20)  NOT NULL DEFAULT 'INTERNAL',"
                    "    permitted_audience TEXT         NOT NULL,"
                    "    created_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    CONSTRAINT uq_case_event_id UNIQUE (event_id),"
                    "    CONSTRAINT chk_case_event_product CHECK (product_code IN ('MOTORS', 'DRIVES')),"
                    "    CONSTRAINT chk_case_event_access_label CHECK (access_label IN ('INTERNAL', 'RESTRICTED', 'PUBLIC'))"
                    ");"
                ))
                for ddl_wp02_ce_idx in (
                    "CREATE INDEX IF NOT EXISTS idx_case_events_case_key ON case_events(case_key);",
                    "CREATE INDEX IF NOT EXISTS idx_case_events_account_key ON case_events(account_key);",
                    "CREATE INDEX IF NOT EXISTS idx_case_events_product_code ON case_events(product_code);",
                ):
                    await conn.execute(text(ddl_wp02_ce_idx))

                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS customer_product_links ("
                    "    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    link_id            VARCHAR(100) NOT NULL,"
                    "    account_key        VARCHAR(100),"
                    "    product_code       VARCHAR(50)  NOT NULL,"
                    "    serial_number      VARCHAR(150),"
                    "    link_status        VARCHAR(20)  NOT NULL,"
                    "    confidence_score   NUMERIC(4,3) NOT NULL,"
                    "    link_source        VARCHAR(100) NOT NULL,"
                    "    confirmed_by       VARCHAR(150),"
                    "    confirmed_at       TIMESTAMPTZ,"
                    "    conflict_note      TEXT,"
                    "    batch_id           VARCHAR(255) NOT NULL,"
                    "    record_version     INTEGER      NOT NULL DEFAULT 1,"
                    "    owner              VARCHAR(150) NOT NULL,"
                    "    access_label       VARCHAR(20)  NOT NULL DEFAULT 'INTERNAL',"
                    "    permitted_audience TEXT         NOT NULL,"
                    "    created_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    CONSTRAINT uq_customer_product_link_id UNIQUE (link_id),"
                    "    CONSTRAINT chk_cpl_product CHECK (product_code IN ('MOTORS', 'DRIVES')),"
                    "    CONSTRAINT chk_cpl_link_status CHECK (link_status IN ('approved', 'pending_review', 'conflicted', 'rejected')),"
                    "    CONSTRAINT chk_cpl_access_label CHECK (access_label IN ('INTERNAL', 'RESTRICTED', 'PUBLIC'))"
                    ");"
                ))
                for ddl_wp02_cpl_idx in (
                    "CREATE INDEX IF NOT EXISTS idx_cpl_account_key ON customer_product_links(account_key);",
                    "CREATE INDEX IF NOT EXISTS idx_cpl_link_status ON customer_product_links(link_status);",
                ):
                    await conn.execute(text(ddl_wp02_cpl_idx))
                # CRM-60: normalize approval status constraint and ensure audit table exists.
                await conn.execute(text("ALTER TABLE copilot_packages DROP CONSTRAINT IF EXISTS chk_copilot_approval_status"))
                await conn.execute(text(
                    "ALTER TABLE copilot_packages ADD CONSTRAINT chk_copilot_approval_status "
                    "CHECK (UPPER(approval_status) IN ('PENDING', 'APPROVED', 'REJECTED'))"
                ))
                # CRM-67: ensure missing copilot_packages columns exist if table was created with older schema
                await conn.execute(text("ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS intent VARCHAR(50);"))
                await conn.execute(text("ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS next_step TEXT;"))
                await conn.execute(text("ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS draft TEXT;"))
                await conn.execute(text("ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS draft_response TEXT;"))
                # CRM-61: add telemetry, grounding, and budget hold columns safely.
                for ddl in (
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS model_version VARCHAR(100)",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS prompt_version VARCHAR(100)",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS token_usage JSONB DEFAULT '{}'::jsonb",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS latency_ms DOUBLE PRECISION",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS package_status VARCHAR(30) DEFAULT 'COMPLETED'",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS hold_reason TEXT",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS grounding_score DOUBLE PRECISION",
                ):
                    await conn.execute(text(ddl))

                # CRM-63 / SEC-04: Migration 005 — deletion_ledgers (idempotent)
                logger.info("Thực thi migration 005: deletion_ledgers...")
                _deletion_ledgers_sql = (
                    "CREATE TABLE IF NOT EXISTS deletion_ledgers ("
                    "    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    entity_type     VARCHAR(50)  NOT NULL,"
                    "    entity_id       VARCHAR(255) NOT NULL,"
                    "    action          VARCHAR(30) NOT NULL,"
                    "    reason          TEXT        NOT NULL,"
                    "    requested_by    VARCHAR(255) NOT NULL,"
                    "    requested_at    TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    sla_deadline_at TIMESTAMPTZ  NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '5 minutes'),"
                    "    invalidated_at  TIMESTAMPTZ,"
                    "    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING',"
                    "    audit_metadata  JSONB       NOT NULL DEFAULT '{}'::JSONB,"
                    "    CONSTRAINT chk_deletion_entity_type"
                    "        CHECK (entity_type IN ('DOCUMENT', 'KNOWLEDGE_PASSAGE', 'CUSTOMER_DATA', 'TICKET')),"
                    "    CONSTRAINT chk_deletion_action"
                    "        CHECK (action IN ('WITHDRAW', 'DELETE_REQUEST', 'TOMBSTONE')),"
                    "    CONSTRAINT chk_deletion_status"
                    "        CHECK (status IN ('PENDING', 'COMPLETED', 'FAILED'))"
                    ");"
                )
                await conn.execute(text(_deletion_ledgers_sql))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_deletion_entity "
                    "ON deletion_ledgers(entity_type, entity_id);"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_deletion_status "
                    "ON deletion_ledgers(status);"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_deletion_requested_at "
                    "ON deletion_ledgers(requested_at);"
                ))

                # CRM-91 / SEC-04: Migration 006 — revoked_tokens & revoked_entities (idempotent)
                logger.info("Thực thi migration 006: revoked_tokens & revoked_entities...")
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS revoked_tokens ("
                    "    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    token_hash  VARCHAR(128) NOT NULL UNIQUE,"
                    "    revoked_at  TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    expires_at  TIMESTAMPTZ"
                    ");"
                ))
                await conn.execute(text(
                    "ALTER TABLE revoked_tokens ADD COLUMN IF NOT EXISTS token_hash VARCHAR(128);"
                ))
                await conn.execute(text(
                    "ALTER TABLE revoked_tokens ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;"
                ))
                await conn.execute(text(
                    "DO $$ BEGIN "
                    "IF EXISTS (SELECT 1 FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'revoked_tokens' AND column_name = 'token') THEN "
                    "EXECUTE 'UPDATE revoked_tokens SET token_hash = encode(digest(token, ''sha256''), ''hex'') WHERE token_hash IS NULL AND token IS NOT NULL'; "
                    "EXECUTE 'ALTER TABLE revoked_tokens ALTER COLUMN token DROP NOT NULL'; "
                    "END IF; END $$;"
                ))
                await conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_revoked_tokens_token_hash "
                    "ON revoked_tokens(token_hash);"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires_at "
                    "ON revoked_tokens(expires_at);"
                ))
                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS revoked_entities ("
                    "    id                   UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    target_type          VARCHAR(20)  NOT NULL,"
                    "    target_id            VARCHAR(255) NOT NULL,"
                    "    reason               TEXT         NOT NULL DEFAULT 'Administrative revocation',"
                    "    revoked_at           TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    cache_cleanup_due_at TIMESTAMPTZ  NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '5 minutes'),"
                    "    cache_cleaned        BOOLEAN      NOT NULL DEFAULT FALSE,"
                    "    cache_cleaned_at     TIMESTAMPTZ,"
                    "    CONSTRAINT chk_revoked_entity_target_type"
                    "        CHECK (target_type IN ('user', 'source', 'case')),"
                    "    CONSTRAINT uq_revoked_entity_target"
                    "        UNIQUE (target_type, target_id)"
                    ");"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_revoked_entities_lookup "
                    "ON revoked_entities(target_type, target_id);"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_revoked_entities_revoked_at "
                    "ON revoked_entities(revoked_at);"
                ))

                # CRM-92 / REV 02, 04, 05, 07: Migration 007 — approval lifecycle & outcome columns
                logger.info("Thực thi migration 007: approval lifecycle & outcome_status...")
                await conn.execute(text(
                    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS intended_recipient VARCHAR(255);"
                ))
                for ddl_007 in (
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS intended_recipient VARCHAR(255)",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS approved_text_hash VARCHAR(128)",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS source_versions JSONB NOT NULL DEFAULT '{}'::jsonb",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS policy_version VARCHAR(100)",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS approval_expires_at TIMESTAMPTZ",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS invalidation_reason TEXT",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS outcome_status VARCHAR(50) NOT NULL DEFAULT 'draft'",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS outcome_evidence JSONB NOT NULL DEFAULT '{}'::jsonb",
                ):
                    await conn.execute(text(ddl_007))
                await conn.execute(text(
                    "ALTER TABLE copilot_packages DROP CONSTRAINT IF EXISTS chk_copilot_outcome_status"
                ))
                await conn.execute(text(
                    "ALTER TABLE copilot_packages ADD CONSTRAINT chk_copilot_outcome_status "
                    "CHECK (outcome_status IN ("
                    "'draft', 'approved', 'exported', 'action_reported', 'action_verified', "
                    "'awaiting_customer', 'customer_confirmed_resolved', 'administratively_closed', 'reopened'"
                    "))"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_copilot_outcome_status ON copilot_packages(outcome_status);"
                ))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_copilot_approval_expires_at ON copilot_packages(approval_expires_at);"
                ))

                # CRM-96: Migration 008 — persist HOLD reason code, manual fallback, and procedural whitelist metadata
                logger.info("Thực thi migration 008: hold_reason_code, manual_fallback & procedural_metadata...")
                for ddl_008 in (
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS hold_reason_code VARCHAR(100)",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS manual_fallback JSONB",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS procedural_metadata JSONB",
                ):
                    await conn.execute(text(ddl_008))

                # CRM-106 / OPS 06: Migration 009 — durable monthly & per-package AI usage meters (idempotent)
                logger.info("Thực thi migration 009: ai_usage_meters & ai_package_usage_meters...")
                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS ai_usage_meters ("
                    "    id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    year_month          VARCHAR(7)   NOT NULL UNIQUE,"
                    "    package_count       INTEGER      NOT NULL DEFAULT 0,"
                    "    call_count          INTEGER      NOT NULL DEFAULT 0,"
                    "    total_calls         INTEGER      NOT NULL DEFAULT 0,"
                    "    success_calls       INTEGER      NOT NULL DEFAULT 0,"
                    "    failed_calls        INTEGER      NOT NULL DEFAULT 0,"
                    "    retry_calls         INTEGER      NOT NULL DEFAULT 0,"
                    "    hold_calls          INTEGER      NOT NULL DEFAULT 0,"
                    "    input_tokens        INTEGER      NOT NULL DEFAULT 0,"
                    "    output_tokens       INTEGER      NOT NULL DEFAULT 0,"
                    "    extra_status_counts JSONB        NOT NULL DEFAULT '{}'::jsonb,"
                    "    created_at          TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    CONSTRAINT chk_ai_usage_meters_non_negative CHECK ("
                    "        package_count >= 0 AND call_count >= 0 AND total_calls >= 0 AND "
                    "        success_calls >= 0 AND failed_calls >= 0 AND retry_calls >= 0 AND "
                    "        hold_calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0"
                    "    )"
                    ");"
                ))
                for ddl_009_monthly in (
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS package_count INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS call_count INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS total_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS success_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS failed_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS retry_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS hold_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS input_tokens INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS output_tokens INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS extra_status_counts JSONB NOT NULL DEFAULT '{}'::jsonb",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_year_month ON ai_usage_meters(year_month)",
                ):
                    await conn.execute(text(ddl_009_monthly))

                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS ai_package_usage_meters ("
                    "    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "    year_month         VARCHAR(7)   NOT NULL,"
                    "    package_key        VARCHAR(150) NOT NULL,"
                    "    is_counted_package BOOLEAN      NOT NULL DEFAULT FALSE,"
                    "    call_count         INTEGER      NOT NULL DEFAULT 0,"
                    "    success_calls      INTEGER      NOT NULL DEFAULT 0,"
                    "    failed_calls       INTEGER      NOT NULL DEFAULT 0,"
                    "    retry_calls        INTEGER      NOT NULL DEFAULT 0,"
                    "    hold_calls         INTEGER      NOT NULL DEFAULT 0,"
                    "    input_tokens       INTEGER      NOT NULL DEFAULT 0,"
                    "    output_tokens      INTEGER      NOT NULL DEFAULT 0,"
                    "    last_status        VARCHAR(40),"
                    "    last_reason_code   VARCHAR(100),"
                    "    created_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                    "    CONSTRAINT uq_ai_package_usage_month_key UNIQUE (year_month, package_key),"
                    "    CONSTRAINT chk_ai_package_usage_non_negative CHECK ("
                    "        call_count >= 0 AND success_calls >= 0 AND failed_calls >= 0 AND "
                    "        retry_calls >= 0 AND hold_calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0"
                    "    )"
                    ");"
                ))
                for ddl_009_pkg in (
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS is_counted_package BOOLEAN NOT NULL DEFAULT FALSE",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS call_count INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS success_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS failed_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS retry_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS hold_calls INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS input_tokens INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS output_tokens INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS last_status VARCHAR(40)",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS last_reason_code VARCHAR(100)",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_package_usage_month_key_idx ON ai_package_usage_meters(year_month, package_key)",
                    "CREATE INDEX IF NOT EXISTS idx_ai_package_usage_key ON ai_package_usage_meters(package_key)",
                ):
                    await conn.execute(text(ddl_009_pkg))

                # CRM-116 / OPS 02 / OPS 06 / SEC 08: Migration 010 — extend ai_usage_meters,
                # bidirectional sync trigger, system_controls (kill-switch seed) & latency split columns
                logger.info("Thực thi migration 010: ai_usage_meters (CRM-116), system_controls & copilot_packages latency split...")
                for ddl_010_usage in (
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS month_key VARCHAR(7)",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS packages_count INT NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS calls_count INT NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS failed_calls INT NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS hold_packages INT NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS input_tokens_total BIGINT NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS output_tokens_total BIGINT NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS total_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS monthly_package_cap INT NOT NULL DEFAULT 800",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS monthly_call_cap INT NOT NULL DEFAULT 1600",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS monthly_cost_cap_vnd NUMERIC(14,2)",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_month_key ON ai_usage_meters(month_key)",
                ):
                    await conn.execute(text(ddl_010_usage))

                await conn.execute(text(
                    "UPDATE ai_usage_meters SET "
                    "month_key = COALESCE(month_key, year_month), "
                    "packages_count = CASE WHEN packages_count = 0 AND package_count > 0 THEN package_count ELSE packages_count END, "
                    "calls_count = CASE WHEN calls_count = 0 AND call_count > 0 THEN call_count ELSE calls_count END, "
                    "hold_packages = CASE WHEN hold_packages = 0 AND hold_calls > 0 THEN hold_calls ELSE hold_packages END, "
                    "input_tokens_total = CASE WHEN input_tokens_total = 0 AND input_tokens > 0 THEN input_tokens::BIGINT ELSE input_tokens_total END, "
                    "output_tokens_total = CASE WHEN output_tokens_total = 0 AND output_tokens > 0 THEN output_tokens::BIGINT ELSE output_tokens_total END "
                    "WHERE month_key IS NULL "
                    "OR (packages_count = 0 AND package_count > 0) "
                    "OR (calls_count = 0 AND call_count > 0) "
                    "OR (hold_packages = 0 AND hold_calls > 0) "
                    "OR (input_tokens_total = 0 AND input_tokens > 0) "
                    "OR (output_tokens_total = 0 AND output_tokens > 0)"
                ))

                await conn.execute(text(_SYNC_AI_USAGE_METERS_FUNCTION_SQL_012))
                await conn.execute(text("DROP TRIGGER IF EXISTS trg_sync_ai_usage_meters_columns ON ai_usage_meters"))
                await conn.execute(text(
                    "CREATE TRIGGER trg_sync_ai_usage_meters_columns "
                    "BEFORE INSERT OR UPDATE ON ai_usage_meters "
                    "FOR EACH ROW EXECUTE FUNCTION sync_ai_usage_meters_columns()"
                ))

                await conn.execute(text(
                    "CREATE TABLE IF NOT EXISTS system_controls ("
                    "    control_key VARCHAR(64) PRIMARY KEY,"
                    "    is_enabled  BOOLEAN NOT NULL DEFAULT TRUE,"
                    "    reason      TEXT,"
                    "    updated_by  VARCHAR(255),"
                    "    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()"
                    ");"
                ))
                await conn.execute(text(
                    "INSERT INTO system_controls (control_key, is_enabled) "
                    "VALUES ('ai_generation_enabled', TRUE) "
                    "ON CONFLICT (control_key) DO NOTHING;"
                ))

                for ddl_010_copilot in (
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS retrieval_latency_ms INT",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS generation_latency_ms INT",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(12,2)",
                ):
                    await conn.execute(text(ddl_010_copilot))

                # CRM-117 / OPS 02 / DAT 07 / SUP 06: Migration 011 — disclosable customer context & commitment decision columns
                logger.info("Thực thi migration 011: DAT 07 internal_notes/visibility & SUP 06 approved_commercial_decision...")
                for ddl_011 in (
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS retrieval_latency_ms INT",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS generation_latency_ms INT",
                    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS internal_notes TEXT",
                    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS approved_commercial_decision JSONB",
                    "ALTER TABLE ticket_notes ADD COLUMN IF NOT EXISTS visibility VARCHAR(30) NOT NULL DEFAULT 'internal'",
                    "ALTER TABLE ticket_notes ADD COLUMN IF NOT EXISTS is_recipient_disclosable BOOLEAN NOT NULL DEFAULT FALSE",
                ):
                    await conn.execute(text(ddl_011))

                # CRM-118 / OPS 06 / DEL 06: Migration 012 — durable VND cost budget columns
                logger.info("Thực thi migration 012: estimated_cost_vnd trên ai_usage_meters, ai_package_usage_meters & copilot_packages...")
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
                for ddl_012_cost in (
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS total_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0",
                    "ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS monthly_cost_cap_vnd NUMERIC(14,2)",
                    "ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0",
                    "ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(12,2) DEFAULT 0",
                ):
                    await conn.execute(text(ddl_012_cost))

                await conn.execute(text(
                    "UPDATE ai_usage_meters SET "
                    "estimated_cost_vnd = GREATEST(COALESCE(estimated_cost_vnd, 0), COALESCE(total_cost_vnd, 0)), "
                    "total_cost_vnd = GREATEST(COALESCE(estimated_cost_vnd, 0), COALESCE(total_cost_vnd, 0)) "
                    "WHERE COALESCE(estimated_cost_vnd, 0) <> COALESCE(total_cost_vnd, 0)"
                ))
                # Migration 012: hàm trigger bản cuối (đồng bộ estimated_cost_vnd <-> total_cost_vnd) + DEFAULT 0
                # cho DB đã có cột copilot_packages.estimated_cost_vnd từ Migration 010 (idempotent).
                await conn.execute(text(_SYNC_AI_USAGE_METERS_FUNCTION_SQL_012))
                await conn.execute(text(
                    "ALTER TABLE copilot_packages ALTER COLUMN estimated_cost_vnd SET DEFAULT 0"
                ))
            logger.info("Hoàn tất migration 002: pg_trgm & idx_knowledge_passages_content_trgm thành công!")
            logger.info("Hoàn tất migration 005: deletion_ledgers thành công!")
            logger.info("Hoàn tất migration 006: revoked_tokens & revoked_entities thành công!")
            logger.info("Hoàn tất migration 007: approval lifecycle & outcome_status thành công!")
            logger.info("Hoàn tất migration 008: hold_reason_code, manual_fallback & procedural_metadata thành công!")
            logger.info("Hoàn tất migration 009: ai_usage_meters & ai_package_usage_meters thành công!")
            logger.info("Hoàn tất migration 010: ai_usage_meters (CRM-116), system_controls & copilot_packages latency split thành công!")
            logger.info("Hoàn tất migration 011: DAT 07 & SUP 06 context/commitment columns thành công!")
            logger.info("Hoàn tất migration 012: estimated_cost_vnd budget metering (CRM-118) thành công!")
        else:
            # SQLite hoặc cơ sở dữ liệu thử nghiệm khác
            async with engine.begin() as conn:
                if dialect_name == "sqlite" and ":memory:" not in str(getattr(engine, "url", "")):
                    await conn.execute(text("PRAGMA journal_mode=WAL"))
                    await conn.execute(text("PRAGMA busy_timeout=10000"))
                await conn.run_sync(Base.metadata.create_all)
                if dialect_name == "sqlite":
                    pragma_res = await conn.execute(text("PRAGMA table_info(copilot_packages)"))
                    existing_cols = {row[1] for row in pragma_res.fetchall()}
                    sqlite_additions = {
                        "hold_reason_code": "VARCHAR(100)",
                        "manual_fallback": "JSON",
                        "procedural_metadata": "JSON",
                        "retrieval_latency_ms": "INTEGER",
                        "generation_latency_ms": "INTEGER",
                        "estimated_cost_vnd": "NUMERIC(12,2)",
                    }
                    for col_name, col_type in sqlite_additions.items():
                        if col_name not in existing_cols:
                            await conn.execute(
                                text(f"ALTER TABLE copilot_packages ADD COLUMN {col_name} {col_type}")
                            )

                    pragma_tickets = await conn.execute(text("PRAGMA table_info(tickets)"))
                    existing_ticket_cols = {row[1] for row in pragma_tickets.fetchall()}
                    for col_name, col_type in {
                        "internal_notes": "TEXT",
                        "approved_commercial_decision": "JSON",
                    }.items():
                        if existing_ticket_cols and col_name not in existing_ticket_cols:
                            await conn.execute(
                                text(f"ALTER TABLE tickets ADD COLUMN {col_name} {col_type}")
                            )

                    pragma_notes = await conn.execute(text("PRAGMA table_info(ticket_notes)"))
                    existing_note_cols = {row[1] for row in pragma_notes.fetchall()}
                    for col_name, col_type in {
                        "visibility": "VARCHAR(30) NOT NULL DEFAULT 'internal'",
                        "is_recipient_disclosable": "BOOLEAN NOT NULL DEFAULT 0",
                    }.items():
                        if existing_note_cols and col_name not in existing_note_cols:
                            await conn.execute(
                                text(f"ALTER TABLE ticket_notes ADD COLUMN {col_name} {col_type}")
                            )

                    pragma_usage = await conn.execute(text("PRAGMA table_info(ai_usage_meters)"))
                    existing_usage_cols = {row[1] for row in pragma_usage.fetchall()}
                    sqlite_usage_additions = {
                        "month_key": "VARCHAR(7)",
                        "package_count": "INTEGER NOT NULL DEFAULT 0",
                        "packages_count": "INTEGER NOT NULL DEFAULT 0",
                        "call_count": "INTEGER NOT NULL DEFAULT 0",
                        "calls_count": "INTEGER NOT NULL DEFAULT 0",
                        "total_calls": "INTEGER NOT NULL DEFAULT 0",
                        "success_calls": "INTEGER NOT NULL DEFAULT 0",
                        "failed_calls": "INTEGER NOT NULL DEFAULT 0",
                        "retry_calls": "INTEGER NOT NULL DEFAULT 0",
                        "hold_calls": "INTEGER NOT NULL DEFAULT 0",
                        "hold_packages": "INTEGER NOT NULL DEFAULT 0",
                        "input_tokens": "INTEGER NOT NULL DEFAULT 0",
                        "output_tokens": "INTEGER NOT NULL DEFAULT 0",
                        "input_tokens_total": "BIGINT NOT NULL DEFAULT 0",
                        "output_tokens_total": "BIGINT NOT NULL DEFAULT 0",
                        "estimated_cost_vnd": "NUMERIC(14,2) NOT NULL DEFAULT 0",
                        "total_cost_vnd": "NUMERIC(14,2) NOT NULL DEFAULT 0",
                        "monthly_package_cap": "INTEGER NOT NULL DEFAULT 800",
                        "monthly_call_cap": "INTEGER NOT NULL DEFAULT 1600",
                        "monthly_cost_cap_vnd": "NUMERIC(14,2)",
                        "extra_status_counts": "JSON NOT NULL DEFAULT '{}'",
                    }
                    for col_name, col_type in sqlite_usage_additions.items():
                        if existing_usage_cols and col_name not in existing_usage_cols:
                            await conn.execute(
                                text(f"ALTER TABLE ai_usage_meters ADD COLUMN {col_name} {col_type}")
                            )

                    pragma_pkg_usage = await conn.execute(text("PRAGMA table_info(ai_package_usage_meters)"))
                    existing_pkg_usage_cols = {row[1] for row in pragma_pkg_usage.fetchall()}
                    if existing_pkg_usage_cols and "estimated_cost_vnd" not in existing_pkg_usage_cols:
                        await conn.execute(
                            text("ALTER TABLE ai_package_usage_meters ADD COLUMN estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0")
                        )

                    await conn.execute(text(
                        "INSERT OR IGNORE INTO system_controls (control_key, is_enabled) "
                        "VALUES ('ai_generation_enabled', 1)"
                    ))

                    # CRM-150 (WP-02): Đảm bảo 4 bảng ingestion tồn tại trên cả file SQLite cũ
                    for sqlite_wp02_ddl in (
                        "CREATE TABLE IF NOT EXISTS run_ingestion_batches ("
                        "  id CHAR(32) PRIMARY KEY,"
                        "  batch_id VARCHAR(255) NOT NULL,"
                        "  source_file VARCHAR(255) NOT NULL,"
                        "  import_type VARCHAR(20) NOT NULL DEFAULT 'increment',"
                        "  started_at DATETIME NOT NULL,"
                        "  finished_at DATETIME,"
                        "  total_rows INTEGER NOT NULL DEFAULT 0,"
                        "  accepted_rows INTEGER NOT NULL DEFAULT 0,"
                        "  quarantined_rows INTEGER NOT NULL DEFAULT 0,"
                        "  inserted_rows INTEGER NOT NULL DEFAULT 0,"
                        "  reconciliation_ok BOOLEAN NOT NULL DEFAULT 0,"
                        "  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                        "  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                        "  CONSTRAINT uq_ingestion_batch UNIQUE (batch_id, source_file),"
                        "  CONSTRAINT chk_ingestion_import_type CHECK (import_type IN ('snapshot', 'increment', 'tombstone'))"
                        ")",
                        "CREATE TABLE IF NOT EXISTS import_quarantine ("
                        "  id CHAR(32) PRIMARY KEY,"
                        "  batch_id VARCHAR(255) NOT NULL,"
                        "  source_file VARCHAR(255) NOT NULL,"
                        "  import_type VARCHAR(20) NOT NULL DEFAULT 'increment',"
                        "  row_index INTEGER NOT NULL,"
                        "  source_key VARCHAR(255) NOT NULL,"
                        "  quarantine_reason VARCHAR(50) NOT NULL,"
                        "  errors JSON NOT NULL DEFAULT '[]',"
                        "  raw_row JSON NOT NULL DEFAULT '{}',"
                        "  quarantined_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                        "  tombstone_reason VARCHAR(500),"
                        "  authorized_by VARCHAR(150),"
                        "  is_tombstone BOOLEAN NOT NULL DEFAULT 0,"
                        "  CONSTRAINT uq_quarantine_entry UNIQUE (batch_id, source_file, row_index)"
                        ")",
                        "CREATE TABLE IF NOT EXISTS case_events ("
                        "  id CHAR(32) PRIMARY KEY,"
                        "  event_id VARCHAR(100) NOT NULL UNIQUE,"
                        "  case_key VARCHAR(100) NOT NULL,"
                        "  account_key VARCHAR(100) NOT NULL,"
                        "  product_code VARCHAR(50) NOT NULL,"
                        "  serial_number VARCHAR(150),"
                        "  event_author_role VARCHAR(50) NOT NULL,"
                        "  original_text TEXT NOT NULL,"
                        "  event_time DATETIME NOT NULL,"
                        "  is_customer_report BOOLEAN NOT NULL DEFAULT 0,"
                        "  batch_id VARCHAR(255) NOT NULL,"
                        "  record_version INTEGER NOT NULL DEFAULT 1,"
                        "  owner VARCHAR(150) NOT NULL,"
                        "  access_label VARCHAR(20) NOT NULL DEFAULT 'INTERNAL',"
                        "  permitted_audience TEXT NOT NULL,"
                        "  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                        "  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
                        ")",
                        "CREATE TABLE IF NOT EXISTS customer_product_links ("
                        "  id CHAR(32) PRIMARY KEY,"
                        "  link_id VARCHAR(100) NOT NULL UNIQUE,"
                        "  account_key VARCHAR(100),"
                        "  product_code VARCHAR(50) NOT NULL,"
                        "  serial_number VARCHAR(150),"
                        "  link_status VARCHAR(20) NOT NULL,"
                        "  confidence_score NUMERIC(4,3) NOT NULL,"
                        "  link_source VARCHAR(100) NOT NULL,"
                        "  confirmed_by VARCHAR(150),"
                        "  confirmed_at DATETIME,"
                        "  conflict_note TEXT,"
                        "  batch_id VARCHAR(255) NOT NULL,"
                        "  record_version INTEGER NOT NULL DEFAULT 1,"
                        "  owner VARCHAR(150) NOT NULL,"
                        "  access_label VARCHAR(20) NOT NULL DEFAULT 'INTERNAL',"
                        "  permitted_audience TEXT NOT NULL,"
                        "  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                        "  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
                        ")",
                    ):
                        await conn.execute(text(sqlite_wp02_ddl))
            logger.info("Khởi tạo cấu trúc bảng CSDL (%s) thành công.", dialect_name)

    except Exception as exc:
        logger.warning("Lưu ý khi chạy migration tự động: %s", exc)


async def _run_standalone() -> None:
    """Cho phép chạy trực tiếp `python -m migrations.runner` độc lập."""
    from app.main import engine, register_backend_components

    register_backend_components()
    try:
        await run_migrations(engine)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run_standalone())
