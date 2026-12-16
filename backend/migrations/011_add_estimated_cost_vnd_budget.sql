-- ============================================================
-- Migration 011: add_estimated_cost_vnd_budget (CRM-118 / OPS 06 / DEL 06)
-- Adds idempotent estimated_cost_vnd columns (DEFAULT 0) to ai_usage_meters,
-- ai_package_usage_meters, and copilot_packages, and keeps estimated_cost_vnd
-- bidirectionally synchronized with total_cost_vnd on ai_usage_meters.
-- Idempotent & non-destructive: zero destructive DDL statements.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

ALTER TABLE ai_usage_meters
    ADD COLUMN IF NOT EXISTS estimated_cost_vnd   NUMERIC(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_cost_vnd       NUMERIC(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS monthly_cost_cap_vnd NUMERIC(14,2);

UPDATE ai_usage_meters
SET
    estimated_cost_vnd = GREATEST(COALESCE(estimated_cost_vnd, 0), COALESCE(total_cost_vnd, 0)),
    total_cost_vnd     = GREATEST(COALESCE(estimated_cost_vnd, 0), COALESCE(total_cost_vnd, 0))
WHERE
    COALESCE(estimated_cost_vnd, 0) <> COALESCE(total_cost_vnd, 0);

ALTER TABLE ai_package_usage_meters
    ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(14,2) NOT NULL DEFAULT 0;

ALTER TABLE copilot_packages
    ADD COLUMN IF NOT EXISTS estimated_cost_vnd NUMERIC(12,2) DEFAULT 0;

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
