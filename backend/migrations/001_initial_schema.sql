
-- ============================================================
-- PROJECT: SONGNHAT COPILOT
-- DATABASE: PostgreSQL
-- DESCRIPTION: Database schema initialization
-- ============================================================

-- 1. EXTENSION
CREATE EXTENSION IF NOT EXISTS pgcrypto;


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

    -- CRM-61 / CRM-96 / CRM-116 / CRM-117 / CRM-118: Telemetry, Split Latency (OPS 02), Cost (OPS 06), Grounding, HOLD & Procedural Whitelist metadata
    model_version VARCHAR(100),
    prompt_version VARCHAR(100),
    token_usage JSONB DEFAULT '{}'::JSONB,
    retrieval_latency_ms INT,
    generation_latency_ms INT,
    estimated_cost_vnd NUMERIC(12,2) DEFAULT 0,
    latency_ms DOUBLE PRECISION,
    package_status VARCHAR(30) DEFAULT 'COMPLETED',
    hold_reason TEXT,
    hold_reason_code VARCHAR(100),
    manual_fallback JSONB,
    procedural_metadata JSONB,
    grounding_score DOUBLE PRECISION,

    -- CRM-92 (REV 02, 04, 05, 07): Gắn kết phê duyệt 1 ngày làm việc & 9 trạng thái đầu ra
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


-- ============================================================
-- 7. INDEXES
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

CREATE INDEX IF NOT EXISTS idx_copilot_missing_facts
    ON copilot_packages USING GIN(missing_facts);

CREATE INDEX IF NOT EXISTS idx_copilot_citations
    ON copilot_packages USING GIN(citations);


-- ============================================================
-- 8. TABLE: deletion_ledgers   (CRM-63 / SEC-04)
-- Sổ cái thu hồi tài liệu & xóa dữ liệu khách hàng (SLA ≤ 5 phút)
-- ============================================================

CREATE TABLE IF NOT EXISTS deletion_ledgers (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),

    entity_type     VARCHAR(50)  NOT NULL,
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


-- ============================================================
-- 8b. TABLES: revoked_tokens & revoked_entities   (CRM-91 / SEC-04)
-- ============================================================

CREATE TABLE IF NOT EXISTS revoked_tokens (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash  VARCHAR(128) NOT NULL UNIQUE,
    revoked_at  TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at  TIMESTAMPTZ
);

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


-- ============================================================
-- 8c. TABLES: ai_usage_meters & ai_package_usage_meters (CRM-106 / OPS 06)
-- Bộ đếm ngân sách call, package và token bền vững theo tháng
-- ============================================================

CREATE TABLE IF NOT EXISTS ai_usage_meters (
    id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    year_month          VARCHAR(7)   NOT NULL UNIQUE,
    package_count       INTEGER      NOT NULL DEFAULT 0,
    call_count          INTEGER      NOT NULL DEFAULT 0,
    total_calls         INTEGER      NOT NULL DEFAULT 0,
    success_calls       INTEGER      NOT NULL DEFAULT 0,
    failed_calls        INTEGER      NOT NULL DEFAULT 0,
    retry_calls         INTEGER      NOT NULL DEFAULT 0,
    hold_calls          INTEGER      NOT NULL DEFAULT 0,
    input_tokens        INTEGER      NOT NULL DEFAULT 0,
    output_tokens       INTEGER      NOT NULL DEFAULT 0,
    estimated_cost_vnd  NUMERIC(14,2) NOT NULL DEFAULT 0,
    total_cost_vnd      NUMERIC(14,2) NOT NULL DEFAULT 0,
    monthly_cost_cap_vnd NUMERIC(14,2),
    extra_status_counts JSONB        NOT NULL DEFAULT '{}'::JSONB,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,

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

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_year_month
    ON ai_usage_meters(year_month);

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

CREATE INDEX IF NOT EXISTS idx_ai_package_usage_key
    ON ai_package_usage_meters(package_key);


-- ============================================================
-- 9. COMMENTS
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


-- ============================================================
-- 9. VERIFY DATABASE
-- Kiểm tra dữ liệu khởi tạo
-- ============================================================

SELECT * FROM products ORDER BY code;

SELECT * FROM categories ORDER BY code;

SELECT
    table_name
FROM information_schema.tables
WHERE table_schema = 'public'
AND table_type = 'BASE TABLE'
AND table_name IN (
    'products',
    'categories',
    'knowledge_passages',
    'tickets',
    'copilot_packages'
)
ORDER BY table_name;


-- ============================================================
-- END OF SONGNHAT COPILOT DATABASE SCHEMA
-- ============================================================
