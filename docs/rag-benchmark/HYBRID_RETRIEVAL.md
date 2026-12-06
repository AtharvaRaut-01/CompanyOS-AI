# Hybrid retrieval strategy

> Phase 3 closure, 6 December 2026: the implementation checkpoint statements
> below precede the final canonical development and held-out comparisons.
> Hybrid OR is now the preferred experimental hybrid; Simple RAG remains the
> production default and AND is retained for reproducibility. No parameters
> may be tuned against the scored held-out set. See the
> [final comparison](FINAL_COMPARATIVE_BENCHMARK_REPORT.md) and
> [Phase 3 completion](PHASE_3_COMPLETION.md). No production activation follows
> from the benchmark results.

Trusted server code can call `HybridRetrievalStrategy(...).retrieve(session, request=request)`
directly or pass the strategy to `BenchmarkExecutor`. The offline batch CLI
selects it explicitly with `--strategy hybrid_vector_lexical_rrf`; the frozen
vector control remains the default. Production chat keeps its existing retrieval path.

The strategy ID is `hybrid_vector_lexical_rrf`. Both retrievers use the same
embedding model, authenticated identity and query. Each candidate limit is the
larger of its configured depth and the request's final top_k. The integer depth
range is 1 through 100. Defaults are 20 vector candidates, 20 lexical candidates
and equal-weight RRF with k=60. Each successful request executes the vector
branch first (one query embedding in normal operation), then the lexical branch.
RRF validates and deduplicates both pools and applies the final top_k.
The result metadata records the configured and effective depths, ordered chunk
IDs for deriving each component rank, smoothing constant, weighting and final
limit. Metadata belongs to the internal result. Batch artifacts omit these
diagnostics. The runner records only the effective
strategy configuration and final retrieved evidence.

Both branches filter candidates in SQL. The caller owns the session and
transaction and must supply a freshly authenticated user. Hybrid rejects pending
ORM writes, refreshes and locks the active verified user and runs both branches
sequentially with autoflush disabled. On success it refreshes the user again
and checks document/version/chunk identities for the entire union, including
IDs recorded only in diagnostics. This uses the same role, model, dimensions,
non-null embedding, active-version, soft-deletion and readiness predicates as
candidate retrieval. Missing dependencies abort the request. The shared check
locks eligible document, version and chunk rows until the caller ends the
transaction. Hybrid also locks the refreshed role definition before return. The executor
also rechecks the final evidence before supply and after generation.

At PostgreSQL READ COMMITTED, statements can observe different committed data.
A concurrent publication can therefore change ranking or cause the two pools
to omit a newly eligible chunk. Final validation establishes eligibility of
observed dependencies at the check. It does not recompute ranks or compare chunk
bytes with the database. It assumes versioned chunk contents are immutable.
These locks cover retrieved dependencies, including candidates retained only
in component diagnostics. They do not lock unrelated corpus rows.
The caller should end the transaction promptly, including rollback on failure.
The user row can remain locked during query embedding. Production integration
requires a decision on lock duration, snapshot consistency and access changes
between validation and use.

Successful empty branches contribute zero. Embedding/database failures, invalid
results, conflicting provenance and failed authorization propagate to the caller.
Hybrid issues no commits or writes and performs no fallback or automatic retry.

## Experimental OR lexical branch (Phase 3.5.3d.2a)

`OrHybridRetrievalStrategy` inherits the same orchestration, locks, user checks,
full candidate-union revalidation and failure semantics. Its distinct identifier
is `hybrid_vector_lexical_or_rrf_v1`. Only the lexical child class changes to
`OrLexicalRetrievalStrategy`, identified by `postgres_english_ts_rank_or_v1`.
The original `hybrid_vector_lexical_rrf` and `postgres_english_ts_rank` retain
their AND semantics and identifiers. The benchmark default is still vector.

The experimental query is exactly:

```sql
CAST(replace(CAST(plainto_tsquery('english', :query) AS text), ' & ', ' | ') AS tsquery)
```

The query text is a bound SQL parameter. PostgreSQL first performs its normal
English parsing, stopword removal and stemming. Only canonical spaced AND
separators in the resulting tsquery are replaced with OR separators; normalized
parser lexemes contain no whitespace, so this does not replace content inside
a lexeme. Raw query text is never parsed as tsquery operators or interpolated
into SQL. Surviving terms match disjunctively: a chunk containing any term
qualifies. Repeated lexemes do not add query weight; empty normalized queries
match no chunks. Punctuation and identifier parts follow PostgreSQL English
tokenization; this is not punctuation-sensitive exact identifier search.
`ts_rank` still scores the constructed query, with descending score and ascending
original chunk UUID for ties. A broader matching set can introduce noise;
quality has not been measured in this checkpoint.

Both SQL modes use the identical `_retrieval_conditions` before ranking and
LIMIT. No permission, lifecycle, embedding compatibility or provenance rule
is duplicated. Vector/lexical depths remain 20/20, equal-weight RRF k remains
60, and final top-k defaults to 5. No RRF algorithm change was made.

The exact explicit experimental CLI, from `backend`, for a later authorized
comparison (not executed during implementation) is:

```powershell
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/<new-or-run-directory> --split development --strategy hybrid_vector_lexical_or_rrf_v1 --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1 --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60
```

New hybrid artifacts explicitly record `strategy_configuration.lexical_query_mode`:
`english_plainto_tsquery_and` or `english_plain_or_v1`. Both record actual
implementation hashes. Component diagnostic rankings remain internal and are
excluded by the existing batch serializer. Production chat is unchanged.

The previously finalized semantic snapshot contains a whole-runner checksum.
The selector-only runner update therefore requires an explicit compatibility
pin for that exact immutable manifest SHA-256
`26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`.
`snapshot_replay_spec` carries forward only that manifest's historical runner
digest. All other implementation dependencies, stable identities, exact prepared
input hashes, corpus/dataset fingerprints, model/configuration, vector integrity
and SQLite integrity remain checked against the current plan. Unrecognized
manifests receive no override. Current runner hashes remain in reproducibility
metadata; the snapshot files and previous artifacts are not modified. This
bounded pin does not provide generic cross-version snapshot compatibility.
