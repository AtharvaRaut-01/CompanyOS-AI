# Phase 3.5.3d.2a — experimental OR lexical implementation

**PASS**, 2026-12-05. Branch `feature/rag-benchmark-platform`, HEAD
`3299e83efbf784a63721ab645462890ec370d0cf`.

Implementation and focused verification complete. Initial targeted
verification: 37 passed. First broader run: 276 passed, 2 failed, 7 subtests
passed. Failures: missing snapshot manifest raised FileNotFoundError instead
of SnapshotError (corrected); implementation checksum changed during a test
because lexical source line endings were normalized mid-run (harness issue;
final run keeps source bytes fixed). Full logs/exits preserved in this directory.
Final run: **278 passed, 7 subtests passed, zero failures or skips** in
222.47 seconds, exit 0 (`focused-verified.log`, `focused-verified.exit.txt`).
The selection covered lexical PostgreSQL, hybrid unit/PostgreSQL, hybrid
security PostgreSQL, OR selection/synthetic replay, benchmark selection/runner/
executor, snapshot integration, retrieval contracts, RRF, vector unit/PostgreSQL,
authentication and production chat tests. No full regression was run.
Compilation after correction: 137 Python files, exit 0. Git binary diff and
whitespace check exit 0; no staged paths. Snapshot and original semantic AND
artifacts match preserved hashes (`preserved-hashes.txt`).

New lexical ID: `postgres_english_ts_rank_or_v1`.
New hybrid ID/CLI selector: `hybrid_vector_lexical_or_rrf_v1`.
Query: `CAST(replace(CAST(plainto_tsquery('english', :query) AS text), ' & ', ' | ') AS tsquery)`.
Original AND behavior/IDs and vector default retained. Hybrid inherits the
same orchestration, user refresh, row locks and full-union revalidation.
The benchmark records lexical_query_mode and implementation hashes. Existing
finalized semantic snapshot compatibility is explicitly pinned by exact
manifest digest, changing only its historical runner digest in expected spec;
all identity, input, corpus, model, dependency and vector checks remain.

Changed source/docs: lexical_retrieval_strategy.py, hybrid_retrieval_strategy.py,
benchmark_runner.py, evaluation/run_benchmark.py, HYBRID_RETRIEVAL.md.
Changed/added tests: test_lexical_retrieval_strategy_postgres.py,
test_hybrid_retrieval_strategy_postgres.py, test_hybrid_security_postgres.py,
test_benchmark_strategy_selection.py, test_experimental_or_strategy.py.
No development comparison, live API call, dataset/judgment edit, snapshot edit,
production activation, dependency, migration, commit or push was performed.
Cleanup confirmed `companyos_test`, pgvector 0.8.7, zero residual test schemas,
and zero disposable benchmark containers. Historical cache hash remained
6a62650c26efab09f95ba2b31eadd112cbeb64573d02a4cb74045e3ab5b2fc0e.
Only this phase's three pytest basetemp directories were removed after saving
logs. Final Git status, binary diff, whitespace and staged checks are saved
beside this checkpoint. No commits or pushes occurred.

## Semantics, safeguards and next boundary

English plainto_tsquery produces canonical quoted lexemes and conjunction
separators. Changing only its spaced separators to OR safely matches any
surviving lexeme. Query text remains a bind parameter; query syntax in user
text is punctuation, not an executable operator. Stopword-only and punctuation-
only normalized queries yield empty results. Stemming and repeated terms are
covered by actual PostgreSQL tests. ts_rank descending and chunk UUID ascending
are unchanged. All SQL authorization/lifecycle/model predicates remain shared.
The OR hybrid inherits the original pending-write rejection, authenticated-user
refresh, locking, RRF validation and full component-union revalidation. Tests
cover employee/HR/admin limits, forbidden candidates with high relevance,
deleted/inactive/unready versions, model incompatibility, diagnostic-only
candidate revocation and caller-owned transaction cleanup.

Experimental interface from `backend` (example only; not executed):

```powershell
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/<new-or-run-directory> --split development --strategy hybrid_vector_lexical_or_rrf_v1 --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1 --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60
```

New AND artifacts identify mode `english_plainto_tsquery_and`; new OR artifacts
identify `english_plain_or_v1`. Existing AND result files remain untouched.
RRF code and parameters did not change. Metadata records current implementation
hashes while the exact approved legacy snapshot pin retains its creation
runner digest for compatibility; every remaining snapshot check still runs.
No generic snapshot compatibility bypass was added. A future runner change
must continue to validate complete identities and inputs; the pin is limited
to that exact manifest and is documented in HYBRID_RETRIEVAL.md.

Known limits: broader OR matching may add irrelevant or unjudged candidates;
no quality claim has been tested. PostgreSQL English punctuation/token behavior
does not guarantee exact identifier matching. Existing READ COMMITTED corpus
snapshot and production lock-duration limitations remain. Ready for a separately
authorized three-way semantic development comparison (vector, AND hybrid,
OR hybrid) using the same snapshot, questions, top-k and frozen metrics.
