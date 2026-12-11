-- ============================================================
-- Migration 008: add_hold_and_procedural_metadata (CRM-96)
-- Persist HOLD reason code, manual fallback payload, and
-- signed procedural whitelist metadata across reload (F5).
-- Idempotent: safe to re-run.
-- ============================================================

ALTER TABLE copilot_packages
    ADD COLUMN IF NOT EXISTS hold_reason_code VARCHAR(100),
    ADD COLUMN IF NOT EXISTS manual_fallback JSONB,
    ADD COLUMN IF NOT EXISTS procedural_metadata JSONB;
