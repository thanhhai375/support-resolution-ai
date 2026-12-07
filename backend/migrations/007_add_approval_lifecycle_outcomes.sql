-- ============================================================
-- Migration 007: add_approval_lifecycle_outcomes   (CRM-92 / REV 02, 03, 04, 05, 07)
-- SongNhat Copilot — Gắn kết phê duyệt 1 ngày làm việc, tự hủy hiệu lực & 9 trạng thái đầu ra
-- Idempotent: an toàn khi chạy nhiều lần
-- ============================================================

-- 1. Bổ sung cột người nhận dự kiến trên bảng tickets (phục vụ đối chiếu đổi recipient REV 02/07)
ALTER TABLE tickets
    ADD COLUMN IF NOT EXISTS intended_recipient VARCHAR(255);

-- 2. Bổ sung các cột kiểm soát phê duyệt & vòng đời đầu ra trên bảng copilot_packages
ALTER TABLE copilot_packages
    ADD COLUMN IF NOT EXISTS intended_recipient  VARCHAR(255),
    ADD COLUMN IF NOT EXISTS approved_text_hash  VARCHAR(128),
    ADD COLUMN IF NOT EXISTS source_versions     JSONB        NOT NULL DEFAULT '{}'::JSONB,
    ADD COLUMN IF NOT EXISTS policy_version      VARCHAR(100),
    ADD COLUMN IF NOT EXISTS approval_expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS invalidation_reason TEXT,
    ADD COLUMN IF NOT EXISTS outcome_status      VARCHAR(50)  NOT NULL DEFAULT 'draft',
    ADD COLUMN IF NOT EXISTS outcome_evidence    JSONB        NOT NULL DEFAULT '{}'::JSONB;

-- 3. Ràng buộc CHECK cho đúng 9 trạng thái vòng đời đầu ra tách biệt với trạng thái ticket (REV 05)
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

CREATE INDEX IF NOT EXISTS idx_copilot_outcome_status
    ON copilot_packages(outcome_status);

CREATE INDEX IF NOT EXISTS idx_copilot_approval_expires_at
    ON copilot_packages(approval_expires_at);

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
