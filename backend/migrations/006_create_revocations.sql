-- ============================================================
-- Migration 006: create_revocations   (CRM-91 / SEC-04 / REV-03)
-- SongNhat Copilot — Lưu trữ thu hồi bền vững (Token, User, Source, Case)
-- Idempotent: an toàn khi chạy nhiều lần trên cả CSDL mới và CSDL cũ
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Bảng lưu hash của các JWT access token bị thu hồi (Logout / Token Blacklist)
CREATE TABLE IF NOT EXISTS revoked_tokens (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash  VARCHAR(128) NOT NULL UNIQUE,
    revoked_at  TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at  TIMESTAMPTZ
);

-- Tương thích ngược nếu bảng revoked_tokens cũ từng được tạo với cột `token`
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

-- 2. Bảng lưu thu hồi quyền thực thể (user, source, case) kèm SLA dọn cache 5 phút (OPS 05)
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
