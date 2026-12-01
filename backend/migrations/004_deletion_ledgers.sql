-- ============================================================
-- Migration 004: deletion_ledgers   (CRM-63 / SEC-04)
-- SongNhat Copilot — Sổ cái thu hồi & xóa dữ liệu
-- Idempotent: an toàn khi chạy nhiều lần (CREATE TABLE IF NOT EXISTS)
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

COMMENT ON COLUMN deletion_ledgers.sla_deadline_at IS
'Thời hạn hoàn tất invalidation = requested_at + 5 phút (default column).';

COMMENT ON COLUMN deletion_ledgers.invalidated_at IS
'Thời điểm thực tế hoàn tất invalidation; phải ≤ sla_deadline_at để đạt SLA.';
