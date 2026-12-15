-- ============================================================
-- Migration 010: add_split_latency_columns (CRM-117 / OPS 02 / DAT 07 / SUP 06)
-- 1. OPS 02: Persist separated retrieval_latency_ms and generation_latency_ms
--    alongside total latency_ms on copilot_packages.
-- 2. DAT 07 & SUP 06: Add optional internal_notes & approved_commercial_decision
--    columns on tickets and visibility flags on ticket_notes.
-- Idempotent & non-destructive: safe to re-run on live DBs.
-- ============================================================

ALTER TABLE copilot_packages
    ADD COLUMN IF NOT EXISTS retrieval_latency_ms DOUBLE PRECISION DEFAULT 0,
    ADD COLUMN IF NOT EXISTS generation_latency_ms DOUBLE PRECISION DEFAULT 0;

ALTER TABLE tickets
    ADD COLUMN IF NOT EXISTS internal_notes TEXT,
    ADD COLUMN IF NOT EXISTS approved_commercial_decision JSONB;

ALTER TABLE ticket_notes
    ADD COLUMN IF NOT EXISTS visibility VARCHAR(30) NOT NULL DEFAULT 'internal',
    ADD COLUMN IF NOT EXISTS is_recipient_disclosable BOOLEAN NOT NULL DEFAULT FALSE;
