-- ============================================================
-- Migration 009: add_ai_usage_meters (CRM-106 / OPS 06)
-- Persist monthly call/package/token budget counters and
-- per-package call caps durably across Backend process restarts.
-- Idempotent & non-destructive: safe to re-run on live DBs.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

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

ALTER TABLE ai_usage_meters
    ADD COLUMN IF NOT EXISTS package_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS call_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS success_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS failed_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS retry_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS hold_calls INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS input_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS output_tokens INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS extra_status_counts JSONB NOT NULL DEFAULT '{}'::JSONB,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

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
    ADD COLUMN IF NOT EXISTS last_status VARCHAR(40),
    ADD COLUMN IF NOT EXISTS last_reason_code VARCHAR(100),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_package_usage_month_key_idx
    ON ai_package_usage_meters(year_month, package_key);

CREATE INDEX IF NOT EXISTS idx_ai_package_usage_key
    ON ai_package_usage_meters(package_key);
