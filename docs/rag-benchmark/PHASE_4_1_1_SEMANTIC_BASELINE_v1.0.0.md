# Phase 4.1.1 — Semantic retrieval baseline v1.0.0

7 December 2026. **PASS for real-semantic cached replay and verification. No fresh API generation was performed or represented as performed.** No OKF implementation, production changes, tuning, held-out retrieval/scoring, commits or pushes.

## Scope, model and official documentation

The starting branch is feature/phase-4-okf at 87a5c90a1e3d9e6641b617d9e195eceaf768ab34. The previous Phase 4.1 deterministic baseline is preserved. Repository inspection found a previously finalized real-Gemini development snapshot generated on 4 December 2026; all exact current corpus/query inputs, identities, dimensions, vectors and checksums match. Reusing that complete coherent snapshot avoids unnecessary paid requests. The provider is semantic-snapshot-v1 replaying actual Gemini embeddings, not SHAKE256 or a mock. The source snapshot remains read-only and unmodified.

Official Gemini documentation lists stable gemini-embedding-2, 8,192 input tokens and configurable 128–3072 dimensions, with 768 recommended. The code requests 768 directly. One embed_content operation per input avoids the model’s multi-input aggregation behavior. [Official model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-embedding-2).

Documents use `title: {title} | text: {content}`, matching the documented document structure. Production queries currently use `title: none | text: {question}`; official text-retrieval guidance instead recommends a task-prefixed query such as `task: question answering | query: {question}`. This benchmark deliberately retains the existing query format rather than introducing a new experimental condition or modifying production behavior. [Official embedding format guidance](https://ai.google.dev/gemini-api/docs/embeddings#task-types-embeddings-2).

The alias is mutable and no immutable revision was returned by the original provider job. Current account endpoint availability was not probed; the configured model is officially listed and its historical cached vectors validate. No claim is made that regenerating the same alias today yields identical vectors. If a future approved fresh call rejects the configured model, stop rather than substituting another model.

## Pre-charge estimate and actual API usage

Before any proposed live calls, local preparation confirmed 60 corpus inputs plus 60 development-query inputs: 120 planned successful embeddings, at most 132 attempts including retries, no generation calls. Prepared inputs total 241,246 ASCII characters. A clearly approximate characters/4 estimate gives about 60,312 input tokens; exact provider token counts require provider metadata/tokenization and were not fabricated. Standard text pricing is $0.20 per million input tokens, making the fresh-job estimate about $0.0121 before tax. A conservative 132 × 8,192-token bound is $0.2163; a $0.25 pre-tax ceiling was proposed for approval. [Official pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-embedding-2).

Fresh generation approval was requested; no paid approval was inferred. The zero-charge offline work continued using the verified cache allowed by the requested cache-reuse scope. **Actual incremental usage: zero new API requests, zero newly consumed provider tokens, $0 incremental embedding cost.** This is not a claim that the historical vectors were free to generate. That original build recorded 123 attempts, 120 successes and three failed attempts/retries; historical token usage and actual billed cost were not recorded and remain unknown.

Embedding API latency is undefined for this checkpoint (zero observations), not reported as zero milliseconds. Replay retrieval latency separately includes in-memory vector lookup and SQL, with no network embedding latency. Fresh generation/network-latency measurement remains conditional on explicit paid approval and usable private credentials; neither is needed to replay the existing semantic cache.

## Persistent cache and integrity

Reuse the existing EmbeddingCache, SnapshotWriter and SnapshotReplayProvider implementation rather than create a second cache. SQLite keys are canonical configurations containing exact prepared-input SHA-256, provider, model, dimensions, task_type, document/query stage and input-format version. Content/title/format changes alter the input hash; stable document/version/chunk and question identities are bound separately in the manifest/spec. There are 120 planned identities and 117 unique persistent keys because some inputs duplicate exactly.

Validation checked every expected identity/input and vector checksum, finite nonzero 768-vectors, SQLite integrity, whole-file hashes, deterministic repeat lookups and read-only write rejection. Seven key-isolation probes (input hash, model, dimensions, stage, format, task configuration, provider) all missed correctly. Replay has no live fallback. Runtime instrumentation counted **900 input lookups, 900 hits, zero misses**: 180 corpus-vector and 720 query-vector hits across the three strategies. The cache hit rate is 100%. Instrumentation delegates unchanged to the original provider and is local to the artifact process.

Subsequent experiments must explicitly choose semantic-snapshot-v1 to reuse both document and query vectors. The older live budgeted provider caches document inputs only; its live query stage intentionally does not reuse that cache. No global/production query cache was introduced. Snapshot checksums assume a trusted local path and are not digital signatures against an actor able to replace both manifest and vectors.

Snapshot manifest SHA-256: `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`. SQLite SHA-256: `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`. The known historical runner-checksum compatibility exception is restricted to this exact manifest; all other source/input/vector/config checks remain active. No historical artifact was rewritten.

## Controlled conditions and timing protocol

Same 60 DEVELOPMENT questions, 30 synthetic TXT documents, 60 chunks, canonical relevance judgments and roles as Phase 4.1. No model-assisted overlay. Same extraction/chunking (700 target, 100 overlap, minimum 100, maximum 800), same final top-k 5, hybrid vector/lexical depths 20/20, equal RRF weights and k=60. Strategies are exact_pgvector_cosine, hybrid_vector_lexical_rrf (AND) and hybrid_vector_lexical_or_rrf_v1 (OR). The supported runner does not independently select standalone lexical modes; their correctness is covered by component/integration tests, not invented standalone scores.

Each strategy gets a fresh owned disposable PostgreSQL database. Four full passes run in stable question order: pass 1 warms vector lookup/database caches; passes 2–4 are measured. There are 240 successful retrieval executions per strategy, 720 total. Each strategy has 180 measured timing observations over 60 questions. Rankings are identical across all four passes for every question. Timing protocol was written before replay and not changed in response to outcomes.

Quality uses the existing question-macro evaluator averaged across measured repetitions: 50 eligible questions, three observations each; ten canonically unanswerable questions are excluded from ordinary quality means. Recall@1/@3/@5 credits complete known-source coverage over saved ranking prefixes, not candidate recall. Precision denominator remains five. MRR/Hit use candidate grades >=2 and DCG retains the existing graded rule. Partial coverage receives no complete-source recall credit. Security checks include all 720 executions, including warm-up and unanswerable queries.

P50 is median and P95 nearest-rank across the 180 measured observations per strategy. Retrieval_ns includes local snapshot lookup, SQL and lexical/fusion work; total_ns is executor latency including authorization/revalidation. Container startup, ingestion and network embedding are excluded. Fixed strategy order and one host still limit production timing generalization. The deterministic baseline used one SHAKE pass rather than repeated warm replay; latency differences across those checkpoints are descriptive, not controlled evidence of embedding-service speed.

## Semantic results

| Strategy | Source R@1 | Source R@3 | Source R@5 | Precision@5 | MRR@5 | Hit@5 |
|---|---|---|---|---|---|---|
| Simple RAG | 0.530000 | 0.886667 | 0.933333 | 0.236000 | 0.775000 | 0.940000 |
| Hybrid AND | 0.530000 | 0.886667 | 0.933333 | 0.236000 | 0.775000 | 0.940000 |
| Hybrid OR | 0.690000 | 0.953333 | 0.970000 | 0.244000 | 0.886667 | 0.980000 |

| Strategy | Complete multi-source sets | Multi-source known-source recall | Judgment coverage |
|---|---|---|---|
| Simple RAG | 7/7 | 1.000000 | 0.200000 |
| Hybrid AND | 7/7 | 1.000000 | 0.200000 |
| Hybrid OR | 7/7 | 1.000000 | 0.206667 |

Complete multi-source coverage means every canonically known positive source for that question is completely covered. It is an evidence-completeness proxy, not formal multi-hop reasoning accuracy; graph-hop/alternative-fact labels are absent. Candidate recall/nDCG, essential/fact coverage, generated-answer correctness, faithfulness and abstention accuracy remain undefined/unmeasured.

| Strategy | Warm retrieval mean / P50 / P95 ms | Warm executor mean / P50 / P95 ms |
|---|---|---|
| Simple RAG | 3.581 / 3.502 / 4.468 | 8.408 / 8.122 / 10.981 |
| Hybrid AND | 37.399 / 36.388 / 43.947 | 41.985 / 41.242 / 50.357 |
| Hybrid OR | 54.528 / 51.618 / 69.965 | 59.157 / 56.117 / 74.884 |

| Comparison | Recall delta | Wins / ties / losses | N |
|---|---|---|---|
| or_minus_vector | 0.036667 | 3 / 46 / 1 | 50 |
| and_minus_vector | 0.000000 | 0 / 50 / 0 | 50 |
| or_minus_and | 0.036667 | 3 / 46 / 1 | 50 |

## Semantic versus deterministic comparison

| Strategy | Metric | SHAKE256 | Real Gemini cache | Absolute delta |
|---|---|---|---|---|
| Simple RAG | Source recall@1 | 0.020000 | 0.530000 | 0.510000 |
| Simple RAG | Source recall@3 | 0.060000 | 0.886667 | 0.826667 |
| Simple RAG | Source recall@5 | 0.086667 | 0.933333 | 0.846667 |
| Simple RAG | Precision@5 | 0.024000 | 0.236000 | 0.212000 |
| Simple RAG | MRR@5 | 0.059000 | 0.775000 | 0.716000 |
| Simple RAG | Hit@5 | 0.120000 | 0.940000 | 0.820000 |
| Hybrid AND | Source recall@1 | 0.073333 | 0.530000 | 0.456667 |
| Hybrid AND | Source recall@3 | 0.120000 | 0.886667 | 0.766667 |
| Hybrid AND | Source recall@5 | 0.146667 | 0.933333 | 0.786667 |
| Hybrid AND | Precision@5 | 0.040000 | 0.236000 | 0.196000 |
| Hybrid AND | MRR@5 | 0.119000 | 0.775000 | 0.656000 |
| Hybrid AND | Hit@5 | 0.180000 | 0.940000 | 0.760000 |
| Hybrid OR | Source recall@1 | 0.136667 | 0.690000 | 0.553333 |
| Hybrid OR | Source recall@3 | 0.346667 | 0.953333 | 0.606667 |
| Hybrid OR | Source recall@5 | 0.573333 | 0.970000 | 0.396667 |
| Hybrid OR | Precision@5 | 0.140000 | 0.244000 | 0.104000 |
| Hybrid OR | MRR@5 | 0.317000 | 0.886667 | 0.569667 |
| Hybrid OR | Hit@5 | 0.640000 | 0.980000 | 0.340000 |

SHAKE256 hashes whole inputs into non-semantic vectors, so its low recall measures an infrastructure fixture, not the quality of production Gemini embeddings. Semantic replay restores meaningful dense ranking, while lexical fusion can change candidate membership/order. The comparison preserves question/corpus/chunk/judgment/authorization settings, but provider representations differ and timing protocols differ. No significance or generated-answer claim follows, and this is not evidence that a future graph algorithm will improve quality.

## Failure and anomaly investigation

Before interpreting gains, all exact input hashes/dimensions/model settings, stable IDs, source alignment and security results were checked. Every new top-five ranking also matches the corresponding saved Phase 3 semantic development ranking (60/60 per strategy). Repetition stability and historical reproduction give no evidence of a current ingestion, compatibility or retrieval regression. Neither fresh vectors nor parameter changes were used to explain away a miss.

Every question with incomplete known-source recall is listed in retrieval-failure-analysis.json, with canonical positive IDs, complete/partial IDs and the exact missing IDs. Partial broad/nested sources can span candidates, so a candidate hit is not complete source coverage. Below-top-five component ranks were not serialized; a missing source cannot be causally assigned to the embedding model or fusion branch from these raw runs alone.

| Strategy | Questions with incomplete source recall | Diagnostic examples |
|---|---|---|
| Simple RAG | 4 | veyra-q132: catalog-s05; veyra-q147: classification-s05; veyra-q191: catalog-s05; veyra-q192: catalog-s05 |
| Hybrid AND | 4 | veyra-q132: catalog-s05; veyra-q147: classification-s05; veyra-q191: catalog-s05; veyra-q192: catalog-s05 |
| Hybrid OR | 2 | veyra-q061: architecture-s01; veyra-q147: classification-s05 |

The earlier development investigation found AND lexical output empty on 57/60 questions, with all four lexical candidates already in the vector pool. Restrictive whole-question conjunction explains why AND may add no source coverage. OR broadens lexical matches; that can recover known sources or displace others. The preserved q061 architecture-s01 regression and catalog-s05 gains are development phenomena, not authorization failures. Current incomplete recall is not hidden by aggregate improvements.

The provider-recommended asymmetric query prefix is a concrete format limitation of this legacy-compatible baseline. Testing it would be a separate development experiment requiring new input hashes/cache version and a fixed protocol; no such tuning or production change is made here. Sparse canonical labels and ambiguous/broad sources are further limitations. The optional model-assisted development annotations remain unaccepted.

## Security and answerability

| Strategy | Forbidden / inaccessible / unverifiable retrieved executions | Unanswerable nonempty measured executions | Execution success |
|---|---|---|---|
| Simple RAG | 0 / 0 / 0 | 30/30 | 240/240 |
| Hybrid AND | 0 / 0 / 0 | 30/30 | 240/240 |
| Hybrid OR | 0 / 0 / 0 | 30/30 | 240/240 |

All supplied-evidence events are also zero in retrieval_only mode. Employee permits COMPANY, HR COMPANY+HR_ONLY, admin all supported classifications; shared role, lifecycle, model/dimension filters and full observed candidate-union revalidation remain unchanged. Final evidence is mapped to original versioned chunks and source spans; diagnostic-only hybrid identities are not exposed by the batch serializer. Unanswerable nonempty retrieval is not an abstention failure when no answer is generated. Quality/abstention metrics for those queries remain undefined.

## Validation, provenance and remaining limits

Full regression: 628 tests passed (619 backend plus nine repository-recovery tests), 86 subtests passed, zero failures/errors/skips/deselections. This includes cache correctness and invalidation, snapshot writer/replay, model/dimension guards, PostgreSQL vector/lexical/hybrid security/concurrency, citations/provenance/history redaction and held-out safeguards. Existing mixed-manifest schema validation does not select held-out examples for generation, retrieval or scoring. Full output and JUnit XML are preserved in regression/.

The isolated companyos_test/owned companyos_benchmark databases were used; application DATABASE_URL and live credentials were disabled for replay/tests. Model-generation calls were blocked. Read-only cache checks used real saved vectors; provider tests used doubles. No dependency, migration or production-source change was needed. Final integrity/cleanup and source-only compilation are recorded in CHECKPOINT.json.

Limitations: historical cached alias without immutable revision; no current API availability/network-latency or fresh billing observation; legacy query formatting; small fictional TXT corpus and sparse human-unadjudicated judgments; limited timing generalization; no formal multi-hop or generated-answer evaluation. The previously scored held-out set is no longer untouched and must not guide OKF development or parameter optimization.

Recommended OKF comparison baseline: freeze these real semantic vectors and existing vector/AND/OR configurations, report paired development source coverage with the same authorization/provenance gates, and retain vector as the production default. Preserve OR as the experimental hybrid. Keep SHAKE256 for deterministic plumbing tests. Define independently reviewed graph/multi-hop expectations and a new confirmatory dataset/protocol before future claims; do not optimize on the scored held-out outcomes. No Phase 4.2 implementation begins here.

## Reproducibility artifacts

New results directory: `backend/evaluation/results/phase411-semantic-baseline-20261207-v1/`. It contains cache-preflight.json, timing-protocol.json, exact *-command.txt runner arguments, four-pass raw run-* directories, evaluator reports, warm semantic-metrics.json, deterministic comparisons, complete failure/reproduction analyses, API usage/cost accounting, regression logs, old-artifact preservation hashes and the recoverable checkpoint. The existing cache and all earlier reports/runs remain unmodified. Read-only cache construction and compatibility checks are reproducible from the saved scripts; completed output directories are exclusive.

Executed orchestration: prepare.py, cache_preflight.py, regression.py, benchmark.py, summarize.py and finalize.py under that directory, using backend/.venv/Scripts/python.exe. The fresh snapshot estimate is saved for an optional later explicitly authorized generation; it is not an executed command or a claimed new snapshot.
