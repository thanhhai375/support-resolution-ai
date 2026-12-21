
-- ============================================================
-- PROJECT: SONGNHAT COPILOT
-- DATABASE: PostgreSQL
-- DESCRIPTION: Database schema initialization
-- ============================================================

-- 1. EXTENSION & CUSTOM TYPES
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'userrole') THEN
        CREATE TYPE userrole AS ENUM ('STAFF', 'ENGINEER', 'MANAGER', 'ADMIN');
    END IF;
END $$;


-- ============================================================
-- 1b. TABLE: users
-- Quản lý tài khoản và phân quyền RBAC 4 vai trò (CRM-19 / CRM-40)
-- ============================================================

CREATE TABLE IF NOT EXISTS users (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

    email           VARCHAR(255) NOT NULL UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,
    full_name       VARCHAR(150),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    role            userrole     NOT NULL DEFAULT 'STAFF',

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_role
    ON users(role);


-- ============================================================
-- 2. TABLE: products
-- Quản lý 2 dòng sản phẩm Motors và Drives
-- ============================================================

CREATE TABLE IF NOT EXISTS products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    description TEXT,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_products_code
        CHECK (code IN ('MOTORS', 'DRIVES'))
);


-- Dữ liệu khởi tạo products
INSERT INTO products (code, name, description)
VALUES
    (
        'MOTORS',
        'Động cơ (Motors)',
        'Quản lý thông tin và yêu cầu hỗ trợ kỹ thuật liên quan đến động cơ.'
    ),
    (
        'DRIVES',
        'Biến tần (Drives)',
        'Quản lý thông tin và yêu cầu hỗ trợ kỹ thuật liên quan đến biến tần.'
    )
ON CONFLICT (code) DO NOTHING;


-- ============================================================
-- 3. TABLE: categories
-- Quản lý 3 danh mục nghiệp vụ
-- ============================================================

CREATE TABLE IF NOT EXISTS categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    code VARCHAR(100) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    description TEXT,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_categories_code
        CHECK (
            code IN (
                'DOCUMENT_REQUEST',
                'SERVICE_PROGRESS',
                'TECHNICAL_ESCALATION'
            )
        )
);


-- Dữ liệu khởi tạo categories
INSERT INTO categories (code, name, description)
VALUES
    (
        'DOCUMENT_REQUEST',
        'Yêu cầu tài liệu',
        'Các yêu cầu cung cấp tài liệu và hướng dẫn kỹ thuật.'
    ),
    (
        'SERVICE_PROGRESS',
        'Tiến độ dịch vụ',
        'Theo dõi tiến độ xử lý và tình trạng dịch vụ.'
    ),
    (
        'TECHNICAL_ESCALATION',
        'Chuyển cấp kỹ thuật',
        'Các vấn đề kỹ thuật cần chuyển đến chuyên gia xử lý.'
    )
ON CONFLICT (code) DO NOTHING;


-- ============================================================
-- 4. TABLE: knowledge_passages
-- Lưu các đoạn trích tài liệu kỹ thuật đã được phê duyệt
-- ============================================================

CREATE TABLE IF NOT EXISTS knowledge_passages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    product_id UUID NOT NULL,

    document_name VARCHAR(255) NOT NULL,
    document_code VARCHAR(100),

    section_name VARCHAR(255),
    section_number VARCHAR(100),

    page_number INTEGER NOT NULL,

    passage_content TEXT NOT NULL,

    is_approved BOOLEAN NOT NULL DEFAULT FALSE,
    approved_at TIMESTAMPTZ,
    approved_by VARCHAR(150),

    metadata JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_knowledge_product
        FOREIGN KEY (product_id)
        REFERENCES products(id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_knowledge_page
        CHECK (page_number > 0),

    CONSTRAINT chk_knowledge_approval
        CHECK (
            (is_approved = FALSE AND approved_at IS NULL)
            OR
            (is_approved = TRUE AND approved_at IS NOT NULL)
        )
);


-- ============================================================
-- 5. TABLE: tickets
-- Quản lý yêu cầu hỗ trợ kỹ thuật
-- ============================================================

CREATE TABLE IF NOT EXISTS tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    ticket_number VARCHAR(50) NOT NULL UNIQUE,

    product_id UUID NOT NULL,
    category_id UUID NOT NULL,

    subject VARCHAR(255) NOT NULL,
    description TEXT,

    -- Thông tin thiết bị
    serial_number VARCHAR(150),
    firmware_version VARCHAR(100),

    -- Cảnh báo nguy hiểm
    is_hazard_escalated BOOLEAN NOT NULL DEFAULT FALSE,
    hazard_reason TEXT,

    -- Trạng thái ticket
    status VARCHAR(50) NOT NULL DEFAULT 'OPEN',

    priority VARCHAR(30) NOT NULL DEFAULT 'MEDIUM',

    created_by VARCHAR(150),
    assigned_to VARCHAR(150),
    intended_recipient VARCHAR(255),

    -- Ngữ cảnh nội bộ & quyết định thương mại/bảo hành đã phê duyệt (CRM-117 / Migration 011 / DAT 07 / SUP 06)
    internal_notes TEXT,
    approved_commercial_decision JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_tickets_product
        FOREIGN KEY (product_id)
        REFERENCES products(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_tickets_category
        FOREIGN KEY (category_id)
        REFERENCES categories(id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_ticket_status
        CHECK (
            status IN (
                'OPEN',
                'IN_PROGRESS',
                'PENDING',
                'RESOLVED',
                'CLOSED'
            )
        ),

    CONSTRAINT chk_ticket_priority
        CHECK (
            priority IN (
                'LOW',
                'MEDIUM',
                'HIGH',
                'CRITICAL'
            )
        ),

    CONSTRAINT chk_ticket_hazard_reason
        CHECK (
            is_hazard_escalated = FALSE
            OR (
                hazard_reason IS NOT NULL
                AND LENGTH(TRIM(hazard_reason)) > 0
            )
        )
);

ALTER TABLE tickets
    ADD COLUMN IF NOT EXISTS intended_recipient VARCHAR(255);

-- CRM-117 / Migration 011 / DAT 07 & SUP 06
ALTER TABLE tickets
    ADD COLUMN IF NOT EXISTS internal_notes TEXT,
    ADD COLUMN IF NOT EXISTS approved_commercial_decision JSONB;


-- ============================================================
-- 5b. TABLE: ticket_notes
-- Ghi chú nội bộ gắn theo ticket
-- ============================================================

CREATE TABLE IF NOT EXISTS ticket_notes (
    id         UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id  UUID         NOT NULL,
    author     VARCHAR(255) NOT NULL,
    content    TEXT         NOT NULL,
    -- Cờ hiển thị / được phép tiết lộ cho người nhận (CRM-117 / Migration 011 / DAT 07)
    visibility VARCHAR(30)  NOT NULL DEFAULT 'internal',
    is_recipient_disclosable BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_ticket_notes_ticket
        FOREIGN KEY (ticket_id)
        REFERENCES tickets(id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_ticket_notes_ticket_id
    ON ticket_notes(ticket_id);

-- CRM-117 / Migration 011 / DAT 07
ALTER TABLE ticket_notes
    ADD COLUMN IF NOT EXISTS visibility VARCHAR(30) NOT NULL DEFAULT 'internal',
    ADD COLUMN IF NOT EXISTS is_recipient_disclosable BOOLEAN NOT NULL DEFAULT FALSE;


-- ============================================================
-- 6. TABLE: copilot_packages
-- Lưu kết quả phân tích của AI Copilot
-- ============================================================

CREATE TABLE IF NOT EXISTS copilot_packages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    ticket_id UUID NOT NULL,

    -- Phân loại ý định yêu cầu
    intent VARCHAR(50),

    -- Tóm tắt tình huống
    case_summary TEXT NOT NULL,

    -- Các thông tin còn thiếu
    missing_facts JSONB NOT NULL DEFAULT '[]'::JSONB,

    -- Nguồn trích dẫn tài liệu
    citations JSONB NOT NULL DEFAULT '[]'::JSONB,

    -- Hướng dẫn bước kế tiếp và bản thảo phản hồi
    next_step TEXT,
    draft TEXT,
    draft_response TEXT,

    -- Trạng thái phê duyệt
    approval_status VARCHAR(20) NOT NULL DEFAULT 'Pending',

    reviewed_by VARCHAR(150),
    reviewed_at TIMESTAMPTZ,
    review_note TEXT,

    -- Telemetry, Grounding & Token Budget Hold (CRM-61 / Migration 004, CRM-96 / Migration 008, CRM-116 / Migration 010,
    -- CRM-117 / Migration 011 latency split, CRM-118 / Migration 012 estimated_cost_vnd DEFAULT 0)
    model_version VARCHAR(100),
    prompt_version VARCHAR(100),
    token_usage JSONB DEFAULT '{}'::JSONB,
    latency_ms DOUBLE PRECISION,
    retrieval_latency_ms INT,
    generation_latency_ms INT,
    estimated_cost_vnd NUMERIC(12,2) DEFAULT 0,
    package_status VARCHAR(30) DEFAULT 'COMPLETED',
    hold_reason TEXT,
    hold_reason_code VARCHAR(100),
    manual_fallback JSONB,
    procedural_metadata JSONB,
    grounding_score DOUBLE PRECISION,

    -- Approval binding, 1-business-day expiry & 9-state outcome lifecycle (CRM-92 / REV 02, 04, 05, 07)
    intended_recipient VARCHAR(255),
    approved_text_hash VARCHAR(128),
    source_versions JSONB NOT NULL DEFAULT '{}'::JSONB,
    policy_version VARCHAR(100),
    approval_expires_at TIMESTAMPTZ,
    invalidation_reason TEXT,
    outcome_status VARCHAR(50) NOT NULL DEFAULT 'draft',
    outcome_evidence JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_copilot_ticket
        FOREIGN KEY (ticket_id)
        REFERENCES tickets(id)
        ON DELETE CASCADE,

    CONSTRAINT chk_copilot_approval_status
        CHECK (
            UPPER(approval_status) IN (
                'PENDING',
                'APPROVED',
                'REJECTED'
            )
        ),

    CONSTRAINT chk_copilot_outcome_status
        CHECK (
            outcome_status IN (
                'draft',
                'approved',
                'exported',
                'action_reported',
                'action_verified',
                'awaiting_customer',
                'customer_confirmed_resolved',
                'administratively_closed',
                'reopened'
            )
        ),

    CONSTRAINT chk_missing_facts_array
        CHECK (jsonb_typeof(missing_facts) = 'array'),

    CONSTRAINT chk_citations_array
        CHECK (jsonb_typeof(citations) = 'array')
);

ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS intent VARCHAR(50);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS next_step TEXT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS draft TEXT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS draft_response TEXT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS model_version VARCHAR(100);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS prompt_version VARCHAR(100);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS token_usage JSONB DEFAULT '{}'::JSONB;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS latency_ms DOUBLE PRECISION;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS retrieval_latency_ms INT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS generation_latency_ms INT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(12,2) DEFAULT 0;
-- CRM-118 / Migration 012: DB đã có cột từ Migration 010 (không default) vẫn hội tụ về DEFAULT 0 (idempotent)
ALTER TABLE copilot_packages ALTER COLUMN estimated_cost_vnd SET DEFAULT 0;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS package_status VARCHAR(30) DEFAULT 'COMPLETED';
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS hold_reason TEXT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS hold_reason_code VARCHAR(100);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS manual_fallback JSONB;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS procedural_metadata JSONB;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS grounding_score DOUBLE PRECISION;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS intended_recipient VARCHAR(255);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS approved_text_hash VARCHAR(128);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS source_versions JSONB NOT NULL DEFAULT '{}'::JSONB;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS policy_version VARCHAR(100);
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS approval_expires_at TIMESTAMPTZ;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS invalidation_reason TEXT;
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS outcome_status VARCHAR(50) NOT NULL DEFAULT 'draft';
ALTER TABLE copilot_packages ADD COLUMN IF NOT EXISTS outcome_evidence JSONB NOT NULL DEFAULT '{}'::JSONB;

ALTER TABLE copilot_packages
    DROP CONSTRAINT IF EXISTS chk_copilot_approval_status;
ALTER TABLE copilot_packages
    ADD CONSTRAINT chk_copilot_approval_status
    CHECK (UPPER(approval_status) IN ('PENDING', 'APPROVED', 'REJECTED'));

ALTER TABLE copilot_packages
    DROP CONSTRAINT IF EXISTS chk_copilot_outcome_status;
ALTER TABLE copilot_packages
    ADD CONSTRAINT chk_copilot_outcome_status
    CHECK (
        outcome_status IN (
            'draft',
            'approved',
            'exported',
            'action_reported',
            'action_verified',
            'awaiting_customer',
            'customer_confirmed_resolved',
            'administratively_closed',
            'reopened'
        )
    );


-- ============================================================
-- 7. TABLE: run_ingestion_batches   (CRM-42)
-- Audit: 1 bản ghi cho mỗi lần upload CSV
-- ============================================================

CREATE TABLE IF NOT EXISTS run_ingestion_batches (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

    batch_id         VARCHAR(255) NOT NULL,
    source_file      VARCHAR(255) NOT NULL,
    import_type      VARCHAR(20)  NOT NULL DEFAULT 'increment',

    started_at       TIMESTAMPTZ NOT NULL,
    finished_at      TIMESTAMPTZ,

    total_rows       INTEGER NOT NULL DEFAULT 0,
    accepted_rows    INTEGER NOT NULL DEFAULT 0,
    quarantined_rows INTEGER NOT NULL DEFAULT 0,
    inserted_rows    INTEGER NOT NULL DEFAULT 0,
    reconciliation_ok BOOLEAN NOT NULL DEFAULT FALSE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_ingestion_batch UNIQUE (batch_id, source_file),
    CONSTRAINT chk_ingestion_import_type
        CHECK (import_type IN ('snapshot', 'increment', 'tombstone'))
);

COMMENT ON TABLE run_ingestion_batches IS
'CRM-42: audit trail – 1 row per CSV upload batch.';


-- ============================================================
-- 8. TABLE: import_quarantine   (CRM-42)
-- Thay thế JSONL file — quarantined rows ghi vào DB
-- ============================================================

CREATE TABLE IF NOT EXISTS import_quarantine (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

    batch_id         VARCHAR(255) NOT NULL,
    source_file      VARCHAR(255) NOT NULL,
    import_type      VARCHAR(20)  NOT NULL DEFAULT 'increment',

    row_index        INTEGER      NOT NULL,
    source_key       VARCHAR(255) NOT NULL,
    quarantine_reason VARCHAR(50) NOT NULL,

    errors           JSONB        NOT NULL DEFAULT '[]'::JSONB,
    raw_row          JSONB        NOT NULL DEFAULT '{}'::JSONB,

    quarantined_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Tombstone fields (DAT 02 explicit deletion)
    tombstone_reason VARCHAR(500),
    authorized_by    VARCHAR(150),
    is_tombstone     BOOLEAN     NOT NULL DEFAULT FALSE,

    CONSTRAINT uq_quarantine_entry UNIQUE (batch_id, source_file, row_index),

    CONSTRAINT chk_quarantine_reason
        CHECK (quarantine_reason IN (
            'SCHEMA_VIOLATION', 'MISSING_REQUIRED_FIELD',
            'STALE_VERSION', 'DUPLICATE_KEY',
            'IDENTITY_CONFLICT', 'INVALID_PROVENANCE',
            'TOMBSTONE', 'UNKNOWN'
        ))
);

CREATE INDEX IF NOT EXISTS idx_quarantine_source_file
    ON import_quarantine(source_file);

CREATE INDEX IF NOT EXISTS idx_quarantine_batch_id
    ON import_quarantine(batch_id, source_file);

CREATE INDEX IF NOT EXISTS idx_quarantine_source_key
    ON import_quarantine(source_key);

CREATE INDEX IF NOT EXISTS idx_quarantine_reason
    ON import_quarantine(quarantine_reason);

COMMENT ON TABLE import_quarantine IS
'CRM-42: quarantined rows từ CSV ingestion – thay thế JSONL file, append-only audit.';


-- ============================================================
-- 9. TABLE: case_events   (CRM-42)
-- Hàng ACCEPTED từ cases_and_events.csv
-- ============================================================

CREATE TABLE IF NOT EXISTS case_events (
    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

    event_id           VARCHAR(100) NOT NULL,
    case_key           VARCHAR(100) NOT NULL,
    account_key        VARCHAR(100) NOT NULL,
    product_code       VARCHAR(50)  NOT NULL,
    serial_number      VARCHAR(150),
    event_author_role  VARCHAR(50)  NOT NULL,
    original_text      TEXT         NOT NULL,
    event_time         TIMESTAMPTZ  NOT NULL,
    is_customer_report BOOLEAN      NOT NULL DEFAULT FALSE,

    -- DAT 01 Provenance
    batch_id           VARCHAR(255) NOT NULL,
    record_version     INTEGER      NOT NULL DEFAULT 1,
    owner              VARCHAR(150) NOT NULL,
    access_label       VARCHAR(20)  NOT NULL DEFAULT 'INTERNAL',
    permitted_audience TEXT         NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_case_event_id UNIQUE (event_id),
    CONSTRAINT chk_case_event_product
        CHECK (product_code IN ('MOTORS', 'DRIVES')),
    CONSTRAINT chk_case_event_access_label
        CHECK (access_label IN ('INTERNAL', 'RESTRICTED', 'PUBLIC'))
);

CREATE INDEX IF NOT EXISTS idx_case_events_case_key
    ON case_events(case_key);
CREATE INDEX IF NOT EXISTS idx_case_events_account_key
    ON case_events(account_key);
CREATE INDEX IF NOT EXISTS idx_case_events_product_code
    ON case_events(product_code);

COMMENT ON TABLE case_events IS
'CRM-42: validated ACCEPTED rows từ cases_and_events.csv ingestion.';


-- ============================================================
-- 10. TABLE: customer_product_links   (CRM-42)
-- Hàng ACCEPTED từ customer_product_links.csv
-- ============================================================

CREATE TABLE IF NOT EXISTS customer_product_links (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

    link_id          VARCHAR(100) NOT NULL,
    account_key      VARCHAR(100),
    product_code     VARCHAR(50)  NOT NULL,
    serial_number    VARCHAR(150),
    link_status      VARCHAR(20)  NOT NULL,
    confidence_score NUMERIC(4,3) NOT NULL,
    link_source      VARCHAR(100) NOT NULL,
    confirmed_by     VARCHAR(150),
    confirmed_at     TIMESTAMPTZ,
    conflict_note    TEXT,

    -- DAT 01 Provenance
    batch_id           VARCHAR(255) NOT NULL,
    record_version     INTEGER      NOT NULL DEFAULT 1,
    owner              VARCHAR(150) NOT NULL,
    access_label       VARCHAR(20)  NOT NULL DEFAULT 'INTERNAL',
    permitted_audience TEXT         NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_customer_product_link_id UNIQUE (link_id),
    CONSTRAINT chk_cpl_product
        CHECK (product_code IN ('MOTORS', 'DRIVES')),
    CONSTRAINT chk_cpl_link_status
        CHECK (link_status IN ('approved', 'pending_review', 'conflicted', 'rejected')),
    CONSTRAINT chk_cpl_access_label
        CHECK (access_label IN ('INTERNAL', 'RESTRICTED', 'PUBLIC'))
);

CREATE INDEX IF NOT EXISTS idx_cpl_account_key
    ON customer_product_links(account_key);
CREATE INDEX IF NOT EXISTS idx_cpl_link_status
    ON customer_product_links(link_status);

COMMENT ON TABLE customer_product_links IS
'CRM-42: validated ACCEPTED rows từ customer_product_links.csv ingestion.';


-- ============================================================
-- 11. UNIQUE CONSTRAINT on knowledge_passages (CRM-42 idempotent upsert)
-- ============================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_knowledge_passage_identity'
    ) THEN
        ALTER TABLE knowledge_passages
            ADD CONSTRAINT uq_knowledge_passage_identity
                UNIQUE NULLS NOT DISTINCT (document_code, section_number, page_number, product_id);
    END IF;
END $$;


-- ============================================================
-- 12. INDEXES
-- Tối ưu hiệu suất truy vấn
-- ============================================================

-- Products
CREATE INDEX IF NOT EXISTS idx_products_code
    ON products(code);

-- Categories
CREATE INDEX IF NOT EXISTS idx_categories_code
    ON categories(code);

-- Knowledge passages
CREATE INDEX IF NOT EXISTS idx_knowledge_product
    ON knowledge_passages(product_id);

CREATE INDEX IF NOT EXISTS idx_knowledge_approved
    ON knowledge_passages(product_id, page_number)
    WHERE is_approved = TRUE;

CREATE INDEX IF NOT EXISTS idx_knowledge_metadata
    ON knowledge_passages USING GIN(metadata);

CREATE INDEX IF NOT EXISTS idx_knowledge_passages_content_trgm
    ON knowledge_passages USING gin (passage_content gin_trgm_ops);

-- Tickets
CREATE INDEX IF NOT EXISTS idx_tickets_product
    ON tickets(product_id);

CREATE INDEX IF NOT EXISTS idx_tickets_category
    ON tickets(category_id);

CREATE INDEX IF NOT EXISTS idx_tickets_status
    ON tickets(status);

CREATE INDEX IF NOT EXISTS idx_tickets_serial_number
    ON tickets(serial_number);

CREATE INDEX IF NOT EXISTS idx_tickets_hazard
    ON tickets(is_hazard_escalated)
    WHERE is_hazard_escalated = TRUE;

-- Copilot packages
CREATE INDEX IF NOT EXISTS idx_copilot_ticket
    ON copilot_packages(ticket_id);

CREATE INDEX IF NOT EXISTS idx_copilot_approval_status
    ON copilot_packages(approval_status);

CREATE INDEX IF NOT EXISTS idx_copilot_outcome_status
    ON copilot_packages(outcome_status);

CREATE INDEX IF NOT EXISTS idx_copilot_approval_expires_at
    ON copilot_packages(approval_expires_at);

CREATE INDEX IF NOT EXISTS idx_copilot_missing_facts
    ON copilot_packages USING GIN(missing_facts);

CREATE INDEX IF NOT EXISTS idx_copilot_citations
    ON copilot_packages USING GIN(citations);


-- ============================================================
-- 13. COMMENTS
-- Mô tả các bảng và trường dữ liệu
-- ============================================================

COMMENT ON TABLE products IS
'Quản lý các dòng sản phẩm Motors và Drives.';

COMMENT ON TABLE categories IS
'Quản lý các danh mục nghiệp vụ của SongNhat Copilot.';

COMMENT ON TABLE knowledge_passages IS
'Lưu các đoạn trích từ tài liệu kỹ thuật, bao gồm số trang, mục tài liệu và trạng thái phê duyệt.';

COMMENT ON TABLE tickets IS
'Quản lý yêu cầu hỗ trợ kỹ thuật, thông tin thiết bị và cảnh báo nguy hiểm.';

COMMENT ON TABLE copilot_packages IS
'Lưu kết quả phân tích AI gồm Case Summary, Missing Facts, Citations và trạng thái phê duyệt.';

COMMENT ON COLUMN tickets.is_hazard_escalated IS
'Đánh dấu ticket có vấn đề nguy hiểm cần chuyển cấp xử lý hay không.';

COMMENT ON COLUMN tickets.hazard_reason IS
'Lý do cảnh báo nguy hiểm và chuyển cấp kỹ thuật.';

COMMENT ON COLUMN tickets.serial_number IS
'Số serial của thiết bị cần hỗ trợ.';

COMMENT ON COLUMN tickets.firmware_version IS
'Phiên bản firmware của thiết bị.';

COMMENT ON COLUMN copilot_packages.missing_facts IS
'Danh sách thông tin còn thiếu dưới dạng JSON array.';

COMMENT ON COLUMN copilot_packages.citations IS
'Danh sách nguồn trích dẫn tài liệu kỹ thuật dưới dạng JSON array.';

COMMENT ON COLUMN copilot_packages.intent IS
'Ý định yêu cầu đã được phân loại.';

COMMENT ON COLUMN copilot_packages.next_step IS
'Các bước kỹ thuật tiếp theo được khuyến nghị.';

COMMENT ON COLUMN copilot_packages.draft IS
'Bản thảo phản hồi kỹ thuật cho khách hàng.';

COMMENT ON COLUMN copilot_packages.draft_response IS
'Nội dung phản hồi hoàn chỉnh đã chuẩn hóa.';

COMMENT ON COLUMN copilot_packages.intended_recipient IS
'REV-02: Người nhận dự kiến được khóa cứng tại thời điểm ENGINEER/MANAGER phê duyệt.';

COMMENT ON COLUMN copilot_packages.approved_text_hash IS
'REV-02: Mã băm SHA-256 của chính xác văn bản gửi khách tại thời điểm phê duyệt.';

COMMENT ON COLUMN copilot_packages.approval_expires_at IS
'REV-02: Thời hạn hiệu lực phê duyệt = approved_at + 1 ngày làm việc.';

COMMENT ON COLUMN copilot_packages.invalidation_reason IS
'REV-07: Lý do phê duyệt bị tự động hủy hiệu lực khi có sự kiện/phản hồi mới, đổi thiết bị/recipient hoặc nguồn bị rút.';

COMMENT ON COLUMN copilot_packages.outcome_status IS
'REV-05: 9 trạng thái vòng đời đầu ra tách biệt hoàn toàn với trạng thái đóng ticket.';

COMMENT ON COLUMN copilot_packages.outcome_evidence IS
'REV-04: Chứng cứ xác nhận hành động/kết quả gồm actor, timestamp, evidence_source và lịch sử chuyển đổi.';


-- ============================================================
-- 13b. TABLE: audit_logs   (CRM-60 / Migration 003)
-- Nhật ký kiểm toán bất biến cho các thao tác nhạy cảm về bảo mật
-- ============================================================

CREATE TABLE IF NOT EXISTS audit_logs (
    id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    action        VARCHAR(80)  NOT NULL,
    resource_type VARCHAR(80),
    resource_id   VARCHAR(150),
    actor_email   VARCHAR(255),
    actor_role    VARCHAR(80),
    ip_address    VARCHAR(64),
    user_agent    VARCHAR(500),
    status_code   INTEGER      NOT NULL,
    details       JSONB        NOT NULL DEFAULT '{}'::JSONB,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_action
    ON audit_logs(action);

CREATE INDEX IF NOT EXISTS idx_audit_logs_resource_id
    ON audit_logs(resource_id);

CREATE INDEX IF NOT EXISTS idx_audit_logs_actor_email
    ON audit_logs(actor_email);

COMMENT ON TABLE audit_logs IS
'CRM-60: Immutable audit events for security-sensitive operations.';


-- ============================================================
-- 14. TABLE: deletion_ledgers   (CRM-63 / SEC-04)
-- Sổ cái thu hồi tài liệu & xóa dữ liệu khách hàng (SLA ≤ 5 phút)
-- ============================================================

CREATE TABLE IF NOT EXISTS deletion_ledgers (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),

    entity_type     VARCHAR(50) NOT NULL,
    entity_id       VARCHAR(255) NOT NULL,

    action          VARCHAR(30) NOT NULL,
    reason          TEXT        NOT NULL,

    requested_by    VARCHAR(255) NOT NULL,
    requested_at    TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- SLA: invalidation phải hoàn thành trong vòng 5 phút
    sla_deadline_at TIMESTAMPTZ  NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '5 minutes'),

    invalidated_at  TIMESTAMPTZ,

    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    audit_metadata  JSONB       NOT NULL DEFAULT '{}'::JSONB,

    CONSTRAINT chk_deletion_entity_type
        CHECK (entity_type IN (
            'DOCUMENT', 'KNOWLEDGE_PASSAGE', 'CUSTOMER_DATA', 'TICKET'
        )),

    CONSTRAINT chk_deletion_action
        CHECK (action IN ('WITHDRAW', 'DELETE_REQUEST', 'TOMBSTONE')),

    CONSTRAINT chk_deletion_status
        CHECK (status IN ('PENDING', 'COMPLETED', 'FAILED'))
);

CREATE INDEX IF NOT EXISTS idx_deletion_entity
    ON deletion_ledgers(entity_type, entity_id);

CREATE INDEX IF NOT EXISTS idx_deletion_status
    ON deletion_ledgers(status);

CREATE INDEX IF NOT EXISTS idx_deletion_requested_at
    ON deletion_ledgers(requested_at);

COMMENT ON TABLE deletion_ledgers IS
'CRM-63 / SEC-04: Sổ cái ghi nhận yêu cầu thu hồi/xóa dữ liệu, SLA invalidation ≤ 5 phút.';

COMMENT ON COLUMN deletion_ledgers.sla_deadline_at IS
'Thời hạn hoàn tất invalidation = requested_at + 5 phút (default column).';

COMMENT ON COLUMN deletion_ledgers.invalidated_at IS
'Thời điểm thực tế hoàn tất invalidation; phải ≤ sla_deadline_at để đạt SLA.';


-- ============================================================
-- 14b. TABLES: revoked_tokens & revoked_entities   (CRM-91 / Migration 006 / SEC-04)
-- Lưu trữ thu hồi bền vững cho token, user, knowledge source và case
-- ============================================================

CREATE TABLE IF NOT EXISTS revoked_tokens (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash  VARCHAR(128) NOT NULL UNIQUE,
    revoked_at  TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at  TIMESTAMPTZ
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'revoked_tokens'
          AND column_name = 'token_hash'
    ) THEN
        ALTER TABLE revoked_tokens ADD COLUMN token_hash VARCHAR(128);
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'revoked_tokens'
          AND column_name = 'token'
    ) THEN
        EXECUTE 'UPDATE revoked_tokens SET token_hash = encode(digest(token, ''sha256''), ''hex'') WHERE token_hash IS NULL AND token IS NOT NULL';
        EXECUTE 'ALTER TABLE revoked_tokens ALTER COLUMN token DROP NOT NULL';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'revoked_tokens'
          AND column_name = 'expires_at'
    ) THEN
        ALTER TABLE revoked_tokens ADD COLUMN expires_at TIMESTAMPTZ;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_revoked_tokens_token_hash
    ON revoked_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires_at
    ON revoked_tokens(expires_at);

CREATE TABLE IF NOT EXISTS revoked_entities (
    id                   UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    target_type          VARCHAR(20)  NOT NULL,
    target_id            VARCHAR(255) NOT NULL,
    reason               TEXT         NOT NULL DEFAULT 'Administrative revocation',
    revoked_at           TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cache_cleanup_due_at TIMESTAMPTZ  NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '5 minutes'),
    cache_cleaned        BOOLEAN      NOT NULL DEFAULT FALSE,
    cache_cleaned_at     TIMESTAMPTZ,

    CONSTRAINT chk_revoked_entity_target_type
        CHECK (target_type IN ('user', 'source', 'case')),

    CONSTRAINT uq_revoked_entity_target
        UNIQUE (target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_revoked_entities_lookup
    ON revoked_entities(target_type, target_id);

CREATE INDEX IF NOT EXISTS idx_revoked_entities_revoked_at
    ON revoked_entities(revoked_at);

COMMENT ON TABLE revoked_tokens IS
'CRM-91 / SEC-04: Danh sách SHA-256 hash của JWT access token bị thu hồi bền vững.';

COMMENT ON TABLE revoked_entities IS
'CRM-91 / SEC-04 / OPS-05: Thu hồi bền vững user, knowledge source và case kèm theo dõi dọn cache 5 phút.';


-- ============================================================
-- 14c. TABLES: ai_usage_meters & ai_package_usage_meters
--      (CRM-106 / Migration 009, CRM-116 / Migration 010 & CRM-118 / Migration 012 / OPS 06)
-- Bộ đếm ngân sách call, package, token và chi phí bền vững theo tháng
-- ============================================================

CREATE TABLE IF NOT EXISTS ai_usage_meters (
    id                    UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    year_month            VARCHAR(7)     NOT NULL UNIQUE,
    month_key             VARCHAR(7)     UNIQUE,
    package_count         INTEGER        NOT NULL DEFAULT 0,
    packages_count        INT            NOT NULL DEFAULT 0,
    call_count            INTEGER        NOT NULL DEFAULT 0,
    calls_count           INT            NOT NULL DEFAULT 0,
    total_calls           INTEGER        NOT NULL DEFAULT 0,
    success_calls         INTEGER        NOT NULL DEFAULT 0,
    failed_calls          INT            NOT NULL DEFAULT 0,
    retry_calls           INTEGER        NOT NULL DEFAULT 0,
    hold_calls            INTEGER        NOT NULL DEFAULT 0,
    hold_packages         INT            NOT NULL DEFAULT 0,
    input_tokens          INTEGER        NOT NULL DEFAULT 0,
    output_tokens         INTEGER        NOT NULL DEFAULT 0,
    input_tokens_total    BIGINT         NOT NULL DEFAULT 0,
    output_tokens_total   BIGINT         NOT NULL DEFAULT 0,
    estimated_cost_vnd    NUMERIC(14,2)  NOT NULL DEFAULT 0,
    total_cost_vnd        NUMERIC(14,2)  NOT NULL DEFAULT 0,
    monthly_package_cap   INT            NOT NULL DEFAULT 800,
    monthly_call_cap      INT            NOT NULL DEFAULT 1600,
    monthly_cost_cap_vnd  NUMERIC(14,2),
    extra_status_counts   JSONB          NOT NULL DEFAULT '{}'::JSONB,
    created_at            TIMESTAMPTZ    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_ai_usage_meters_non_negative
        CHECK (
            package_count >= 0
            AND call_count >= 0
            AND total_calls >= 0
            AND success_calls >= 0
            AND failed_calls >= 0
            AND retry_calls >= 0
            AND hold_calls >= 0
            AND input_tokens >= 0
            AND output_tokens >= 0
        )
);

ALTER TABLE ai_usage_meters
    ADD COLUMN IF NOT EXISTS month_key            VARCHAR(7),
    ADD COLUMN IF NOT EXISTS package_count        INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS packages_count       INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS call_count           INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS calls_count          INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_calls          INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS success_calls        INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS failed_calls         INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS retry_calls          INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS hold_calls           INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS hold_packages        INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS input_tokens         INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS output_tokens        INTEGER        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS input_tokens_total   BIGINT         NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS output_tokens_total  BIGINT         NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS estimated_cost_vnd   NUMERIC(14,2)  NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_cost_vnd       NUMERIC(14,2)  NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS monthly_package_cap  INT            NOT NULL DEFAULT 800,
    ADD COLUMN IF NOT EXISTS monthly_call_cap     INT            NOT NULL DEFAULT 1600,
    ADD COLUMN IF NOT EXISTS monthly_cost_cap_vnd NUMERIC(14,2),
    ADD COLUMN IF NOT EXISTS extra_status_counts  JSONB          NOT NULL DEFAULT '{}'::JSONB,
    ADD COLUMN IF NOT EXISTS created_at           TIMESTAMPTZ    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN IF NOT EXISTS updated_at           TIMESTAMPTZ    NOT NULL DEFAULT NOW();

UPDATE ai_usage_meters
SET
    month_key           = COALESCE(month_key, year_month),
    packages_count      = CASE WHEN packages_count = 0 AND package_count > 0 THEN package_count ELSE packages_count END,
    calls_count         = CASE WHEN calls_count = 0 AND call_count > 0 THEN call_count ELSE calls_count END,
    hold_packages       = CASE WHEN hold_packages = 0 AND hold_calls > 0 THEN hold_calls ELSE hold_packages END,
    input_tokens_total  = CASE WHEN input_tokens_total = 0 AND input_tokens > 0 THEN input_tokens::BIGINT ELSE input_tokens_total END,
    output_tokens_total = CASE WHEN output_tokens_total = 0 AND output_tokens > 0 THEN output_tokens::BIGINT ELSE output_tokens_total END
WHERE
    month_key IS NULL
    OR (packages_count = 0 AND package_count > 0)
    OR (calls_count = 0 AND call_count > 0)
    OR (hold_packages = 0 AND hold_calls > 0)
    OR (input_tokens_total = 0 AND input_tokens > 0)
    OR (output_tokens_total = 0 AND output_tokens > 0);

-- CRM-118 / Migration 012: đồng bộ hai chiều estimated_cost_vnd <-> total_cost_vnd cho dữ liệu cũ (idempotent)
UPDATE ai_usage_meters
SET
    estimated_cost_vnd = GREATEST(COALESCE(estimated_cost_vnd, 0), COALESCE(total_cost_vnd, 0)),
    total_cost_vnd     = GREATEST(COALESCE(estimated_cost_vnd, 0), COALESCE(total_cost_vnd, 0))
WHERE
    COALESCE(estimated_cost_vnd, 0) <> COALESCE(total_cost_vnd, 0);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_year_month
    ON ai_usage_meters(year_month);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_month_key
    ON ai_usage_meters(month_key);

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

DROP TRIGGER IF EXISTS trg_sync_ai_usage_meters_columns ON ai_usage_meters;
CREATE TRIGGER trg_sync_ai_usage_meters_columns
    BEFORE INSERT OR UPDATE ON ai_usage_meters
    FOR EACH ROW
    EXECUTE FUNCTION sync_ai_usage_meters_columns();

CREATE TABLE IF NOT EXISTS ai_package_usage_meters (
    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    year_month         VARCHAR(7)   NOT NULL,
    package_key        VARCHAR(150) NOT NULL,
    is_counted_package BOOLEAN      NOT NULL DEFAULT FALSE,
    call_count         INTEGER      NOT NULL DEFAULT 0,
    success_calls      INTEGER      NOT NULL DEFAULT 0,
    failed_calls       INTEGER      NOT NULL DEFAULT 0,
    retry_calls        INTEGER      NOT NULL DEFAULT 0,
    hold_calls         INTEGER      NOT NULL DEFAULT 0,
    input_tokens       INTEGER      NOT NULL DEFAULT 0,
    output_tokens      INTEGER      NOT NULL DEFAULT 0,
    estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0,
    last_status        VARCHAR(40),
    last_reason_code   VARCHAR(100),
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_ai_package_usage_month_key
        UNIQUE (year_month, package_key),

    CONSTRAINT chk_ai_package_usage_non_negative
        CHECK (
            call_count >= 0
            AND success_calls >= 0
            AND failed_calls >= 0
            AND retry_calls >= 0
            AND hold_calls >= 0
            AND input_tokens >= 0
            AND output_tokens >= 0
        )
);

ALTER TABLE ai_package_usage_meters
    ADD COLUMN IF NOT EXISTS is_counted_package BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS call_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS success_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS failed_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS retry_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS hold_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS input_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS output_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS last_status VARCHAR(40),
    ADD COLUMN IF NOT EXISTS last_reason_code VARCHAR(100),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_package_usage_month_key_idx
    ON ai_package_usage_meters(year_month, package_key);

CREATE INDEX IF NOT EXISTS idx_ai_package_usage_key
    ON ai_package_usage_meters(package_key);

COMMENT ON TABLE ai_usage_meters IS
'CRM-106 / CRM-116 / OPS 06: Bộ đếm ngân sách call, package, token và chi phí AI bền vững theo tháng (YYYY-MM).';

COMMENT ON TABLE ai_package_usage_meters IS
'CRM-106 / OPS 06: Bộ đếm số lượt gọi AI bền vững theo từng package_id / ticket_id.';


-- ============================================================
-- 14d. TABLE: system_controls   (CRM-116 / Migration 010 / SEC 08)
-- Bảng khóa kiểm soát khẩn cấp toàn hệ thống (AI Kill-Switch)
-- ============================================================

CREATE TABLE IF NOT EXISTS system_controls (
    control_key VARCHAR(64)  PRIMARY KEY,
    is_enabled  BOOLEAN      NOT NULL DEFAULT TRUE,
    reason      TEXT,
    updated_by  VARCHAR(255),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

INSERT INTO system_controls (control_key, is_enabled)
VALUES ('ai_generation_enabled', TRUE)
ON CONFLICT (control_key) DO NOTHING;

COMMENT ON TABLE system_controls IS
'CRM-116 / SEC-08: Bảng công tắc kiểm soát vận hành hệ thống bền vững (bao gồm AI Kill-Switch ai_generation_enabled).';

-- ============================================================
-- 15. VERIFY DATABASE
-- Kiểm tra dữ liệu khởi tạo
-- ============================================================

SELECT * FROM products ORDER BY code;

SELECT * FROM categories ORDER BY code;

SELECT * FROM system_controls ORDER BY control_key;

-- Migration 011 / 012: xác nhận các cột đồng bộ đã tồn tại (kỳ vọng 11 hàng)
SELECT
    table_name,
    column_name,
    data_type,
    is_nullable,
    column_default
FROM information_schema.columns
WHERE table_schema = 'public'
AND (table_name, column_name) IN (
    ('copilot_packages', 'retrieval_latency_ms'),
    ('copilot_packages', 'generation_latency_ms'),
    ('copilot_packages', 'estimated_cost_vnd'),
    ('tickets', 'internal_notes'),
    ('tickets', 'approved_commercial_decision'),
    ('ticket_notes', 'visibility'),
    ('ticket_notes', 'is_recipient_disclosable'),
    ('ai_usage_meters', 'estimated_cost_vnd'),
    ('ai_usage_meters', 'total_cost_vnd'),
    ('ai_usage_meters', 'monthly_cost_cap_vnd'),
    ('ai_package_usage_meters', 'estimated_cost_vnd')
)
ORDER BY table_name, column_name;

SELECT
    table_name
FROM information_schema.tables
WHERE table_schema = 'public'
AND table_type = 'BASE TABLE'
AND table_name IN (
    'users',
    'products',
    'categories',
    'knowledge_passages',
    'tickets',
    'ticket_notes',
    'copilot_packages',
    'run_ingestion_batches',
    'import_quarantine',
    'case_events',
    'customer_product_links',
    'audit_logs',
    'deletion_ledgers',
    'revoked_tokens',
    'revoked_entities',
    'ai_usage_meters',
    'ai_package_usage_meters',
    'system_controls'
)
ORDER BY table_name;


-- ============================================================
-- END OF SONGNHAT COPILOT DATABASE SCHEMA
-- ============================================================
