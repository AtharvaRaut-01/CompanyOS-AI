# Phase 4.3A checkpoint

9 December 2026. Status: implementation, final full regression, measurements and cleanup PASS; final evidence seal follows below.

Recovered branch `feature/phase-4-okf`, HEAD `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Existing untracked Phase 4.1/4.1.1/4.2 work is preserved. Sandbox Git inspection encountered historical temporary-directory permissions; use authorized host context for definitive Git checks.

Read the baseline reports and Phase 4.2 report/checkpoint. Existing extractor and serialization remain unchanged. No actual held-out records may be opened outside existing authorized regression tests. Hash-only integrity checks are permitted. No provider calls, production hooks or migrations against the application DB.

Design: version-scoped build/concept/source/edge tables, composite foreign keys, a unique chunk(version,id) key, publication completeness and immutable-publication PostgreSQL guards. Only `CONTAINS` parent-to-direct-child section edges from explicit Markdown heading levels. Duplicate section labels are ambiguous after Phase 4.2 deduplication: exclude their edges and reset hierarchy. Non-section candidates remain disconnected. No inferred relationships or inverse edges.

Persistence uses existing document row locking and caller-owned transactions/savepoints. Published builds are immutable; replacement retires the previous build atomically. Internal inspection reuses document predicates and checks current source/chunk evidence; no API exposure. Traversal is deferred.

Next: implement schema/migration, pure construction and persistence; add synthetic unit/PostgreSQL tests, migrate only disposable schemas, evaluate storage/query plans, run the entire guarded regression, verify protected hashes and DB restoration, then write the versioned report and seal evidence.

## Schema/persistence milestone

- Added graph ORM tables, pure builder, explicit persistence/inspection service, and reversible frozen literal-DDL migration `f43a019dc901` after `a241bb9306e1`.
- Only existing source edits: register new models and add the chunk `(document_version_id,id)` unique key required by composite provenance FKs. No ingestion/retrieval/auth code changes. Record these two authorized schema-related hash differences separately; do not modify frozen receipts.
- Published builds have count/provenance guards, immutable rows, and one published build/version. Edge endpoint witness FKs bind concept/build/version/chunk. Increasing single-occurrence section spans prevent containment cycles at publication. Chunk cascade removal retires affected publication.
- Initial focused run exposed a fixture `checkfirst` public-schema fallback in **isolated companyos_test**. Removed exactly its added chunk constraint and verified the original DB logical fingerprint before rerun. Fixed creation with explicit schema translation. Failure logs and `fixture-repair.json` retained.
- Corrected focused run: 34 passed, exit 0. Added four deeper tests for actual other-version chunks, mid-write rollback, MVCC publication visibility and unpublished/invalid structural builds; these await the full run.
- Internal inspection takes current user/role/document/version/chunk locks, uses existing retrieval predicates, and revalidates source and mappings. No public endpoints or production hooks.

Next: run full guarded regression (including the additional tests), then synthetic storage/adjacency evaluation with query plans. Verify migration roundtrip, restore isolated DB/container and compare protected hashes. Finish report/seal. Never rerun or edit old phase artifacts.

## Synthetic evaluation milestone

- Full regression is running (do not launch another copy). Final collection should include the 38 new graph tests plus the existing 685 tests.
- Evaluated 12 standalone synthetic documents in a disposable schema: **425 nodes, 616 source mappings, 400 CONTAINS edges**, 15 isolated nodes, 25 weak components. Mean in/out degree 0.941176; maximum total/out degree 20, maximum in degree 1. Duplicate/invalid edges zero; all 616 expected provenance mappings persisted.
- Construction: 120 warm measurements, mean 1.313 ms / p50 1.511 / p95 1.635. Fresh persistence (12 committed builds): mean 38.930 / p50 40.214 / p95 55.298 ms. Idempotent persistence (60): mean 14.200 / p50 14.272 / p95 15.712 ms. Internal adjacency including revalidation (100): mean 19.633 / p50 19.051 / p95 23.167 ms. Synthetic single-host measurements, not retrieval improvements.
- Natural query plans use the outgoing unique-edge index (index-only scan) and incoming index; node lookup uses its composite unique key. No planner settings forced. Storage growth: 1,114,112 bytes including graph indexes/TOAST.
- Evidence in `graph-evaluation-02/`. The first `graph-evaluation/` remains incomplete: helper used `__tablename__` on Core-mapped classes; corrected to `__table__.name`, then reran in a new directory/schema. Both attempts cleaned up their schemas; no runtime code change was required for this helper correction.
- No provider calls or held-out reads occurred in evaluation. Preliminary future traversal limits remain documentation only: seeds 5, depth 1 (experimental 2), neighbours 10, expanded concepts 30, final original chunks 5. No production traversal implemented.

Next: collect full test results; if passing, source-only compile, validate protected hashes except the two documented model/schema extensions, verify DB logical state and restore stopped container, then complete report and final seal. Record all failures honestly, including corrected fixture/helper errors.

## Full regression correction milestone

- First full suite: **722 passed, 1 failed, 86 subtests passed**, exit 1. Failure was the exact table inventory assertion in `tests/test_models.py`, which did not yet include the four new graph tables. Updated the explicit expected set; no test removed or weakened.
- Review added an explicit persisted `is_active` user check plus a disabled-account integration case. Final suite now expects 724 tests (685 existing + 39 graph cases). No production authentication code changed.
- Real Alembic CLI roundtrip also passed in a newly created disposable `companyos_benchmark` database within the isolated container: base -> head -> prior revision -> head -> base. Database removed afterward. Evidence: `migration-roundtrip.json/.log`.
- Authorized existing-file exceptions now include **three** paths: `app/models/__init__.py`, `app/models/document.py`, `tests/test_models.py`. All other protected content must match original hashes.

Next: collect the final complete suite under `regression-final/`. Do not claim the first run passed. Then finalize integrity/cleanup, report and hash seal. The successful graph measurement predates only the disabled-user guard; its active synthetic-admin measurements remain valid and must be labeled accordingly.

## Final verification milestone

- **724 tests and 86 subtests passed**, no failures/errors/skips/exclusions, exit 0. Pytest 300.82 seconds; guarded envelope 301.62. One known anyio assertion-rewrite warning only.
- Reran graph measurements on the final disabled-user-safe implementation in `graph-evaluation-final/`, freezing source hashes before measurements. Counts unchanged: 425 concepts / 616 source mappings / 400 edges / 15 isolates / 25 weak components. Final means (ms): construction 1.376, fresh persistence 42.987, idempotent persistence 16.027, full internal adjacency 20.581. Graph relation growth 1,130,496 bytes; supporting chunk unique index 16,384 bytes populated.
- Source-only compilation **149 backend files**, exit 0; helpers also compile. Zero prohibited network/DB/held-out execution/scoring events. Exactly 30 actual manifest opens inside existing authorized tests only.
- Preservation: 1,257/1,260 hashes unchanged; exactly three authorized changes (model registration, chunk composite unique key, schema table-inventory test). Overlapping tracked preflight 1,070/1,073 with the same exceptions. Frozen protocol, snapshots, baseline reports, datasets/judgments and Phase 4.2 code/evidence unchanged.
- Isolated DB logical state matches original, only public schema, original DB inventory. Zero disposable schemas/databases/owned benchmark containers remain. Original test container restored to stopped; application DB/containers untouched.
- Git whitespace initially caught CR on six added lines in byte-preserved historical CRLF source files. Corrected **only the six additions**, asserted Python AST equality, preserved old line bytes. No semantic/runtime change after the final suite. Resumed read-only verification with successful DB cleanup receipts; `verification.json` now PASS. No staged changes/deletions/commits/pushes; branch/HEAD unchanged.
- Versioned report: `docs/rag-benchmark/PHASE_4_3A_IMPLEMENTATION_v1.0.0.md`. Remaining limitations and future traversal limits are documented. No production deployment, ingestion wiring, graph traversal or cross-document/semantic relationships.

## Completion boundary

`seal.py` checks changed tracked hunks and new files for whitespace, validates source/evidence hashes and records final `CHECKPOINT.json` / `SHA256SUMS.txt`. A failed seal is a blocker; do not report completion until it returns PASS. Earlier failed focused/full/helper/whitespace attempts remain preserved and explained.

Exact next action after successful seal: report Phase 4.3A PASS and **stop**. Phase 4.3B cross-document discovery and Phase 4.4 traversal are not started. No automatic commits or pushes.
