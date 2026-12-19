-- ==============================================================
-- scripts/replay_deletion_ledger.sql
-- CRM-80 / CRM-63: Deletion Ledger Replay after pg_restore
-- Assumes temp table _replay_deletion_ledgers has already been
-- created and populated in the current psql session.
-- ==============================================================

BEGIN;
SET LOCAL client_min_messages = warning;

CREATE TABLE IF NOT EXISTS deletion_ledgers (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_type     VARCHAR(50)  NOT NULL,
    entity_id       VARCHAR(255) NOT NULL,
    action          VARCHAR(30) NOT NULL,
    reason          TEXT        NOT NULL,
    requested_by    VARCHAR(255) NOT NULL,
    requested_at    TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sla_deadline_at TIMESTAMPTZ  NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '5 minutes'),
    invalidated_at  TIMESTAMPTZ,
    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    audit_metadata  JSONB       NOT NULL DEFAULT '{}'::JSONB,
    CONSTRAINT chk_deletion_entity_type
        CHECK (entity_type IN ('DOCUMENT', 'KNOWLEDGE_PASSAGE', 'CUSTOMER_DATA', 'TICKET')),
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

UPDATE _replay_deletion_ledgers
SET
    id              = COALESCE(id, gen_random_uuid()),
    entity_type     = UPPER(BTRIM(entity_type)),
    entity_id       = BTRIM(entity_id),
    action          = UPPER(BTRIM(action)),
    reason          = COALESCE(NULLIF(reason, ''), 'Replayed from deletion_ledgers during DB restore'),
    requested_by    = COALESCE(NULLIF(BTRIM(requested_by), ''), 'restore-replay'),
    requested_at    = COALESCE(requested_at, CURRENT_TIMESTAMP),
    sla_deadline_at = COALESCE(sla_deadline_at, COALESCE(requested_at, CURRENT_TIMESTAMP) + INTERVAL '5 minutes'),
    status          = UPPER(COALESCE(NULLIF(BTRIM(status), ''), 'PENDING')),
    audit_metadata  = CASE
                          WHEN audit_metadata IS NOT NULL AND jsonb_typeof(audit_metadata) = 'object'
                              THEN audit_metadata
                          ELSE '{}'::jsonb
                      END;

CREATE TEMP TABLE _dedup_replay_ledgers AS
SELECT DISTINCT ON (id)
    id,
    entity_type,
    entity_id,
    action,
    reason,
    requested_by,
    requested_at,
    sla_deadline_at,
    invalidated_at,
    status,
    audit_metadata
FROM _replay_deletion_ledgers
WHERE entity_type IS NOT NULL
  AND entity_id IS NOT NULL
  AND action IS NOT NULL
ORDER BY id, invalidated_at DESC NULLS LAST, requested_at DESC;

CREATE TEMP TABLE _replay_counts (
    synced_count integer NOT NULL DEFAULT 0,
    replayed_count integer NOT NULL DEFAULT 0,
    affected_targets integer NOT NULL DEFAULT 0,
    knowledge_affected integer NOT NULL DEFAULT 0,
    tickets_affected integer NOT NULL DEFAULT 0,
    customer_links_affected integer NOT NULL DEFAULT 0,
    case_events_affected integer NOT NULL DEFAULT 0
);

DO $$
DECLARE
    v_synced integer := 0;
    v_replayed integer := 0;
    v_kp_upd integer := 0;
    v_kp_del integer := 0;
    v_tk_upd integer := 0;
    v_tk_del integer := 0;
    v_cpl_upd integer := 0;
    v_cpl_del integer := 0;
    v_ce_upd integer := 0;
    v_ce_del integer := 0;
    v_rev integer := 0;
BEGIN
    INSERT INTO deletion_ledgers (
        id, entity_type, entity_id, action, reason,
        requested_by, requested_at, sla_deadline_at,
        invalidated_at, status, audit_metadata
    )
    SELECT
        id,
        entity_type,
        entity_id,
        action,
        reason,
        requested_by,
        requested_at,
        sla_deadline_at,
        CASE
            WHEN status IN ('PENDING', 'COMPLETED') THEN COALESCE(invalidated_at, CURRENT_TIMESTAMP)
            ELSE invalidated_at
        END,
        CASE
            WHEN status = 'PENDING' THEN 'COMPLETED'
            ELSE status
        END,
        audit_metadata
    FROM _dedup_replay_ledgers
    ON CONFLICT (id) DO UPDATE SET
        invalidated_at = COALESCE(deletion_ledgers.invalidated_at, EXCLUDED.invalidated_at, CURRENT_TIMESTAMP),
        status = CASE
            WHEN EXCLUDED.status = 'COMPLETED' OR deletion_ledgers.status = 'COMPLETED' THEN 'COMPLETED'
            ELSE EXCLUDED.status
        END,
        audit_metadata = (
            CASE
                WHEN jsonb_typeof(deletion_ledgers.audit_metadata) = 'object'
                    THEN deletion_ledgers.audit_metadata
                ELSE '{}'::jsonb
            END
            || EXCLUDED.audit_metadata
        );

    GET DIAGNOSTICS v_synced = ROW_COUNT;

    CREATE TEMP TABLE _active_replays AS
    SELECT DISTINCT ON (dl.id)
        dl.id,
        dl.entity_type,
        dl.entity_id,
        dl.action,
        dl.requested_at
    FROM deletion_ledgers dl
    WHERE dl.status IN ('PENDING', 'COMPLETED')
    ORDER BY dl.id, dl.requested_at ASC;

    SELECT COUNT(*) INTO v_replayed FROM _active_replays;

    IF to_regclass('public.knowledge_passages') IS NOT NULL THEN
        UPDATE knowledge_passages kp
        SET
            is_approved = FALSE,
            approved_at = NULL,
            approved_by = NULL,
            updated_at  = CURRENT_TIMESTAMP,
            metadata    = (
                CASE WHEN jsonb_typeof(kp.metadata) = 'object' THEN kp.metadata ELSE '{}'::jsonb END
                || jsonb_build_object(
                    'status', 'withdrawn',
                    'effective_status', 'withdrawn',
                    'revoked', true,
                    'deletion_action', 'WITHDRAW',
                    'replayed_at', to_char(CURRENT_TIMESTAMP AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')
                )
            )
        FROM _active_replays r
        WHERE r.entity_type IN ('DOCUMENT', 'KNOWLEDGE_PASSAGE')
          AND r.action = 'WITHDRAW'
          AND (
              kp.id::text = r.entity_id
              OR kp.document_code = r.entity_id
              OR (r.entity_type = 'DOCUMENT' AND kp.document_name = r.entity_id)
          );
        GET DIAGNOSTICS v_kp_upd = ROW_COUNT;

        DELETE FROM knowledge_passages kp
        USING _active_replays r
        WHERE r.entity_type IN ('DOCUMENT', 'KNOWLEDGE_PASSAGE')
          AND r.action IN ('DELETE_REQUEST', 'TOMBSTONE')
          AND (
              kp.id::text = r.entity_id
              OR kp.document_code = r.entity_id
              OR (r.entity_type = 'DOCUMENT' AND kp.document_name = r.entity_id)
          );
        GET DIAGNOSTICS v_kp_del = ROW_COUNT;
    END IF;

    IF to_regclass('public.tickets') IS NOT NULL THEN
        UPDATE tickets t
        SET
            status        = 'CLOSED',
            description   = '[WITHDRAWN BY DELETION LEDGER]',
            serial_number = NULL,
            updated_at    = CURRENT_TIMESTAMP
        FROM _active_replays r
        WHERE r.entity_type = 'TICKET'
          AND r.action = 'WITHDRAW'
          AND (t.id::text = r.entity_id OR t.ticket_number = r.entity_id);
        GET DIAGNOSTICS v_tk_upd = ROW_COUNT;

        DELETE FROM tickets t
        USING _active_replays r
        WHERE r.entity_type = 'TICKET'
          AND r.action IN ('DELETE_REQUEST', 'TOMBSTONE')
          AND (t.id::text = r.entity_id OR t.ticket_number = r.entity_id);
        GET DIAGNOSTICS v_tk_del = ROW_COUNT;
    END IF;

    IF to_regclass('public.customer_product_links') IS NOT NULL THEN
        UPDATE customer_product_links cpl
        SET
            link_status   = 'rejected',
            conflict_note = LEFT(
                CASE
                    WHEN COALESCE(cpl.conflict_note, '') LIKE '%[WITHDRAWN BY DELETION LEDGER]%'
                        THEN cpl.conflict_note
                    WHEN COALESCE(cpl.conflict_note, '') = ''
                        THEN '[WITHDRAWN BY DELETION LEDGER]'
                    ELSE cpl.conflict_note || ' [WITHDRAWN BY DELETION LEDGER]'
                END,
                1000
            ),
            updated_at    = CURRENT_TIMESTAMP
        FROM _active_replays r
        WHERE r.entity_type = 'CUSTOMER_DATA'
          AND r.action = 'WITHDRAW'
          AND (cpl.id::text = r.entity_id OR cpl.link_id = r.entity_id OR cpl.account_key = r.entity_id);
        GET DIAGNOSTICS v_cpl_upd = ROW_COUNT;

        DELETE FROM customer_product_links cpl
        USING _active_replays r
        WHERE r.entity_type = 'CUSTOMER_DATA'
          AND r.action IN ('DELETE_REQUEST', 'TOMBSTONE')
          AND (cpl.id::text = r.entity_id OR cpl.link_id = r.entity_id OR cpl.account_key = r.entity_id);
        GET DIAGNOSTICS v_cpl_del = ROW_COUNT;
    END IF;

    IF to_regclass('public.case_events') IS NOT NULL THEN
        UPDATE case_events ce
        SET
            original_text = '[WITHDRAWN BY DELETION LEDGER]',
            serial_number = NULL,
            updated_at    = CURRENT_TIMESTAMP
        FROM _active_replays r
        WHERE r.entity_type IN ('CUSTOMER_DATA', 'TICKET')
          AND r.action = 'WITHDRAW'
          AND (
              (r.entity_type = 'CUSTOMER_DATA' AND (ce.id::text = r.entity_id OR ce.account_key = r.entity_id OR ce.event_id = r.entity_id OR ce.case_key = r.entity_id))
              OR
              (r.entity_type = 'TICKET' AND (ce.id::text = r.entity_id OR ce.case_key = r.entity_id))
          );
        GET DIAGNOSTICS v_ce_upd = ROW_COUNT;

        DELETE FROM case_events ce
        USING _active_replays r
        WHERE r.entity_type IN ('CUSTOMER_DATA', 'TICKET')
          AND r.action IN ('DELETE_REQUEST', 'TOMBSTONE')
          AND (
              (r.entity_type = 'CUSTOMER_DATA' AND (ce.id::text = r.entity_id OR ce.account_key = r.entity_id OR ce.event_id = r.entity_id OR ce.case_key = r.entity_id))
              OR
              (r.entity_type = 'TICKET' AND (ce.id::text = r.entity_id OR ce.case_key = r.entity_id))
          );
        GET DIAGNOSTICS v_ce_del = ROW_COUNT;
    END IF;

    -- CRM-124 / SEC-04: re-apply source revocations into revoked_entities (not part of old dump)
    IF to_regclass('public.revoked_entities') IS NOT NULL THEN
        INSERT INTO revoked_entities (target_type, target_id, reason, cache_cleaned, cache_cleaned_at)
        SELECT DISTINCT ON (r.entity_id)
            'source', r.entity_id, 'Replayed from deletion_ledgers during DB restore', TRUE, CURRENT_TIMESTAMP
        FROM _active_replays r
        WHERE r.entity_type IN ('DOCUMENT', 'KNOWLEDGE_PASSAGE')
          AND r.action IN ('WITHDRAW', 'DELETE_REQUEST', 'TOMBSTONE')
        ORDER BY r.entity_id, r.requested_at ASC
        ON CONFLICT (target_type, target_id) DO NOTHING;
        GET DIAGNOSTICS v_rev = ROW_COUNT;
    END IF;

    UPDATE deletion_ledgers dl
    SET
        status         = 'COMPLETED',
        invalidated_at = COALESCE(dl.invalidated_at, CURRENT_TIMESTAMP),
        audit_metadata = (
            CASE WHEN jsonb_typeof(dl.audit_metadata) = 'object' THEN dl.audit_metadata ELSE '{}'::jsonb END
            || jsonb_build_object(
                'last_replayed_at',
                to_char(CURRENT_TIMESTAMP AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')
            )
        )
    FROM _active_replays r
    WHERE dl.id = r.id;

    INSERT INTO _replay_counts (
        synced_count, replayed_count, affected_targets,
        knowledge_affected, tickets_affected, customer_links_affected, case_events_affected
    ) VALUES (
        v_synced,
        v_replayed,
        v_kp_upd + v_kp_del + v_tk_upd + v_tk_del + v_cpl_upd + v_cpl_del + v_ce_upd + v_ce_del,
        v_kp_upd + v_kp_del,
        v_tk_upd + v_tk_del,
        v_cpl_upd + v_cpl_del,
        v_ce_upd + v_ce_del
    );
END $$;

COMMIT;

SELECT
    'SYNCED=' || synced_count
    || ' | REPLAYED=' || replayed_count
    || ' | AFFECTED_TARGETS=' || affected_targets
    || ' (knowledge=' || knowledge_affected
    || ', tickets=' || tickets_affected
    || ', customer_links=' || customer_links_affected
    || ', case_events=' || case_events_affected || ')'
FROM _replay_counts;
