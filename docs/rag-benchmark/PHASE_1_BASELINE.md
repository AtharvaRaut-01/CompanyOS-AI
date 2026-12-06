# Phase 1 baseline — Simple Vector RAG control

Status: **Phase 1 complete; mandatory verification passed.** This report freezes
the implemented control architecture and source defaults at
`2efcf05d0f33c8d8f6a562c2041a71f88a7fdf4f` on
`feature/rag-benchmark-platform`. It does not freeze deployment environment
overrides or claim semantic quality from synthetic fixtures.

## Repository state and Phase 1 changes

Before this report, HEAD, index and tracked working tree were clean. Git status
reported no untracked files; it did warn that pre-existing permission-locked
temporary directories could not be traversed. Those directories were left
untouched. This report is the only new repository file from Phase 1.5. Nothing
was staged, committed or pushed.

Commits since the Phase 0 application baseline
`89f3ba841425475e0ff6fc20dd5729c292a97898` are:

| Commit | Confirmed Phase 1 content |
|---|---|
| `b996cca` | Phase 0 baseline documentation |
| `a97e0fc` | Typed retrieval request, evidence, score, result and strategy contracts |
| `2121a44` | Vector strategy adapter and parity tests |
| `604a924` | Grounded chat strategy integration |
| `2efcf05` | Stateless executor, shared vector evidence mapping, tests and documentation |

The Phase 1 application changes are confined to the chat route, new retrieval
and benchmark services, and the E2E synthetic embedding fixture. Tests and
documentation were added or updated. The vector SQL, ranking, chunking,
frontend, database models and migrations were not changed by Phase 1.

## Implemented architecture

FastAPI/SQLAlchemy uses PostgreSQL with pgvector for document chunks. The
ingestion worker extracts PDF, DOCX and TXT, chunks text, embeds it, and
activates complete document versions. `DocumentRetrievalService` embeds a query
and executes permission-filtered exact cosine retrieval. Its
`VectorRetrievalStrategy` adapter maps each returned chunk to a ranked
`RetrievedEvidence` with one original `SourcePassage`. The stable strategy ID
is `exact_pgvector_cosine`.

`RetrievalRequest(query, user, top_k)` requires a trusted server-resolved ORM
User; the dataclass alone does not authenticate anyone. The `RetrievalStrategy`
Protocol returns `StrategyRetrievalResult(strategy_id, evidence, metadata)`.
Evidence retains document, version and chunk IDs, text, source location and an
optional score whose type and direction are explicit. Scores from future
strategies are not assumed comparable.

`grounded_vector_evidence.py` supplies the pure, current vector-only mapping
from ranked candidates to prompt evidence and validates citations against
original supplied chunk IDs. Both the interactive chat route and
`BenchmarkExecutor` use it. `llm_service.py` owns the grounded prompt and
generation mechanism. `rag_evaluation.py` has deterministic metric helpers;
the historical retrieval runner and result files are separate from the new
single-query executor. Existing benchmark database tables have no executor
reader or writer.

## Frozen Simple RAG source configuration

These are inspected source defaults; an authorized deployment may override
settings through its environment.

| Element | Current behavior |
|---|---|
| Strategy | `exact_pgvector_cosine` |
| Embedding | `gemini-embedding-2`, 768 dimensions; provider response shape and numeric values validated |
| Chunking | Target 700, overlap 100, minimum 100, maximum 800 tokens |
| Retrieval limit | Default Top-K 5; validated range 1–100 |
| Ranking | Exact pgvector cosine **distance ascending**, then chunk UUID ascending; no ANN, lexical fusion, reranker or threshold |
| Candidate SQL | Role visibility, non-deleted document, active version, completed extraction and embedding, matching embedding model/dimensions, and non-null chunk embedding all precede `LIMIT` |
| Visibility | Employee: COMPANY; HR: COMPANY and HR_ONLY; admin: COMPANY, HR_ONLY and PRIVATE; unknown roles fail closed |
| Prompt evidence | Each retrieved candidate with nonblank text is supplied in rank order; blank candidates remain retrieved but are excluded from generation |
| Grounded model | `gemini-3.5-flash-lite` by source default; grounded prompt treats evidence as untrusted data and asks for JSON answer plus source IDs |
| Citations | At least one citation required; every model ID must belong to supplied original chunks; duplicates are removed in first-seen order; otherwise the answer abstains |
| Abstention | Empty usable evidence, empty citations or any invalid citation yields the existing insufficient-evidence response |

There is no separate token budget or evidence trimming for the current retrieved
passages beyond Top-K and blank-text exclusion. The 2,400-token and 24-message
limits apply to **interactive conversation history**, not benchmark evidence.
Sources: `app/config.py`, `services/document_chunking.py`,
`services/embedding_service.py`, `services/document_retrieval.py`,
`services/document_access.py`, `services/grounded_vector_evidence.py`, and
`services/llm_service.py`.

## Interactive chat and stateless execution

Grounded `POST /api/chat` resolves the authenticated user, checks conversation
ownership, loads accessible recent history, and builds a contextual retrieval
query from up to the last three previous user questions plus the current one.
It calls the injected vector strategy once, selects nonblank original passages,
generates a grounded answer, validates citations, then revalidates user and
supplied document/version access before persisting messages and evidence
dependencies. History retrieval redacts a prior grounded answer if a supplied
source becomes inaccessible. General chat does not invoke retrieval.

`BenchmarkExecutor` accepts the independent query unchanged. Retrieval-only
mode returns ranked candidates without calling generation; answer, abstention,
preparation and generation durations are `None`. Retrieval-and-generation mode
maps nonblank vector passages, invokes the injected grounded generator when
evidence exists, validates citations, and records supplied evidence separately
from retrieved candidates. No history is loaded or contextualized, no chat
record or benchmark row is written, and the executor does not commit or roll
back the caller's transaction. It rejects sessions with pending writes.

The executor checks the active, verified user and **every retrieved source**
against current role, document, version, chunk and lifecycle state before
generation and before releasing a result. It locks source document rows in the
caller-owned transaction through generation. Access invalidation raises
`BenchmarkAuthorizationError` and returns no evidence or answer. Candidate
selection authorization still happens inside the strategy SQL before ranking.
The caller must supply authenticated identity, own session cleanup, and end the
transaction promptly after consuming the result.

Executor timing fields use `perf_counter_ns`: `retrieval_ns` encloses the one
strategy call, including query embedding and SQL; `preparation_ns` encloses
vector evidence mapping in generation mode; `generation_ns` encloses only the
provider callable when executed; `total_ns` encloses the full executor call,
including authorization checks. Retrieval timing is **not** database-only
latency. No token-use or cost calculation is performed.

## Deterministic control smoke test

A one-off read/execute test used a disposable pgvector database, a synthetic
COMPANY passage, a closer synthetic PRIVATE passage, a fixed nonzero 768-value
query embedding and mocked grounded generation. It executed the actual vector
strategy through `BenchmarkExecutor` in both modes. Retrieval-only returned one
ranked COMPANY source and did not call generation. Generation mode supplied that
source and returned one validated citation to its original chunk. The nearer
PRIVATE source was absent for the employee. Both calls left zero conversation
and message rows, and a patched `session.commit` confirmed executor transaction
ownership remained with the caller.

Observed smoke timings (nanoseconds, **single synthetic run only**):

| Mode | Retrieval | Preparation | Generation | Total |
|---|---:|---:|---:|---:|
| Retrieval only | 68,036,500 | Not executed | Not executed | 77,206,300 |
| Retrieval and generation | 2,698,000 | 37,000 | 38,000 | 11,296,300 |

These timings demonstrate field population and boundaries. They are not stable
latency baselines, semantic retrieval metrics, or live-model measurements.

## Final regression verification

| Gate | Actual result | Phase 1.4 comparison |
|---|---|---|
| Complete backend suite | 236 passed, 86 subtests passed, zero skips | Same |
| Dedicated PostgreSQL retrieval/ingestion/evaluation subset | 19 passed, zero skips | Same |
| Mocked-provider Playwright E2E | 7 passed; disposable E2E database dropped | Same |
| Frontend lint and production build | Passed; existing 1,125.39 kB JS bundle warning | Same |
| Python compilation | 92 active Python files compiled in memory | Passed |
| Python dependency consistency | `pip check`: no broken requirements | Passed |
| npm dependency consistency | `npm ls --depth=0`: passed | Passed |
| Alembic graph | History resolved; single head `a241bb9306e1` | Same |
| Git whitespace | `git diff --check` passed; new report checked separately | Passed |
| Isolated test database | Zero leftover test schemas and zero public base tables before container removal | Passed |

Docker Engine 29.4.1 ran a loopback-only, temporary-storage
`pgvector/pgvector:pg18-trixie` container. Only that disposable Phase 1.5
container was stopped and automatically removed. Existing CompanyOS containers
and databases were not modified. `DATABASE_URL` and `GEMINI_API_KEY` were blank
for backend checks; the E2E runner used mocked providers and its own disposable
database. No external LLM call was made. No application source, migration,
dependency or frontend file changed in Phase 1.5.

## Limits, deferred work and Phase 2 acceptance

The current grounded mapping accepts exactly one original passage per vector
candidate. Multi-source derived evidence needs explicit supply, citation and
authorization semantics. Source locks remain in caller-owned transactions
through generation; concurrent benchmark throughput and lock contention have
not been evaluated. Deterministic embeddings do not establish semantic
retrieval quality, and mocked answers do not establish live-model correctness
or faithfulness. Token usage and cost tracking, batch execution, versioned
datasets and executor persistence into the existing benchmark tables are not
implemented. Hybrid and OKF strategies are not implemented. These limitations
do not block starting Phase 2 dataset and reproducibility work; they must be
addressed before making broad comparative quality, cost or concurrency claims.

Phase 2 should be accepted only with a versioned evaluation dataset; stable
document, source and question IDs; independently verified answers and relevant
passages; answerable and unanswerable cases; exact-match, semantic and
multi-source categories; permission-sensitive cases; development and held-out
splits; a reproducible batch runner; raw per-query results and baseline retrieval
metrics; and consistent configuration and dataset fingerprints. These are
**future criteria**, not Phase 1 implementations. Raw artifacts must contain
approved synthetic or explicitly authorized evaluation data.
