# CompanyOS AI — Phase 7.1 RAG Audit and Baseline

**Assessment date:** 27 November 2026  
**Starting point verified:** `feature/phase-7-rag-optimization` at `9a266591beff84c339e1d0df4fcc245a1182c27d`  
**Scope:** Source audit, deterministic fixture evaluation, PostgreSQL/pgvector integration, and synthetic exact-cosine performance baseline. No production RAG code or database was changed; no live application container or Gemini API was used.

## Executive summary

The current grounded chat path builds a contextual query from up to three previous user questions, embeds it with Gemini Embedding 2 (768 dimensions), and asks PostgreSQL/pgvector for the five nearest eligible chunks by exact cosine distance. Role visibility, soft deletion, active version, extraction/embedding status, and embedding model/dimension constraints are applied in the same SQL query before ordering and limiting. The answer is generated from those chunks, citation IDs are checked against supplied chunks, and user/document authorization is rechecked under locks before persistence. Evidence dependencies support later conversation-history redaction.

The main confirmed retrieval gap is that current production retrieval has no relevance cutoff or abstention decision before generation. The six unsupported or inaccessible questions in the original synthetic fixture all had vector candidates in the offline baseline; this shows retrieval alone does not distinguish “nearest” from “relevant.” The deterministic feature-hash fixture also puts a wrong chunk first on two of 18 answerable questions. These are reproducible fixture results, not a judgment of real Gemini semantic quality.

The disposable PostgreSQL/pgvector test database allowed the previously skipped integration tests and performance benchmark to run. The SQL retrieval authorization checks passed for employee, HR and admin. At 50,000 synthetic chunks, warm application-level P50/P95 ranged from 90.7/96.2 ms (employee) to 269.0/278.6 ms (admin); these are local synthetic measurements, not production predictions. No live application database, container, volume, company document or Gemini API was used.

## 1. Current RAG architecture

```mermaid
sequenceDiagram
    participant UI as ChatPage.tsx
    participant API as POST /api/chat
    participant Mem as conversation_memory.py
    participant Ret as DocumentRetrievalService
    participant DB as PostgreSQL + pgvector
    participant Emb as Gemini Embedding 2
    participant LLM as Gemini generation
    participant Hist as Conversation history

    UI->>API: message, conversation_id?, answer_mode
    API->>API: authenticate; validate request; verify conversation ownership
    API->>Hist: load bounded history; revalidate access to prior evidence
    Hist-->>API: redacted history + surviving evidence dependencies
    API->>Mem: current question + up to 3 recent user questions
    Mem-->>API: contextual retrieval query
    API->>Ret: retrieve(query, user)
    Ret->>Emb: embed one query
    Emb-->>Ret: 768-dimensional vector
    Ret->>DB: cosine distance; authorization/status predicates; order; LIMIT 5
    DB-->>Ret: eligible ranked chunks and provenance
    Ret-->>API: retrieval results
    API->>LLM: current question, untrusted history, untrusted evidence JSON
    LLM-->>API: JSON answer + citation IDs
    API->>API: validate citation IDs; empty/invalid citations cause abstention
    API->>DB: lock/revalidate user and source documents; persist messages, citations, evidence dependencies
    DB-->>API: commit
    API-->>UI: answer, mode, citations
    UI->>API: GET conversation history
    API->>DB: revalidate each grounded answer's source access/version
    API-->>UI: history with inaccessible grounded answers redacted
```

### Lifecycle and exact implementation locations

| Stage | File / function | Behavior |
|---|---|---|
| Frontend submission | `frontend/src/pages/ChatPage.tsx` (`handle`/submit flow around line 262); `frontend/src/api/chat.ts` (`sendMessage`) | Sends message, optional conversation ID, and `general` or `grounded` mode to `/api/chat`. |
| Route/schema | `backend/app/routes/chat.py` (`chat`); `backend/app/schemas/chat.py` (`ChatRequest`) | Auth dependency; 8,000-character message cap; empty/whitespace rejection; conversation ownership. `answer_mode` defaults to `general`; extra fields rejected. |
| Memory load and redaction | `chat.py` (`_load_conversation_context`, `_redact_inaccessible_history`); `backend/app/services/conversation_memory.py` | Loads the last configured messages, validates supplied evidence dependencies against current readable documents and active versions, then selects the largest recent chronological user/assistant suffix under the token budget. If Gemini token counting fails, an encoded-byte estimate is used. |
| Contextual query | `conversation_memory.py` (`build_contextual_retrieval_query`) | Prepends up to three previous **user** questions and the current question. It does not rewrite the query with an LLM and excludes previous assistant answers from the retrieval query. |
| Extraction | `backend/app/services/document_extraction.py` (`extract_document`, format-specific extractors) | PDF page text; DOCX paragraphs, headings and table rows; TXT paragraphs and inferred numbered/section headings. Image-only/partially textless PDF pages become `needs_ocr`; OCR is not performed here. |
| Chunking | `backend/app/services/document_chunking.py` (`chunk_extraction`) | Sentence/location-aware chunking with configured target/min/max/overlap. Oversized segments split by words (then characters); output retains page, paragraph, heading and source-location metadata. |
| Ingestion/embeddings | `backend/app/workers/ingest_documents.py` (`_embed_missing_chunks`, `_persist_embedding`, `_finalize_version`); `backend/app/services/embedding_service.py` | Stores chunk embeddings and stamps model/dimension on the document version. Configured batch size groups work, but `_embed_missing_chunks` invokes `embed_texts` once per chunk. Embedding input prefixes title and chunk text. |
| Retrieval | `backend/app/services/document_retrieval.py` (`_retrieval_conditions`, `_build_retrieval_statement`, `DocumentRetrievalService.retrieve`) | Builds a query vector, checks 768 dimensions, applies SQL predicates, orders cosine distance ascending and chunk UUID ascending, then limits to top K. |
| Authorization | `backend/app/services/document_access.py` (`readable_document_predicate`) | Employee: `COMPANY`; HR: `COMPANY`/`HR_ONLY`; admin: all three visibilities. Unknown roles fail closed. This predicate is inside the retrieval SQL, before ranking/limit. |
| Prompt and generation | `backend/app/services/llm_service.py` (`generate_grounded_response`) | Sends JSON-encoded history and evidence as untrusted data; instructs model to ground answers, report conflicts, check numbers/dates, cite supplied IDs, or abstain. Temperature 0.3, output cap 1,000 tokens. |
| Citation validation | `chat.py` grounded branch | Every returned citation ID must be a supplied chunk ID; accepted IDs are deduplicated. No accepted citations (including an empty list) changes the outcome to `insufficient_evidence`. Citation correctness of the claim itself is not machine-verified. |
| Post-generation authorization | `chat.py` (`_revalidate_before_commit`) | Rolls back prior read transaction; locks and refreshes active verified user; checks password state; locks source documents; verifies not deleted, still readable and exact active `(document_id, version_id)` pairs before commit. |
| Evidence dependency persistence | `chat.py` after message flush; `backend/app/models/conversation.py` (`MessageEvidenceDependency`); migration `f2a6c8d91e43_track_message_evidence_dependencies.py` | Persists retrieved/supplied/cited flags and document, version and chunk identity. Retrieved results supplied to the model are marked supplied; cited requires supplied. |
| History redaction | `chat.py` (`_redact_inaccessible_history`, `get_conversation`) | Rechecks user and document authorization/active version; grounded answers with inaccessible or missing dependencies are replaced with a fixed redaction response and their citations cleared. |

## 2. Retrieval implementation and configuration

| Item | Current implementation |
|---|---|
| Embedding model | `GEMINI_EMBEDDING_MODEL`, default `gemini-embedding-2` (`backend/app/config.py`). The model name is stored with document version and matched at retrieval. |
| Dimension | 768 (`EMBEDDING_DIMENSIONS` in `backend/app/services/embedding_service.py`); dimension matched in retrieval SQL. |
| Embedded text | `title: <title or none> | text: <chunk>`. Query embedding has empty title, resulting in the `none` prefix. |
| Chunk settings | Target 700 tokens, overlap 100, minimum 100, maximum 800. These are environment-configurable and validated in `Settings`. Metadata contains page/paragraph/heading and source locations. |
| Algorithm | Exact cosine-distance expression using pgvector's `<=>` operator through SQLAlchemy `cosine_distance`; ascending distance; UUID tie-break; `LIMIT`. No ANN index was found in the tracked model or migration schema. |
| Top K | Runtime service constructor default 5; allowed range 1–100; no environment setting for top K. |
| Threshold | None in production retrieval. The service returns the nearest eligible rows even when distant. |
| Candidate selection | One embedding query and one SQL nearest-neighbor query. Authorization/status predicates precede limit. |
| Deduplication/diversity | No result deduplication, neighboring-chunk suppression, per-document cap, or document diversity rule in the retrieval service. Duplicate citation IDs from generation are deduplicated. |
| Search/indexes | B-tree indexes include document visibility/deletion, active version, version/document, and chunk/document-version fields. No vector, full-text, or trigram index was found. |
| Exact terms/numbers/dates | No lexical fallback or explicit term/number/date handling in runtime retrieval; these depend on embedding similarity and chunking. |
| Short/follow-up questions | Empty-only query validation. Follow-ups are concatenated with up to three prior user questions; there is no short-query-specific processing or LLM rewrite. |

### Hybrid-search / reranking investigation

Production retrieval does **not** currently perform hybrid search, RRF, reranking, query rewriting, or ANN search. `backend/tests/test_rag_evaluation.py` contains an exploratory challenge-only comparison: PostgreSQL full-text candidate ranking (`to_tsvector`, `plainto_tsquery`, `ts_rank`) is combined with vector results using reciprocal-rank contributions `1/(60 + rank)`. It also computes a `cosine <= 0.85` variant. These experiments use the same role/version predicates, have no independent tuning split, and are not connected to the chat service. The isolated PostgreSQL run found RRF tied exact cosine at Recall@5/MRR@5 (0.875/0.835); the threshold variant scored 0.750/0.771 and reduced negative queries with candidates from 12 to 8 of 12. Neither was adopted.

## 3. Evaluation and instrumentation audit

### Evaluation fixtures and metrics

- `backend/evaluation/rag_corpus.json` and `rag_questions.json`: fictional corpus; 24 questions, including 18 answerable and six unsupported/inaccessible cases; direct facts, paraphrases, multi-chunk, conflict, role and version scenarios.
- `challenge_corpus.json` and `challenge_questions.json`: additional synthetic challenge set; 36 questions, with explicit role, relevance, answerability, forbidden chunk and answer annotations.
- `backend/app/services/rag_evaluation.py`: computes macro Recall@K, Precision@K (K is denominator), MRR@K, retrieval success/hit rate, mean/median/P95 latency. Also contains explicit answer fixture checks and a literal-number review helper. It does not implement nDCG or an unauthorized-result metric.
- `backend/tests/test_rag_evaluation.py`: deterministic SHA-256 feature-hash vectors, isolated-schema PostgreSQL evaluation gated by `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL`, access/active-version assertions, answer-quality fixture checks, and the exploratory lexical/threshold comparison.
- `backend/tests/test_document_retrieval_postgres.py`: exact cosine order/top-K, unauthorized nearest private candidate, role matrix, active version and tie behavior. `test_document_ingestion_postgres.py` covers deterministic ingestion through the worker.
- `backend/evaluation/benchmark_retrieval.py`: reproducible exact-cosine benchmark runner. It validates a loopback `companyos_test` URL, creates and drops one unique schema per size, inserts deterministic synthetic 768-dimensional vectors, measures service and SQL round-trip P50/P95, and captures `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` per role/size.
- These are deterministic regression fixtures, not real semantic embedding evaluation. No live Gemini calls are required by these tests.

### Requested migrations and persisted metrics

- `e912ab034512_chat_performance_metrics.py` creates `chat_performance_metrics` with timestamp, mode, status/outcome, model, retrieved/supplied counts, retrieval config and stage JSON. In the tracked application tree there is no corresponding model, writer, reader, or route; it is schema capacity, not an active measurement pipeline.
- `a241bb9306e1_retrieval_benchmark_runs.py` creates fingerprinted benchmark-run metadata and per-corpus/role observations (`warmup`, iterations, mean, P50 and P95). In the tracked application tree there is no benchmark runner or persistence service/model using those tables. No benchmark rows or reproducible run artifact are present in the tracked tree.
- Chat route emits privacy-conscious log timing for retrieval and generation separately. Retrieval duration includes query embedding, database execution and result materialization; generation duration includes Gemini network/provider time. Neither log separates PostgreSQL execution from embedding/application time, and there is no measured end-to-end persistent metric path wired to the migrations.
- Current RAG metric implementation lacks nDCG and ground-truth semantic faithfulness. Binary relevance labels are available; no graded gains are provided. The new benchmark runner reports unauthorized synthetic returns and separates service-call and SQL-client round-trip timings; it does not change the production instrumentation.

## 4. Retrieval quality baseline

### Fresh offline deterministic reproduction

Separately, I ran a local deterministic ranking reproduction over the checked-in fictional JSON fixtures. It uses the test suite's 768-dimensional token feature hashing, cosine similarity (equivalent ranking to cosine distance for normalized vectors), active fixture chunks, role visibility eligibility, and top five. It does **not** execute `DocumentRetrievalService` SQL, its filters are mirrored in the local evaluator, its latency is not measured, and UUID tie ordering may differ for exact ties. It is an offline ranker baseline, not a database integration result or real semantic quality result.

| Fixture | Answerable cases | K | Recall@K | Precision@K | MRR@K | Hit rate |
|---|---:|---:|---:|---:|---:|---:|
| Original 24-question set | 18 | 1 | 0.806 | 0.889 | 0.889 | 0.889 |
|  |  | 3 | 0.889 | 0.352 | 0.889 | 0.889 |
|  |  | 5 | 1.000 | 0.233 | 0.917 | 1.000 |
| Challenge 36-question set | 24 | 1 | 0.625 | 0.750 | 0.750 | 0.750 |
|  |  | 3 | 0.792 | 0.333 | 0.826 | 0.917 |
|  |  | 5 | 0.875 | 0.225 | 0.835 | 0.958 |

### PostgreSQL/pgvector integration results

The same deterministic fixture evaluation was run against the isolated PostgreSQL/pgvector database using the actual `DocumentRetrievalService` SQL and `_retrieval_conditions`. The answerable rows below are macro averages; service latency was measured once per query at top five and is shared by the K slices.

| Fixture | Queries (answerable) | Recall@1 | Recall@3 | Recall@5 | Precision@5 | MRR@5 | Hit rate@5 | Service P50/P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | 24 (18) | 0.806 | 0.889 | 1.000 | 0.233 | 0.917 | 1.000 | 2.118 / 3.926 |
| Challenge | 36 (24) | 0.625 | 0.792 | 0.875 | 0.225 | 0.835 | 0.958 | 2.188 / 4.729 |

All six original and 12 challenge unsupported/inaccessible questions returned eligible candidates; no-support behavior still depends on generation and its prompt. The evaluation asserted active-version and role visibility for every returned result, and all assertions passed. The dedicated benchmark runner independently measured **zero unauthorized returned chunks** for employee, HR and admin at each of the four corpus sizes. No graded nDCG is available because fixture relevance is binary. Genuine Gemini embedding quality and model-generated semantic correctness remain unmeasured; the deterministic provider was used throughout.

Original set had two top-1 misses (arrival notification and late-arrival paraphrase). Challenge set had six top-1 misses. All six original no-support/inaccessible questions and all 12 challenge no-support/inaccessible questions had one or more eligible candidates. “Eligible” means passed the local mirrored role visibility filter; this is not a measured SQL unauthorized retrieval count.

The repository README records an older isolated PostgreSQL/pgvector reference for the original set with mean/median service latency 5.03/4.75 ms. The current measurements are not directly comparable: they used a Docker Desktop Linux container with PostgreSQL 18 and different host timing conditions.

**Metrics not measured:** nDCG, genuine Gemini embedding quality, grounded-answer semantic correctness, and latency/cost with real model providers. No live Gemini requests were made. Deterministic answer-case unit checks passed, but they are hand-authored expected-string/citation/abstention/conflict checks, not model judgments.

## 5. Performance baseline and query plans

The benchmark runner used 5 warm-ups and 30 measured iterations for every size/role pair. Application service timing includes deterministic query embedding, SQL execution, row transfer and result-object mapping. SQL-client round-trip timing executes the same SQL and fetches rows, excluding embedding and result-object mapping. The separate PostgreSQL server value is the single `Execution Time` from that size/role's `EXPLAIN ANALYZE`; it is not a P50/P95 distribution.

| Chunks | Role | Service P50/P95 ms | SQL round-trip P50/P95 ms | EXPLAIN execution ms | Eligible chunks | Unauthorized returned |
|---:|---|---:|---:|---:|---:|---:|
| 100 | Employee | 1.471 / 1.814 | 1.015 / 1.294 | 0.319 | 34 | 0 |
| 100 | HR | 1.567 / 1.879 | 1.083 / 1.265 | 0.275 | 67 | 0 |
| 100 | Admin | 1.661 / 2.111 | 1.265 / 1.537 | 0.555 | 100 | 0 |
| 1,000 | Employee | 2.706 / 3.386 | 1.870 / 2.681 | 1.160 | 334 | 0 |
| 1,000 | HR | 3.909 / 5.286 | 3.256 / 4.110 | 2.300 | 667 | 0 |
| 1,000 | Admin | 4.717 / 5.592 | 3.924 / 4.755 | 2.527 | 1,000 | 0 |
| 10,000 | Employee | 12.978 / 14.242 | 12.100 / 12.717 | 10.791 | 3,334 | 0 |
| 10,000 | HR | 23.531 / 24.818 | 22.495 / 23.273 | 20.378 | 6,667 | 0 |
| 10,000 | Admin | 32.973 / 36.093 | 31.981 / 37.845 | 30.270 | 10,000 | 0 |
| 50,000 | Employee | 90.725 / 96.220 | 90.741 / 93.785 | 96.961 | 16,667 | 0 |
| 50,000 | HR | 178.690 / 186.901 | 178.094 / 185.651 | 183.842 | 33,334 | 0 |
| 50,000 | Admin | 269.024 / 278.583 | 269.927 / 299.100 | 276.837 | 50,000 | 0 |

### Execution-plan findings

- The 100-chunk plan used a sequential scan of `document_chunks`, then exact cosine sorting. At 1,000 and 10,000 rows, PostgreSQL used a bitmap heap scan and bitmap index scan on the existing `document_version_id` B-tree index; it evaluated distance on the authorized rows and sorted the candidates.
- Every observed plan used PostgreSQL top-N heapsort in memory for the ordered cosine results. At 50,000 rows the plan remained exact, with bitmap heap/index scans. It read shared blocks from storage during the captured plan: 437 chunk blocks for employee, 1,954 for HR, and 2,931 for admin. The raw JSON plan records node details and buffers for all 12 role/size combinations.
- No vector ANN index was present or created. The planner's row filtering used relational indexes, while cosine distance determined ranking. Actual timings are warm local synthetic measurements in a single-container test environment, not production service SLOs.
- Environment: Windows host with Docker Engine 29.4.1, PostgreSQL 18.7, pgvector 0.8.7, Linux image `pgvector/pgvector:pg18-trixie`, 16 Docker CPUs, and 7.39 GiB Docker memory. The benchmark data consisted only of synthetic chunks and deterministic 768-dimensional vectors.
- Raw artifact: `backend/evaluation/results/phase7_retrieval_20261126T184113Z.json` (12 observations with full plans). Test/benchmark schemas were dropped after use; the dedicated test database remains separate from the app database.

## 6. Weaknesses and evidence

| Severity | Finding | Evidence and likely impact | Confidence |
|---|---|---|---|
| High | No retrieval relevance threshold or retrieval-level abstention. | Runtime returns top K even for no-support questions. Offline fixture returned candidates for all 6/6 and 12/12 negative cases. Generation prompt asks the model to abstain, but receives candidate evidence regardless. Can produce unsupported answers if irrelevant text appears plausible. | Confirmed implementation and fixture behavior. Real model impact needs evaluation. |
| High | Retrieval exact-term behavior depends on embeddings alone. | No runtime full-text/keyword path. Deterministic fixture misses include a direct arrival query and its paraphrase. The test-only RRF experiment did not improve aggregate Recall@5/MRR@5 on the challenge set, although exact-term slices still merit separate held-out evaluation. Exact policy names, identifiers, dates or numbers may be missed or outranked. | Confirmed architecture; impact beyond fixture is a hypothesis. |
| Medium | No per-document diversity or overlapping-chunk collapse. | Top K is a global chunk limit; chunks are not deduplicated by text, adjacency or document. Overlap is configured at 100 tokens. Multi-part questions may consume context with redundant chunks or omit another source. | Confirmed implementation; impact needs corpus evaluation. |
| Medium | Follow-up query context contains prior user questions, not prior assistant response/entities. | Up to three old questions are concatenated literally. This resolves some “what about during probation?” turns, but can be noisy, blend topics, or fail references introduced by an answer. | Confirmed implementation; broader failure rate unmeasured. |
| Medium | Embedding ingestion batching does not batch provider embedding requests. | Worker batches IDs, then makes one `embed_texts` call per chunk. Increases provider round trips/ingestion latency and potentially cost overhead; not a retrieval latency issue. | Confirmed code. |
| Medium | Operational metric and benchmark migrations are not wired to current application code. | Tables exist, but no tracked persistence/benchmark runner was found. Current route logs provide only retrieval and generation wall-clock durations. Reproducibility and longitudinal comparisons are limited. | Confirmed tracked tree audit. |
| Low / unmeasured | Conflicting or multi-document evidence selection. | Prompts request conflict reporting, but top five and no diversity/coverage objective govern evidence. PostgreSQL retrieval fixture cases for conflicts and multi-document questions ran; answer correctness remains a hand-authored fixture check rather than model evaluation. | Retrieval coverage tested; grounded answer behavior remains a hypothesis pending model evaluation. |
| Low / unmeasured | OCR-dependent documents. | Extraction marks PDFs needing OCR but this extractor does not perform OCR. Such versions are excluded from retrieval until separately processed. | Confirmed behavior; operational prevalence unknown. |

### Confirmed security properties

- Readable-document predicate is applied in the retrieval SQL before ordering/limit; an unauthorized nearest chunk cannot displace an authorized result by source structure. Role visibility is fail-closed for unknown roles.
- Retrieval additionally requires non-deleted document, exact active version, complete extraction and embedding, matching model and dimension, and non-null embedding.
- After the external generation call, current account state and all source document identities/access/active versions are refreshed and locked before persistence. Access changes return a conflict instead of saving the answer.
- Generated citation IDs must be a subset of supplied chunk IDs; invalid or empty citations cause insufficient-evidence response. Citation source metadata is constructed from retrieval results, not model-provided titles.
- Evidence dependencies are persisted with retrieved/supplied/cited state and used to revalidate and redact history when source access or version changes.
- Prompt serializes history and retrieved text as untrusted data and explicitly bars following embedded instructions. No prompt or company document content was included in this report.
- PostgreSQL security integration tests for unauthorized-nearest, role matrix and active version passed against the isolated pgvector database. The 12 benchmark role/size slices also returned zero unauthorized chunks.

## 7. Prioritized optimization roadmap

No recommendations below are implemented in this phase.

| Rank | Change to evaluate | Problem / expected benefit | Complexity and latency/cost | Security considerations | Required validation |
|---:|---|---|---|---|---|
| 1 | Threshold calibration plus grounded abstention | Reduce unsupported evidence reaching generation. The tested 0.85 threshold removed candidates for only 4/12 negative challenge cases and lowered Recall@5/MRR@5 from 0.875/0.835 to 0.750/0.771; calibrate on held-out reviewed judgments before choosing a threshold. | Low–medium. Can reduce generation tokens/cost; overly strict threshold lowers recall. | Threshold must be applied only after the same authorization/status filters; never use unauthorized candidates for score calibration at request time. | Recall@K, precision@K, negative candidate rate, abstention precision/recall, grounded answer support, per-role slices. |
| 2 | PostgreSQL full-text + vector candidate fusion (RRF) | Improve exact names, policy terms, identifiers and numeric questions while retaining paraphrase recall. Test-only RRF matched exact cosine overall at Recall@5/MRR@5 (0.875/0.835); it needs targeted exact-term evaluation before any runtime adoption. | Medium. Extra query/planning work; likely small DB cost; no extra LLM cost. | Apply identical role, active-version, deletion, model and status predicates independently to both candidate sets before fusion. | Same query split, Recall/Precision/MRR/nDCG, exact-term slices, unauthorized count, P50/P95. Keep held-out tuning questions. |
| 3 | Context de-duplication and document coverage | Reduce repeated overlapping chunks and improve multi-document evidence coverage. | Low–medium; post-query CPU only, may exchange duplicates for lower-ranked chunks. | Preserve source/version provenance and authorization per candidate. | Redundancy rate, unique-document count, multi-source recall, context tokens, grounded answer support. |
| 4 | Contextual query rewrite for follow-ups | Resolve references or answer-introduced entities more reliably than concatenating old user questions. | Medium. Adds model call latency/cost unless generated with existing call; must protect against prompt injection. | Treat history as untrusted and only rewrite query, never bypass authorization. Avoid putting sensitive prior text into an external call without policy approval. | Follow-up slice recall/MRR, rewrite fidelity, latency/cost, injection regression set. |
| 5 | Reranker | Improve ordering where top-five candidates are semantically similar but irrelevant or multi-document evidence is buried. | Medium–high. Adds CPU or model latency/cost; candidate overfetch needed. | Rerank only authorized candidates; candidate text has to remain treated as untrusted. | nDCG@K, MRR, answer support, per-role latency and cost; compare held-out set. |
| 6 | ANN index (HNSW/IVFFlat) only if service targets require it | Exact warm service P95 at 50,000 synthetic chunks ranged 96–279 ms across roles on this local container. This establishes scale cost but not a production target; retain exact ranking unless target latency or larger corpora justify ANN. | Medium operational complexity; index memory/storage, build time and recall/latency trade-off. | Preserve relational authorization filters; test filtered ANN behavior to prevent recall collapse across roles. | Exact-vs-ANN Recall@K, authorized recall, P50/P95 at 100–50k, index size, query plans, write/build cost. |
| 7 | Chunking/context budget refinement | Improve boundaries and reduce unnecessary prompt tokens after measuring overlap and chunk coverage. | Medium evaluation effort; may require re-embedding documents. | Maintain document/version metadata and reindex controls. | Chunk-level relevance, boundary error cases, context token count, retrieval quality and reingestion cost. |
| 8 | Embedding caching | Avoid repeated query embedding for identical normalized queries only if workload demonstrates reuse. | Medium; cache invalidation/TTL and memory/latency trade-offs. | Cache key must include model and normalized query; avoid logging or exposing raw employee queries. | Cache hit rate, retrieval latency, privacy review, model-version invalidation. |
| 9 | Groundedness/abstention evaluation expansion | Current answer checks are explicit fixture cases, not semantic faithfulness metrics. Add independently reviewed claims/evidence judgments before changing prompts. | Medium evaluation cost; model calls should be approval-controlled. | Keep synthetic or approved redacted data; do not send company documents to external evaluators without authorization. | Supported-claim precision, citation precision/recall, numeric/date support, conflict handling, abstention precision/recall. |

## 8. Reproduction commands

From `backend/`, offline deterministic/unit checks:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_rag_evaluation.py tests/test_document_retrieval.py tests/test_document_chunking.py tests/test_conversation_memory.py tests/test_embedding_service.py tests/test_chat.py -q
```

Expected audit run: **84 passed, 2 skipped, 36 subtests passed**. The PostgreSQL retrieval integration is skipped when no dedicated test URL is set.

The full PostgreSQL-backed RAG evaluation uses the existing safety validator and creates a unique temporary schema in the dedicated `companyos_test` database. Only set `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` when it points to an isolated, disposable loopback test database with pgvector, and run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_rag_evaluation.py tests/test_document_retrieval_postgres.py tests/test_document_ingestion_postgres.py -q -s
```

Do not point it at live or shared data. The isolated-database run completed **12 passed** across the retrieval, fixture evaluation, and ingestion PostgreSQL integration files. The previous no-database run (before Docker was started) had 8 PostgreSQL cases skipped.

Run the exact-cosine corpus benchmark from `backend/` using the same dedicated loopback test URL:

```powershell
$env:DOCUMENT_RETRIEVAL_TEST_DATABASE_URL = "postgresql+psycopg://companyos_test_runner:<password>@127.0.0.1:55432/companyos_test"
$env:DATABASE_URL = ""
$env:GEMINI_API_KEY = ""
.\.venv\Scripts\python.exe evaluation\benchmark_retrieval.py --sizes 100 1000 10000 50000 --warmup 5 --iterations 30
```

The runner validates the loopback database name/host, creates one unique schema per size, records JSON results under `evaluation/results/`, and drops each schema in `finally`. Do not point it at an application or shared database. For the isolated database used in this run, the container name was `companyos-phase71-pgtest-20261127-c627dcc3`; the password was generated for the test container and is not included in this report.

The separate offline ranking table remains a local feature-hash comparison, not the PostgreSQL baseline. The benchmark output artifact includes warm-up/iteration counts and full per-role `EXPLAIN (ANALYZE, BUFFERS)` plans.

## 9. Test results, changes and blockers

- Offline regression/evaluation command: **84 passed, 2 skipped, 36 subtests passed**.
- PostgreSQL integration suite: **12 passed** (RAG evaluation, role/active-version retrieval, and deterministic ingestion).
- Exact-cosine benchmark: **12 role/size observations**, each with 5 warm-ups and 30 measured iterations; 50,000 chunks completed; zero unauthorized returns in all slices.
- Changes: created the two Phase 7 reports, `backend/evaluation/benchmark_retrieval.py`, and `backend/evaluation/results/phase7_retrieval_20261126T184113Z.json`. No production RAG behavior or live app database/container/volume was changed. One new isolated test container and volume were created for testing; existing app containers and volumes were left untouched.
- Remaining measurement limits: real Gemini semantic/answer quality and production-sized workload behavior remain unmeasured. `EXPLAIN ANALYZE` is one server timing per role/size; P50/P95 come from repeated service and SQL-client timings.
- Phase 7.2 was not started.
