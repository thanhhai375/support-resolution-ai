# CRM-99 – OPS-08 Exit Export & Disaster Recovery Verification

**Verification date:** 2026-12-12
**Project:** Support Resolution Copilot
**Scope:** OPS-08 Exit Export, PostgreSQL Backup/Restore, Audit Log Recovery and DEL-04 Operational Runbooks
**Environment:** Docker Compose development/verification environment
**Status:** Historical CRM-99 verification retained; 2026-12-18 OPS-04 isolated restore and synthetic deletion-ledger replay supplement recorded. Production readiness and final Exit Acceptance remain unverified.

---

## 1. Executive Summary

CRM-99 verifies the OPS-08 Exit Export workflow, PostgreSQL backup and restore procedures, audit log recovery, and operational documentation required by DEL-04.

The PostgreSQL backup and isolated restore verification completed successfully on 2026-12-12.

A post-audit-recovery PostgreSQL backup was created and validated. It was restored into an isolated verification database:

`songnhat_crm99_dr_verify_20261212`

The restore completed without errors. All 15 public tables were restored, all five foreign keys were validated, and row counts matched between the source database snapshot and the isolated restore database.

The audit log recovery procedure also completed successfully. Five historical audit log records were recovered and verified in the current database.

A fresh OPS-08 Exit Export was generated after recovery and independently verified using the neutral verifier. The verifier returned `PASS` with exit code `0`. The resulting SQLite database passed `PRAGMA integrity_check` and had no violations reported by `PRAGMA foreign_key_check`.

The fresh export contains seven audit log records: the five previously recovered historical records and two additional login audit records generated during subsequent verification activity.

**Current assessment:**

- PostgreSQL backup archive: PASS
- PostgreSQL isolated restore: PASS (historical 2026-12-12 verification)
- OPS-04 isolated restore on 2026-12-18: PASS — DEMO/sample data only
- Deletion Ledger replay and second-run idempotency: PASS — one synthetic WITHDRAW case
- Restore schema and row-count consistency: PASS
- Historical audit log recovery: PASS
- Fresh post-recovery OPS-08 export: PASS – technical verification
- Neutral SQLite integrity and foreign-key checks: PASS
- DEL-04 operational documentation: Documented – final review required
- Production readiness: NOT VERIFIED
- Full business-data recovery and handover completeness: NOT VERIFIED
- Timed RTO/RPO exercise: NOT VERIFIED

Historical note: the 2026-12-12 export had three empty business datasets. This limitation is superseded for the latest CRM-125 DEMO verification by Section 13 (2026-12-18); Production/customer-data completeness remains unverified.

---

## 2. Environment

- Project: Support Resolution Copilot
- PostgreSQL server version: 17.6
- PostgreSQL driver: psycopg2-binary 2.9.13
- Original database: `songnhat_copilot`
- Isolated restore database: `songnhat_crm99_dr_verify_20261212`
- Backup format: PostgreSQL custom archive
- Deployment method: Docker Compose
- Backend: FastAPI
- Workflow engine: Operaton
- Frontend: React/Nginx

The verification was performed in the current Docker Compose development/verification environment. It does not represent a complete production infrastructure acceptance test.

---

## 3. PostgreSQL Backup Verification

A post-audit-recovery backup was created:

`backups/crm99-post-audit-recovery-20261212.dump`

### 3.1. Backup archive verification

| Check | Result |
|---|---|
| Backup file created | PASS |
| `pg_restore --list` | PASS |
| PostgreSQL custom archive readable | PASS |
| Restore completed with `--exit-on-error` | PASS |

### 3.2. Backup SHA-256

`30E7B664A234D3451FD1DF1C961363D562092E934BDFB311555CBD5CCAE41CD3`

The backup was retained as evidence for the 2026-12-12 restore verification.

---

## 4. Audit Log Recovery Verification

Historical audit log records were recovered from the isolated old PostgreSQL data source.

The recovery procedure used a SQL export and a transaction-based verification process.

SQL evidence:

`evidence/CRM-99/old-audit-logs.sql`

SHA-256:

`49F9A3019CD21B8D6962F7F3C57AFAFC56376520B01DD05565E1B83F144C29F9`

A pre-recovery database backup was retained:

`backups/crm99-pre-audit-recovery-20261212.dump`

SHA-256:

`B2CA3D8DDC6E272C66BACC59AE1D08872C97F4225280CD3F7A3F9ED220E42443`

### 4.1. Recovery result

| Check | Result |
|---|---:|
| Historical audit log records recovered | 5 |
| Unique audit log IDs | 5 |
| Login events | 5 |
| Successful login events | 5 |
| Duplicate recovered IDs | 0 |

The five recovered historical records were verified in the current database.

### 4.2. Recovery limitations

This verifies recovery of the five historical audit log records identified in the old database.

It does not prove that every historical application record or every item of business data was recovered.

The five-record count refers to the historical recovery operation. It is not the final audit log count in the subsequent OPS-08 export.

---

## 5. PostgreSQL Restore Verification

The post-audit-recovery backup was restored into an isolated database:

`songnhat_crm99_dr_verify_20261212`

Restore command:

```bash
pg_restore --exit-on-error --single-transaction \
  --no-owner --no-privileges \
  -d songnhat_crm99_dr_verify_20261212 \
  /tmp/crm99-post-audit-recovery-20261212.dump
```

The restore completed successfully.

The original `songnhat_copilot` database was not overwritten.

### 5.1. Schema and constraint verification

| Check | Result |
|---|---:|
| Public tables in restored database | 15 |
| Foreign keys | 5 |
| Unvalidated foreign keys | 0 |
| Restore errors | 0 |

### 5.2. Row count comparison

The following counts were compared between the source database snapshot used for the backup and the isolated restore database.

| Table | Source snapshot | Restored |
|---|---:|---:|
| audit_logs | 5 | 5 |
| case_events | 0 | 0 |
| categories | 3 | 3 |
| copilot_packages | 0 | 0 |
| customer_product_links | 0 | 0 |
| deletion_ledgers | 0 | 0 |
| import_quarantine | 0 | 0 |
| knowledge_passages | 0 | 0 |
| products | 2 | 2 |
| revoked_entities | 0 | 0 |
| revoked_tokens | 0 | 0 |
| run_ingestion_batches | 0 | 0 |
| ticket_notes | 0 | 0 |
| tickets | 0 | 0 |
| users | 0 | 0 |
| **Total** | **10** | **10** |

Result: All 15 table row counts matched.

The total of 10 represents the sum of table-row counts, not the number of unique business entities across the system.

**Snapshot timing note:** The audit log count of 5 is the count captured for the backup and isolated restore comparison. Two additional login audit records were generated during later verification activity. Therefore, the subsequent OPS-08 export contains 7 audit log records. These figures refer to different verification points and are not contradictory.

### 5.3. Restore duration

Measured `pg_restore` execution time:

`0.4605973 seconds`

This is the measured restore command execution time in this environment only. It is not an end-to-end disaster recovery time and must not be presented as an achieved RTO.

### 5.4. Restore verification limitations

Matching row counts establish count consistency, not byte-for-byte equality of all database records.

The verification also does not establish that application services, external dependencies, file attachments, or workflow engine state can all be recovered within an approved recovery objective.

---

## 6. OPS-08 Exit Export Verification

Endpoint:

`GET /api/v1/admin/exit-export?format=zip`

The endpoint requires ADMIN authentication.

The export contains the following datasets:

- `manifest.json`
- `cases.json`
- `knowledge_references.json`
- `mappings.json`
- `versions.json`
- `audit_logs.json`

### 6.1. Previous export verification

The previous export verification was performed before the 2026-12-12 audit log recovery.

Its historical audit log count was 2. The previous verification is retained as historical evidence only and is not used as the post-recovery export result.

### 6.2. Fresh post-recovery export

A new export was generated after the audit log recovery using ADMIN authentication.

| Check | Result |
|---|---|
| Generate fresh ADMIN Exit Export ZIP | PASS |
| HTTP export request | Successful |
| Required manifest and five datasets | PASS |
| Export file | `evidence/CRM-99/ops08-exit-export-post-recovery.zip` |
| ZIP SHA-256 | `81AC9A552A954C3A30C73EDD6B30BDBB5C1CE8FA35BCE1157A1DB92DEBF9A92D` |

### 6.3. Neutral verifier result

The independent verifier `scripts/verify_exit_export.py` was executed using Python Standard Library without importing backend modules.

| Dataset | Records |
|---|---:|
| cases | 0 |
| knowledge_references | 0 |
| mappings | 0 |
| versions | 1 |
| audit_logs | 7 |

| Check | Result |
|---|---|
| ZIP integrity and required entries | PASS |
| Case ID uniqueness | PASS |
| Knowledge ID uniqueness | PASS |
| Package ID uniqueness | PASS |
| Mapping to Case ID | PASS |
| Citation to Knowledge Reference | PASS |
| Citation ID list consistency | PASS |
| Knowledge version coverage | PASS |
| Neutral SQLite import | PASS |
| Verifier result | `PASS` |
| Verifier exit code | `0` |

### 6.4. Independent SQLite verification

The generated SQLite database was reopened independently using Python Standard Library.

| Check | Result |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | No violations |
| audit_logs | 7 |
| cases | 0 |
| knowledge_references | 0 |
| mappings | 0 |
| versions | 1 |

The SQLite record counts match the neutral verifier report.

### 6.5. Evidence artifacts and SHA-256

| Artifact | Path | SHA-256 |
|---|---|---|
| Export ZIP | `evidence/CRM-99/ops08-exit-export-post-recovery.zip` | `81AC9A552A954C3A30C73EDD6B30BDBB5C1CE8FA35BCE1157A1DB92DEBF9A92D` |
| Neutral SQLite | `evidence/CRM-99/ops08-neutral-post-recovery.sqlite3` | `623F3EF8B23B45CA7D8C7C3924BDAD90CE5BE80AD017F4B8992E5818A2EA39AC` |
| Verifier report | `evidence/CRM-99/ops08-verification-post-recovery.json` | `A6B903E49A30D28476014B528BCF772BCDB74EED05A9151E99427380C6181B16` |

### 6.6. Limitations and acceptance assessment

The five historical audit log records were recovered before the fresh export. The post-recovery export contains seven audit log records, including two additional records generated by subsequent verification login attempts.

The exported login audit records have an empty `actor_role` field. No role was inferred or backfilled for historical records.

The `cases`, `knowledge_references` and `mappings` datasets contain zero records. Therefore, the PASS result confirms the technical export, parsing, independent import and integrity checks for the available data. It does not establish that all expected business data has been handed over.

The verifier also reports these scope limitations:

- `product_id` and `category_id` refer to tables outside the five OPS-08 datasets.
- `audit_logs.resource_id` is polymorphic and is not validated as a conventional foreign key.

**Result:** Fresh post-recovery OPS-08 neutral verification achieved technical PASS. Business-data completeness remains subject to the contractual handover scope and evidence from an environment containing the expected business records.

ZIP, SQLite and customer data artifacts must not be committed to Git.

---

## 7. Operational Environment and Runbook Verification

The Docker Compose environment was checked using the following endpoints:

| Component | Endpoint | Observed result |
|---|---|---|
| Backend Swagger | `http://localhost:8000/docs` | HTTP 200 |
| Frontend | `http://localhost` | HTTP 200 |
| Operaton Engine REST | `http://localhost:8088/engine-rest/engine` | HTTP 200 |
| PostgreSQL | Docker health check | Healthy |

The database initialization service completed successfully with exit code 0.

The PostgreSQL image is configured as `postgres:17`.

The Operaton Compose image uses `operaton/operaton:latest`. A pinned and tested production image version has not yet been established.

The environment was using `backend/.env.example` for verification. Production secret management and production deployment security remain outside the evidence established here.

The operational runbook documents deployment, service health checks, log inspection, backup handling, and operational cautions. Its final review remains pending.

---

## 8. Business Data Coverage and Limitations

The database snapshot used for the backup and restore comparison contained a limited business dataset.

| Table | Records in restore snapshot |
|---|---:|
| audit_logs | 5 |
| tickets | 0 |
| knowledge_passages | 0 |
| copilot_packages | 0 |
| case_events | 0 |
| ticket_notes | 0 |
| products | 2 |
| categories | 3 |
| users | 0 |

The later OPS-08 export contains 7 audit log records because two additional verification login events were generated after the restore snapshot.

The PostgreSQL restore verification demonstrates that the available database records in the snapshot were restored with matching table row counts.

It does not demonstrate recovery of a fully populated production business dataset.

The OPS-08 Exit Export covers five JSON datasets only. Other information, including users, revoked tokens, products, categories, ticket notes, deletion ledgers, file attachments and Operaton process data, requires separate handling or documented exclusion.

The database restore and OPS-08 Exit Export are separate recovery and handover mechanisms and must be assessed independently.

The three empty OPS-08 business datasets (`cases`, `knowledge_references` and `mappings`) mean that technical export success must not be interpreted as proof of complete business-data handover.

---

## 9. RTO/RPO and Production Readiness

The current evidence does not establish approved RTO/RPO targets or demonstrate that they were achieved in a timed production-like disaster recovery exercise.

| Area | Assessment |
|---|---|
| Backup archive creation | PASS |
| Backup archive readability | PASS |
| Isolated PostgreSQL restore | PASS |
| Restore schema and constraints | PASS |
| Row-count consistency | PASS |
| Historical audit log recovery | PASS |
| Fresh post-recovery OPS-08 export | PASS – technical |
| Neutral SQLite integrity checks | PASS |
| Production secret management | NOT VERIFIED |
| Pinned Operaton production image | NOT VERIFIED |
| Full business-data recovery | NOT VERIFIED |
| Timed RTO/RPO exercise | NOT VERIFIED |

No production RTO or RPO compliance claim should be made based solely on the restore command execution time.

---

## 10. Final Assessment

| Verification area | Result |
|---|---|
| PostgreSQL backup archive | PASS |
| Backup checksum | PASS |
| Isolated PostgreSQL restore | PASS |
| 15-table schema restoration | PASS |
| Foreign key validation | PASS |
| Row count comparison | PASS |
| Historical audit log recovery | PASS |
| Historical OPS-08 export | PASS – historical evidence |
| Fresh post-recovery OPS-08 export | PASS – technical verification |
| Neutral SQLite integrity and foreign-key checks | PASS |
| DEL-04 operational documentation | DOCUMENTED – final review required |
| Production readiness | NOT VERIFIED |
| Full business-data recovery | NOT VERIFIED |
| Timed RTO/RPO exercise | NOT VERIFIED |

**Conclusion**

The PostgreSQL backup and isolated restore workflow passed technical verification on 2026-12-12. The five historical audit log records were also recovered and verified.

The fresh post-recovery OPS-08 Exit Export was independently verified. The neutral verifier returned `PASS` with exit code `0`, and the generated SQLite database passed its integrity and foreign-key checks.

The fresh export contains seven audit log records, reflecting the five recovered historical records and two subsequent verification login records.

However, the `cases`, `knowledge_references` and `mappings` datasets are empty. The technical PASS therefore does not prove complete business-data handover.

CRM-99 has completed the documented technical verification activities for PostgreSQL backup/restore, audit log recovery and post-recovery OPS-08 export. It should not be considered fully closed until the DEL-04 operational documentation receives final review and the remaining business-data, production-readiness and RTO/RPO limitations are formally accepted or addressed.

---

## 11. Retained Evidence

### PostgreSQL backup and recovery

- `backups/crm99-pre-audit-recovery-20261212.dump`
- `backups/crm99-post-audit-recovery-20261212.dump`
- `evidence/CRM-99/old-audit-logs.sql`

### OPS-08 post-recovery verification

- `scripts/verify_exit_export.py`
- `evidence/CRM-99/ops08-exit-export-post-recovery.zip`
- `evidence/CRM-99/ops08-neutral-post-recovery.sqlite3`
- `evidence/CRM-99/ops08-verification-post-recovery.json`

### Previous OPS-08 verification

- `evidence/exit-export-neutral.sqlite3`
- Previous OPS-08 verification report and export evidence, retained as historical evidence only and subject to their original date and scope.

### Operational documentation

- `docs/ops/ops08-exit-export-verification.md`
- `docs/ops/deployment-and-operations-runbook.md`
- `docs/ops/exit-playbook.md`

`docs/ops/disaster-recovery-drill.md` is outside the assigned documentation scope and was not modified as part of this report.

### Retained verification database

`songnhat_crm99_dr_verify_20261212`

The isolated database is retained for further inspection.

### Evidence handling

The backup archives, export ZIP, SQLite database and other files containing real or potentially sensitive data must not be committed to Git unless explicitly approved under the project's evidence-retention and data-handling policy.

---

**Report status:** Updated using verification results observed on 2026-12-12. PostgreSQL backup/restore, historical audit recovery and fresh post-recovery OPS-08 technical verification are recorded as PASS. DEL-04 final review and formal acceptance of the documented limitations remain outstanding.

## 12. OPS-04 backup, isolated restore and deletion-ledger replay — 2026-12-18

This section supplements the historical 2026-12-12 CRM-99 verification and records the OPS-04 rehearsal performed on 2026-12-18. The test used the approved CRM-124 DEMO/sample database snapshot and one explicitly synthetic deletion-ledger record. It was not performed against Production or against real customer records.

### 12.1. Backup artifact and archive validation

| Item | Observed result |
|---|---|
| Source database | `songnhat_copilot` |
| Backup file | `backups/songnhat_copilot_20261218_001955.dump` |
| Backup size | 94,096 bytes |
| SHA-256 | `6826df0e81a7615ae69fcf72d7a42668f0a16bc943ea3f11d506b7f2f41a53d6` |
| Format | PostgreSQL custom archive, gzip compression |
| PostgreSQL version | 17.6 |
| `pg_restore --list` | PASS; archive readable; 160 TOC entries |
| Companion ledger snapshot | `backups/songnhat_copilot_20261218_001955.ledger.csv` |
| Companion ledger rows | 0; consistent with source `deletion_ledgers` count at backup time |

The backup and its checksum sidecar were verified before restore. The archive was restored only into the isolated test database `songnhat_ops04_test`. The databases `songnhat_copilot` and `songnhat_ops08_verify` were not restore targets.

### 12.2. Isolated restore result

The restore was executed using `scripts/restore_db.ps1` with:

- Backup: `songnhat_copilot_20261218_001955.dump`
- Target database: `songnhat_ops04_test`
- Explicit external ledger input: `backups/ops04-synthetic-test-ledger.csv`
- PostgreSQL role: `songnhat`

Observed result:

| Check | Result |
|---|---|
| Backup checksum validation | PASS |
| `pg_restore --list` validation | PASS |
| Restore operation | PASS |
| Deletion Ledger Replay | PASS |
| Replay summary | `SYNCED=1; REPLAYED=1; AFFECTED_TARGETS=1` |
| Affected targets | 1 knowledge passage; 0 tickets; 0 customer links; 0 case events |
| Restore script exit code | 0 |
| Restore script reported duration | 2 seconds |
| Post-restore health check | PASS; 18 tables, 38 knowledge passages, 19 tickets, 1 deletion ledger |

The 2-second figure is the restore script's reported execution duration in this isolated environment. It is not an end-to-end disaster recovery measurement and must not be represented as an achieved Production RTO.

### 12.3. Synthetic withdrawal replay verification

The external test ledger was explicitly marked as synthetic/test-only:

| Field | Value |
|---|---|
| Ledger ID | `92ec0417-2d2a-4926-88bc-267a8169ff89` |
| Entity type | `KNOWLEDGE_PASSAGE` |
| Entity ID | `050b813f-b10e-59d3-a454-4b366c5c7541` |
| Action | `WITHDRAW` |
| Requested by | `ops04-verification-test` |
| Metadata | `test_only=true`; evidence = OPS-04 isolated replay verification |
| Final ledger status | `COMPLETED` |

After the first replay, the target passage `SD700-UM-V3` remained present but was withdrawn:

- `is_approved = false`
- `approved_at = NULL`
- `approved_by = NULL`
- metadata `revoked = true`
- metadata `status = withdrawn`
- one matching row existed in `revoked_entities`, with `target_type = source`
- `revoked_entities.cache_cleaned = true`

The `cache_cleaned` value is the persisted database flag. This test did not independently observe or prove deletion from an external cache service.

### 12.4. Referential integrity and replay idempotency

All five restored foreign-key constraints were validated (`convalidated = true`). Five corresponding orphan checks returned zero:

| Relationship checked | Orphan count |
|---|---:|
| `knowledge_passages.product_id → products.id` | 0 |
| `tickets.category_id → categories.id` | 0 |
| `tickets.product_id → products.id` | 0 |
| `copilot_packages.ticket_id → tickets.id` | 0 |
| `ticket_notes.ticket_id → tickets.id` | 0 |

The same synthetic ledger CSV was replayed a second time against the already-restored isolated database, without running `pg_restore` again. The second replay preserved the semantic withdrawal state and produced:

| Post-second-replay assertion | Observed count | Expected |
|---|---:|---:|
| Total deletion ledgers | 1 | 1 |
| Completed deletion ledgers | 1 | 1 |
| Revoked entities for target passage | 1 | 1 |
| Passage still withdrawn | 1 | 1 |

This confirms idempotent record cardinality and preservation of the withdrawal state for this synthetic test case. Replay metadata timestamps may be refreshed and are not expected to remain byte-identical.

### 12.5. OPS-04 result and limitations

**OPS-04 technical result: PASS — isolated DEMO/sample-data restore and synthetic WITHDRAW replay.**

The evidence establishes that the selected custom-format backup could be restored into an isolated PostgreSQL database and that the tested synthetic deletion-ledger withdrawal was replayed successfully and idempotently for the checked state.

It does not establish:

- Production restore acceptance or recovery of a live Production database.
- Full-system recovery of Operaton/H2 runtime state, uploaded files, external storage, secrets or infrastructure.
- A measured end-to-end RTO or formal RPO compliance against an approved Production objective.
- External cache invalidation; only the database `cache_cleaned` flag was inspected.
- Correctness of every deletion-ledger action type; this rehearsal exercised one synthetic `KNOWLEDGE_PASSAGE / WITHDRAW` case only.

The original application database `songnhat_copilot` and the OPS-08 verification database `songnhat_ops08_verify` were not used as restore targets. The isolated test database `songnhat_ops04_test` was the only restore/replay target.

The backup, synthetic CSV and other data-bearing evidence remain outside Git under the local `backups/` directory. Do not commit database dumps, ledger exports or customer/sample data artifacts.

## 13. Latest populated OPS-08 verification — 2026-12-18

This section records the refreshed CRM-125 OPS-08 export and supersedes earlier empty-dataset counts for the latest DEMO acceptance review. Historical CRM-99 and CRM-125 snapshots remain in their original sections for traceability.

**Environment:** isolated local Docker Compose DEMO database `songnhat_ops08_verify`. This is not a Production database and does not represent actual customer records.

### 13.1. Export artifact and dataset reconciliation

- Endpoint: `GET /api/v1/admin/exit-export?format=zip` (ADMIN).
- Artifact: `CRM112-exit-export-20261218_070744.zip`.
- Size: 18,362 bytes.
- SHA-256: `94FB08BAFD3048D7C2C25AA5E71BFBAE7ECFDA57EEC3DE9B72A4E144E637B7F8`.
- Evidence directory: `%USERPROFILE%\songnhat-production\evidence\CRM-112`.

| OPS-08 dataset | Exported records | Non-empty |
|---|---:|---|
| cases | 19 | PASS |
| knowledge_references | 38 | PASS |
| mappings | 19 | PASS |
| versions | 1 | PASS |
| audit_logs | 87 | PASS |

The `audit_logs` value is the exported entry count and must not be assumed to equal the physical source table row count because package telemetry may also be serialized into this dataset.

### 13.2. Independent verification

| Check | Result |
|---|---|
| Neutral verifier `scripts/verify_exit_export.py` | PASS |
| Process exit code | 0 |
| Case / knowledge / package ID uniqueness | PASS |
| Mapping ticket links | PASS |
| Citation passage links and citation ID lists | PASS |
| Knowledge version coverage | PASS |
| Neutral SQLite size | 176,128 bytes |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 0 violations |

Known limits remain explicit: `product_id` and `category_id` refer to reference tables outside the five exported datasets; `audit_logs.resource_id` is polymorphic and is not validated as a conventional FK.

### 13.3. CRM-125 acceptance assessment

**OPS-08: PASS for the populated isolated DEMO export and neutral verification.** All five required datasets are non-empty, the verifier exited with code 0, and SQLite integrity/foreign-key checks passed.

This result resolves the prior empty-dataset limitation for this DEMO test dataset. It does not establish Production/customer-data completeness, supplemental asset export, recipient acknowledgement, provider deletion, full-system recovery, or formal RTO/RPO achievement.

The refreshed ZIP and all data-bearing evidence remain outside Git. The earlier empty-dataset result is retained as historical evidence and must not be presented as the latest result.

## 14. CRM-125 Production OPS-08 verification — 2026-12-18

This section supplements the historical CRM-99 and populated DEMO snapshots. It records a separate export generated from the Production application and verified independently. Earlier snapshots are retained unchanged.

**Environment:** Production Docker Compose; database `songnhat_copilot`.
**Endpoint:** `GET /api/v1/admin/exit-export?format=zip`.

### 14.1. Production dataset counts

| OPS-08 dataset | Exported records | Non-empty |
|---|---:|---|
| cases | 19 | PASS |
| knowledge_references | 38 | PASS |
| mappings | 19 | PASS |
| versions | 1 | PASS |
| audit_logs | 90 | PASS |

The `audit_logs` count is the number of exported entries and must not be interpreted automatically as the physical source-table row count.

### 14.2. Independent verification

| Check | Production result |
|---|---|
| Neutral verifier | PASS |
| Process exit code | 0 |
| Case IDs unique | PASS |
| Knowledge IDs unique | PASS |
| Package IDs unique | PASS |
| Ticket links valid | PASS |
| Citation-to-passage links valid | PASS |
| Citation ID lists match | PASS |
| Knowledge versions covered | PASS |
| SQLite `PRAGMA integrity_check` | `ok` |
| SQLite `PRAGMA foreign_key_check` | 0 violations |
| Neutral SQLite size | 176,128 bytes |

### 14.3. Evidence and checksum

| Artifact | Value |
|---|---|
| Production ZIP | `evidence/CRM-125/CRM125-PRODUCTION-exit-export.zip` |
| SHA-256 | `82EF6DD907658E800F1E65B31FE89DD23BE43B54B2AB5D636A8181A677DB5984` |
| Neutral SQLite | `evidence/CRM-125/CRM125-PRODUCTION-neutral.sqlite3` |
| Verifier report | `evidence/CRM-125/CRM125-PRODUCTION-verification.json` |

### 14.4. CRM-125 OPS-08 assessment

**OPS-08 Production verification: PASS.** Unlike the earlier empty CRM-99 export and isolated DEMO snapshots, this Production export contains non-empty records in all five required datasets. The neutral verifier and independent SQLite checks passed.

This result establishes successful export and validation of the observed Production data. It does not by itself establish that the export contains every category of system data outside the OPS-08 contract, or prove full-system restoration, RTO/RPO, or off-site backup custody.

### 12.6. Latest isolated restore execution — 2026-12-18

A separate execution of `scripts/restore_db.ps1` was completed in the isolated container `crm125-ops04-restore-test`, targeting database `songnhat_copilot` with PostgreSQL role `postgres`. This is distinct from the earlier `songnhat_ops04_test` rehearsal described above.

| Check | Latest observed result |
|---|---|
| Backup checksum | PASS — `6826df0e81a7615ae69fcf72d7a42668f0a16bc943ea3f11d506b7f2f41a53d6` |
| `pg_restore --list` | PASS |
| Restore command | PASS — `--no-owner --no-acl --exit-on-error` |
| Restore script duration | 2 seconds |
| Restored tables | 18 |
| Knowledge passages | 38 |
| Tickets | 19 |
| Deletion ledgers after replay | 1 |
| Ledger replay | `SYNCED=1; REPLAYED=1; AFFECTED_TARGETS=1` |
| Affected targets | 1 knowledge passage; 0 tickets; 0 customer links; 0 case events |
| Script result | PASS; exit code 0 |

The synthetic `KNOWLEDGE_PASSAGE / WITHDRAW` record targeted passage `050b813f-b10e-59d3-a454-4b366c5c7541` (`SD700-UM-V3`). Post-restore inspection confirmed `is_approved=false`, approval fields NULL, metadata `status=withdrawn`, `effective_status=withdrawn`, and `revoked=true`. The matching deletion-ledger row had status `COMPLETED`.

All five restored foreign-key constraints had `convalidated=true`. A separate orphan-row scan and a second replay were not performed as part of this latest execution; no such results are claimed here.

The 2-second duration is the script-reported execution time in an isolated test container, not a measured end-to-end Production RTO. No Production database was restored or modified.

## 15. CRM-125 fresh startup and SEC-08 isolated drill — 2026-12-18

### 15.1. Fresh isolated Compose startup

A fresh isolated Compose project, crm125-smoke, was started successfully with one command:

    docker compose -p crm125-smoke --env-file .\.env.crm125-smoke -f .\docker-compose.yml -f .\docker-compose.crm125-smoke.yml up -d --build

Results:
- Backend: healthy.
- Frontend: healthy.
- PostgreSQL: healthy.
- Camunda: healthy.
- db-init: exited with code 0, expected for one-shot initialization.

The test used dedicated volumes, network, and ports (18000, 18080, 18088). It did not restart or recreate Production services. This is isolated startup evidence only.

### 15.2. SEC-08 isolated Kill-Switch drill

The isolated backend was used to authenticate and inspect the initial Kill-Switch state. The drill then disabled AI generation, submitted an AI analysis request, observed HTTP 503, re-enabled AI generation, and confirmed the final state was enabled.

Limitations:
- The blocked response body was not captured.
- A separate audit-log export was not inspected.
- No Production Kill-Switch state was changed.

### 15.3. CRM-125 handover status

Technical evidence now includes Production OPS-08 export verification, isolated OPS-04 restore and synthetic ledger replay, fresh isolated Compose startup, and an isolated SEC-08 drill.

Operational handover remains pending until monitoring and alert ownership, on-call escalation contacts, off-host backup ownership, receiver access, operational walkthrough, and formal sign-off are evidenced.

No Production restart, restore, or Kill-Switch toggle was performed for the isolated tests. Local test credentials and environment files must not be committed.
