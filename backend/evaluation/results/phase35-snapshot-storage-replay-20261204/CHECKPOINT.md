# Phase 3.5.3b.1 — snapshot storage and replay checkpoint

Branch: `feature/rag-benchmark-platform`.
HEAD: `3299e83efbf784a63721ab645462890ec370d0cf`.

This checkpoint implements storage and replay only. It does not select a
benchmark provider, generate live embeddings, inspect held-out questions,
execute benchmarks, or alter production chat. All new vectors in tests are
synthetic. `DATABASE_URL` and `GEMINI_API_KEY` were blank during verification.

## Changed files

- `backend/app/services/benchmark_embedding_cache.py`: one compatibility
  helper, `embedding_config_from_hash`, reproduces the existing canonical
  configuration without retaining text. The original `embedding_config`
  returns the same fields and key material.
- `backend/app/services/benchmark_embedding_snapshot.py`: schema v1,
  `DocumentSnapshotInput`, `QuerySnapshotInput`, `SnapshotSpec`,
  `SnapshotWriter`, `SnapshotReplayProvider`, `SnapshotError`.
- `backend/tests/test_benchmark_embedding_snapshot.py`: synthetic integrity,
  compatibility, namespace and zero-provider-call tests.
- `docs/rag-benchmark/SEMANTIC_SNAPSHOT.md`: format, identity-binding boundary,
  and later runner integration requirements.
- This checkpoint and test logs under
  `backend/evaluation/results/phase35-snapshot-storage-replay-20261204/`.

## Storage and replay contract

The writer creates an exclusive directory with `manifest.json` and
`vectors.sqlite3`. The manifest records schema version 1, `development`
split, dataset/corpus fingerprints, Gemini-compatible model and fixed
768-dimensional title-prefix/null-task configuration, implementation hashes,
planned stable document/version/ordinal and question IDs with exact prepared
input hashes, actual document/query entries with individual vector hashes,
and whole SQLite SHA-256. SQLite uses the existing `EmbeddingCache` key,
config, vector JSON and checksum serialization. It stores no raw query text
or credentials. Document and query stages have distinct keys.

An incomplete snapshot retains `status=incomplete`; `finalize()` requires
every planned identity. Replay requires exact expected spec, complete status,
matching entry sets and checksums, SQLite integrity and no extra rows, finite
nonzero 768-vectors, and compatible model/configuration. It loads all vectors
before serving any, returns copies, uses read-only SQLite access and has no
fallback or network path. Invalid input or snapshot raises `SnapshotError`.

The existing `embed_texts(texts, *, document_title)` interface lacks stable
IDs. `SnapshotSpec` binds each stable ID to an input hash; replay matches
`(stage, exact prepared-input hash)`. Phase 3.5.3b.2 must derive the spec from
the selected development dataset and exact extracted/chunked corpus before
creating any benchmark container. This supplies the identity-to-content
binding that a runtime embedding call cannot express. Repeated identical
inputs may share one stored vector only if values agree.

## Verification

- `tests-final.log` / `tests-final.exit`: **29 passed, 2 subtests passed,
  zero failed/skipped; exit 0**. Includes new snapshot, existing cache and
  embedding-service tests, all using synthetic vectors or fake provider models.
- `compile-final.log` / `compile-final.exit`: **131 Python source files
  compiled; exit 0**. Source enumeration excludes generated pytest folders.
- Historical document cache SHA-256 remained
  `6a62650c26efab09f95ba2b31eadd112cbeb64573d02a4cb74045e3ab5b2fc0e`
  (`cache-integrity.txt`); it was neither opened for writing nor modified.
- `git-final.exit`: authorized-host Git status, binary diff and `diff --check`
  all exited 0, with zero stderr and no whitespace findings. New source and
  documentation whitespace check is clean (`source-whitespace.txt`).

## Remaining work for Phase 3.5.3b.2

Build a development-only preflight that computes the stable corpus fingerprint
and all document/query input hashes from the existing dataset, constructs
`SnapshotSpec`, verifies completeness before Docker, and records manifest/SQLite
hashes in each run. Add an explicit offline snapshot provider selection and
set `stage=query` after ingestion. Run both strategies against one validated
read-only snapshot, check file hashes again after each run, and fail closed on
missing/mismatched data. Preserve the vector default and prior artifacts.
Use synthetic integration fixtures and zero-network tests; do not generate a
live snapshot in that bounded task without separate authorization.

The snapshot's hashes provide integrity under a trusted path, not signed
authenticity. This module is restricted to development inputs; a later approved
held-out protocol requires a separate budgeted design. Replay latency excludes
live embedding time and must be reported as such. No full backend regression
was run at this checkpoint.
