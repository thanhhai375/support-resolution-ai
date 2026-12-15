-- ============================================================
-- Migration 010: create_ai_usage_metering (CRM-116 / OPS 02 / OPS 06 / SEC 08)
-- Extends ai_usage_meters (non-destructively preserving CRM-106 columns),
-- adds bidirectional sync trigger between CRM-106 and CRM-115/116 columns,
-- creates system_controls (with SEC-08 kill-switch seed),
-- and adds OPS 02 latency split & estimated cost columns to copilot_packages.
-- Idempotent & non-destructive: safe to re-run multiple times.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ------------------------------------------------------------
-- 1. TABLE: ai_usage_meters (CRM-106 + CRM-115/CRM-116 unified)
-- ------------------------------------------------------------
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

-- Non-destructive additive columns for existing DBs created by Migration 009
ALTER TABLE ai_usage_meters
    ADD COLUMN IF NOT EXISTS month_key            VARCHAR(7),
    ADD COLUMN IF NOT EXISTS packages_count       INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS calls_count          INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS failed_calls         INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS hold_packages        INT            NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS input_tokens_total   BIGINT         NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS output_tokens_total  BIGINT         NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_cost_vnd       NUMERIC(14,2)  NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS monthly_package_cap  INT            NOT NULL DEFAULT 800,
    ADD COLUMN IF NOT EXISTS monthly_call_cap     INT            NOT NULL DEFAULT 1600,
    ADD COLUMN IF NOT EXISTS monthly_cost_cap_vnd NUMERIC(14,2),
    ADD COLUMN IF NOT EXISTS updated_at           TIMESTAMPTZ    NOT NULL DEFAULT NOW();

-- Backfill existing CRM-106 rows into CRM-115/116 columns idempotently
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

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_year_month
    ON ai_usage_meters(year_month);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_usage_meters_month_key
    ON ai_usage_meters(month_key);

-- Bidirectional sync trigger between CRM-106 and CRM-115/116 columns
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
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_ai_usage_meters_columns ON ai_usage_meters;
CREATE TRIGGER trg_sync_ai_usage_meters_columns
    BEFORE INSERT OR UPDATE ON ai_usage_meters
    FOR EACH ROW
    EXECUTE FUNCTION sync_ai_usage_meters_columns();

-- ------------------------------------------------------------
-- 2. TABLE: system_controls (CRM-116 / SEC 08 Kill-Switch)
-- ------------------------------------------------------------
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

-- ------------------------------------------------------------
-- 3. TABLE: copilot_packages (CRM-116 / OPS 02 latency split & cost)
-- ------------------------------------------------------------
ALTER TABLE copilot_packages
    ADD COLUMN IF NOT EXISTS retrieval_latency_ms  INT,
    ADD COLUMN IF NOT EXISTS generation_latency_ms INT,
    ADD COLUMN IF NOT EXISTS estimated_cost_vnd    NUMERIC(12,2);
