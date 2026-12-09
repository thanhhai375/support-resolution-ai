# CRM-99 – OPS-08 Exit Export & Disaster Recovery Verification

**Verification date:** 2026-12-07
**Project:** Support Resolution Copilot
**Scope:** OPS-08 Exit Export and PostgreSQL Backup/Restore verification


## 1. Executive Summary

The OPS-08 Exit Export and PostgreSQL backup/restore verification
were successfully executed in the current development environment.

The PostgreSQL backup was restored into an isolated database named
`songnhat_restore_verify`, without overwriting the original
`songnhat_copilot` database.

All 14 public tables were restored. Row counts matched between
the original and restored databases.

**Overall technical verification result: PASS, with documented limitations.**

This result does not establish full production readiness or prove
recovery of a populated business dataset.

## 2. Environment

- PostgreSQL server: 17.6
- pg_dump: 17.6
- pg_restore: 17.6
- Original database: `songnhat_copilot`
- Verification database: `songnhat_restore_verify`
- Backup format: PostgreSQL custom archive
- Backup compression: gzip
- Backup file:
  `backups/songnhat_copilot_20261207_113045.dump`

## 3. Backup Verification

| Check | Result |
|---|---|
| Backup file exists | PASS |
| Backup archive readable by pg_restore --list | PASS |
| SHA-256 sidecar matches backup | PASS |
| Backup database version compatibility | PASS |
| Backup archive TOC entries | 119 |

### Backup SHA-256

`25346A18B1EB118A5B75343874DDCE759A1BD3A7FEAE3C86452CD85F66CF5D7A`

### Deletion Ledger Export

The backup script generated a CSV export for `deletion_ledgers`.

The CSV contains the header but no data rows.
This indicates zero deletion ledger records at backup time.

## 4. Restore Verification

The backup was restored into a newly created isolated database:

`songnhat_restore_verify`

Restore command used:

```bash
pg_restore --exit-on-error --no-owner --no-privileges \
  -U songnhat -d songnhat_restore_verify \
  /tmp/exit-verification.dump
```

Result: PASS. The command completed without errors.

The original database `songnhat_copilot` was not overwritten.

### 4.1 Schema Verification

| Check | Result |
|---|---:|
| Public tables in original database | 14 |
| Public tables in restored database | 14 |
| Foreign keys | 5 |
| Unvalidated foreign keys | 0 |
| Unvalidated constraints | 0 |

### 4.2 Row Count Comparison

| Table | Original | Restored |
|---|---:|---:|
| audit_logs | 2 | 2 |
| case_events | 0 | 0 |
| categories | 3 | 3 |
| copilot_packages | 0 | 0 |
| customer_product_links | 0 | 0 |
| deletion_ledgers | 0 | 0 |
| import_quarantine | 0 | 0 |
| knowledge_passages | 0 | 0 |
| products | 2 | 2 |
| revoked_tokens | 0 | 0 |
| run_ingestion_batches | 0 | 0 |
| ticket_notes | 0 | 0 |
| tickets | 0 | 0 |
| users | 0 | 0 |
| **Total** | **7** | **7** |

Result: All 14 table row counts matched.

### 4.3 Sequence and ID Verification

All 14 `id` columns use UUID.

Some columns use `gen_random_uuid()` as their default value.

No SERIAL, BIGSERIAL, IDENTITY columns or PostgreSQL sequences
were found in the restored public schema.

Result: No sequence restoration was required.

## 5. OPS-08 Exit Export Verification

Endpoint:

`GET /api/v1/admin/exit-export?format=zip`

The ADMIN export request completed successfully.

The ZIP contains:

- manifest
- cases.json
- knowledge_references.json
- mappings.json
- versions.json
- audit_logs.json

### Export Dataset Counts

| Dataset | Records |
|---|---:|
| cases | 0 |
| knowledge_references | 0 |
| mappings | 0 |
| versions | 1 |
| audit_logs | 2 |

The verification script `scripts/verify_exit_export.py`
returned PASS.

The export passed ZIP/CRC, dataset presence, unique ID,
mapping reference, citation reference and version checks.

A neutral SQLite import was independently reopened and checked.
`PRAGMA foreign_key_check` returned no violations.

### Evidence SHA-256

Exit Export ZIP:

`11154FF7CA14E1F99C8A5E489062772217B1CC3AFCCECFAA6D2EE8B88E9BB5C0`

Neutral SQLite:

`3063138DB50428C5EFD826E53F1D4F2FE13DF398FD0FD6EEC8EB62448902B868`

Verification report JSON:

`F231D5355D8111AAC2589E52160160D42B8F13C0973C191309BD4F6FC6591E8D`

## 6. Limitations and Risks

1. The current business dataset is sparsely populated.
   Users, tickets and knowledge passages contain zero records.

2. Matching row counts prove count consistency, not byte-for-byte
   equality of every database record.

3. The OPS-08 export covers five datasets only.
   Other data such as products, categories, users, revoked tokens,
   ticket notes, attachments, deletion ledgers and Operaton process
   data require separate handling or documented exclusion.

4. The current environment uses `backend/.env.example`.
   Production secrets and deployment security have not been verified.

5. The Compose configuration previously referenced
   `operaton/operaton:latest`.
   A pinned production image version has not been verified.

6. RTO/RPO targets have not been demonstrated through a timed
   production-like disaster recovery exercise.

7. This verification does not prove recovery of a populated
   production business dataset.

## 7. Final Assessment

| Area | Assessment |
|---|---|
| OPS-08 Exit Export | PASS |
| ZIP integrity and neutral import | PASS |
| PostgreSQL backup archive | PASS |
| Backup checksum | PASS |
| Isolated database restore | PASS |
| Schema and constraints | PASS |
| Row count consistency | PASS |
| UUID/sequence verification | PASS |
| Production readiness | NOT VERIFIED |
| Full business-data recovery | NOT VERIFIED |
| Timed RTO/RPO exercise | NOT VERIFIED |

**Conclusion:**

CRM-99 technical verification of the current OPS-08 Exit Export
and PostgreSQL backup/restore workflow passed.

Production readiness and full business-data recovery remain
subject to the limitations above and further operational testing.

## 8. Retained Evidence

- `backups/songnhat_copilot_20261207_113045.dump`
- `backups/songnhat_copilot_20261207_113045.dump.sha256`
- `backups/songnhat_copilot_20261207_113045.ledger.csv`
- `evidence/exit-export-neutral.sqlite3`
- `docs/ops/ops08-exit-export-verification.md`
- `docs/ops/deployment-and-operations-runbook.md`
- `docs/ops/exit-playbook.md`
- `docs/ops/disaster-recovery-drill.md`

The isolated verification database `songnhat_restore_verify`
is retained for inspection.

---

**Report status:** Completed based on command outputs observed on 2026-12-07.
