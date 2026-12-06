# Phase 3.5.3b.2 snapshot integration checkpoint

Date: 2026-12-04. Branch: `feature/rag-benchmark-platform`.
HEAD: `3299e83efbf784a63721ab645462890ec370d0cf`.

Implemented explicit `semantic-snapshot-v1` selection for the offline benchmark
CLI and `BatchConfig`, a complete pre-container snapshot plan and preflight,
read-only document/query replay, snapshot reproducibility metadata, and
before/after snapshot file hash checks. Default SHAKE256 vector control,
existing live-provider path, artifact schema and production chat were not
changed. No live API call or real development/held-out comparison ran.

Focused verification: `132 passed in 185.09s`; exit 0. The command covered
snapshot integration/storage/cache, benchmark strategy/runner/executor,
retrieval contracts and vector/lexical/hybrid retrieval unit and PostgreSQL
integration tests. Output: `focused-tests.log`; exit: `focused-tests.exit.txt`.
The paired synthetic test ran vector and hybrid on the same finalized snapshot,
observed exactly matching query replay vectors, no Gemini client invocation,
identical corpus source identities, successful authorized evidence and unchanged
snapshot file hashes. A separate synthetic test changed the manifest after
retrieval; the run failed and its incomplete artifact contained no result rows.

Backend Python compilation: 133 files, exit 0 (`compilation.exit.txt`).
Git branch, HEAD, status, full binary diff, staged list and whitespace check
all exited 0; no staged changes (`git-checks.txt`). Git status retains earlier
Phase 3 work and generated untracked artifacts. The four tracked Phase 2.3
temporary artifact directories were not touched. Docker Engine version 29.4.1;
the existing pgvector test container remained on port 55432. The test database
was `companyos_test`, pgvector 0.8.7, and zero leftover temporary schemas.
No disposable benchmark containers remained after testing.

Initial test attempts exposed two test harness issues: running pytest from the
repository root lacked the backend import path, and pytest required the
checkpoint parent directory to exist. After correcting invocation, the paired
test revealed an assertion using chunk mapping for document visibility; the
assertion now resolves visibility by runtime document ID. No runtime retrieval
defect was found. The full backend suite was not requested for this checkpoint.

Remaining work before any live semantic comparison: an independently
authorized Gemini snapshot builder must reuse `build_snapshot_plan`, fill every
document and development query identity with production-compatible 768D
vectors, validate model/input format, finalize the snapshot, protect credentials
and capture file hashes. No held-out query text may enter that builder at this
stage. Hashes are integrity checks under a trusted local path, not signatures.
