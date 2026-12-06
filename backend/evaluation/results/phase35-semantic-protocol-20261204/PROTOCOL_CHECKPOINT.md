# Phase 3.5.3a — semantic retrieval protocol checkpoint

Read-only investigation on `feature/rag-benchmark-platform` at HEAD
`3299e83efbf784a63721ab645462890ec370d0cf`. No source, dataset, judgment
or cache file was modified. No provider call, held-out question inspection,
benchmark run or full regression occurred.

## Existing capabilities and gaps

- `app/services/embedding_service.py`: `GeminiEmbeddingService.embed_texts` prepares
  `title: {title or 'none'} | text: {text}` and requests the configured model at
  768 dimensions with unspecified task type. It rejects wrong dimensions and
  nonfinite values. The SDK client is set to one transport attempt.
- `app/services/benchmark_live_provider.py`: `BudgetedGeminiEmbeddingService`
  wraps the existing service with a 1–132 attempt cap, pacing, a 900-second
  deadline, per-attempt counters, safe diagnostics and document cache access.
- `app/services/benchmark_embedding_cache.py`: SQLite entries are keyed by the
  SHA-256 of canonical input configuration (prepared-input SHA-256, provider,
  model, 768 dimensions, task type, stage and input format). Reads verify exact
  config, vector JSON checksum, finite nonzero 768-vector. This is integrity
  checking under a trusted file path, not signed authenticity.
- Read-only inspection of `evaluation/cache/gemini-embeddings.sqlite3` found
  SQLite integrity `ok`, exactly 60 `document` entries for
  `gemini-embedding-2`, 768 dimensions, `title-prefix-v1` and null task type.
  File SHA-256:
  `6a62650c26efab09f95ba2b31eadd112cbeb64573d02a4cb74045e3ab5b2fc0e`.
  No query entries exist. The 60 cache records were not read as vector values
  in this audit.
- `app/services/benchmark_runner.py` injects a provider into ingestion and
  vector/hybrid retrieval, validates corpus/model readiness, uses a disposable
  database and records configuration/code/provider metadata. The current live
  path explicitly permits full *development* only, with a preflight request
  budget. It does not replay query vectors. Two independent live runs would
  call the provider separately and would not prove identical dense inputs.
- `app/workers/ingest_documents.py` defines the small `EmbeddingProvider`
  protocol. `DocumentRetrievalService` calls `embed_texts([query],
  document_title="")`; `HybridRetrievalStrategy` reuses that vector arm once.
  The runner already has a local SHAKE256 fixture, and
  `evaluation/benchmark_retrieval.py` has fixed synthetic vectors. Neither is
  a local semantic model. No semantic replay provider exists.

## Recommended snapshot

Implement a dedicated offline snapshot builder and read-only replay provider
behind the existing `embed_texts` interface. Keep retrieval SQL, fusion, metrics,
production chat and the frozen vector default unchanged. Use existing SQLite
cache serialization for vectors, plus a sidecar manifest; add no dependency or
production migration. Preflight all 60 development queries and corpus chunks
before starting either benchmark container. Missing, duplicate-conflicting or
incompatible entries must fail closed without live fallback.

Snapshot sidecar: version; dataset/manifest and source-file SHA-256; selected
development-ID digest; extraction/chunking and title-prefix versions; model
identifier `gemini-embedding-2`, 768 dimensions, null task type; provider and
relevant code versions; creation time and request counters; stable document
ID/version/chunk ordinal plus exact chunk-text and prepared-input SHA-256; stable
development question ID plus prepared-query SHA-256; per-vector checksum;
complete SQLite file SHA-256. Do not store raw query text, answer labels,
credentials or held-out inputs. Store outside the ingestible dataset tree with
restricted access. Treat vectors and metadata as sensitive artifacts.

Replay opens the snapshot read-only, verifies the manifest and file hash, exact
input configurations, record identities, 768 finite nonzero numbers and each
vector checksum, then uses the same snapshot in both strategies. Hash the
snapshot into each run's reproducibility configuration; check hash before and
after runs. Replayed runs make **zero** external embedding calls. Preserve the
existing separate provider-usage and latency accounting: snapshot build cost is
reported once, replay query latency is not live embedding latency.

For a single fresh, coherent development snapshot, estimate **60 corpus-chunk
+ 60 development-query = 120 base embedding requests**. The current maximum
of 132 leaves 12 attempts for retries; actual attempts may be higher or fail
within the cap. The existing 60 validated document cache entries could reduce
new calls to **60 development queries**, but their model alias has no recorded
immutable provider revision and they were produced earlier. Use them for
preflight/synthetic replay tests; use them for a final semantic snapshot only if
revision compatibility can be established. Otherwise create a new isolated
snapshot rather than altering the historical cache. Query caching is currently
disabled in the live runner; neither raw run artifacts nor the cache can
reconstruct the historical query vectors. No live request is authorized here.

The known held-out split has 140 questions, but no held-out text or labels were
opened. A later approved held-out snapshot would need 140 query embeddings
against the frozen corpus snapshot. The current 132-attempt cap and
development-only live guard cannot execute that in one existing live batch;
design explicit bounded, cumulative-budget preparation before approval.

## Judgment and metric protocol

Development-only manifest inspection found 60 questions, 181 sources and
10,860 possible question/source pairs, with 76 explicit judgments (grades:
0=3, 1=2, 2=2, 3=69). Fifty questions have at least one known relevant
source; ten have none. The earlier semantic vector development report judged
60 of 300 retrieved top-five candidate positions; 240 were unjudged. Sparse
grades and overlap among chunk/source units make an exhaustive relevant-chunk
denominator and comparable ideal candidate ranking unavailable. The evaluator
therefore deliberately sets candidate recall and nDCG to undefined. Missing
judgment does not mean irrelevant. Independent corpus/annotation review remains
pending.

Primary retrieval metric: **paired question-macro known-relevant source
recall@5**, using verified complete coverage of stable grade≥2 source IDs on
the common applicable questions, with denominator/undefined/failure counts and
per-question win/tie/loss reported. This measures known-source coverage only.
Secondary: candidate MRR@5, hit@5, precision@5 with explicit judgment coverage,
DCG, source partial coverage, retrieval/total latency, provider attempts and
failures. Keep candidate recall/nDCG undefined until a valid complete
candidate-unit ideal exists. Do not compare cosine and RRF score magnitudes.
Retrieval-only evaluation cannot establish citation correctness, abstention
accuracy, answer correctness or faithfulness.

Before a final claim, independently review existing development labels and
blindly adjudicate an architecture-neutral pool of development candidate
passages (at least the union of vector and hybrid top-five, with a declared
sampling rule for unreturned material). Preserve original judgments and raw
runs; publish any adjudication as a versioned dataset/protocol amendment with
matched reruns. Do not inspect or change held-out labels during this step.

## Proposed order and gates

1. Implement snapshot builder/replay and synthetic tests without provider calls.
2. Authorize and create one development-only semantic snapshot under an explicit
   request cap, or establish revision-compatible reuse of the 60 document
   vectors. Verify all hashes, identities, vector values and provider counters.
3. Run vector and hybrid sequentially from that *same* read-only snapshot,
   identical corpus/query IDs/roles/top_k/evaluator, with separate artifacts.
4. Review development-only judgments, evaluate paired effects and retain or
   select parameters using only development evidence. Record latency and setup
   cost separately; do not infer production latency from replay timings.
5. Freeze model/snapshot policy, dataset version, vector and hybrid parameters,
   lexical tokenizer/tie rules, primary/secondary metrics, failure treatment,
   uncertainty method, security gates and practical success threshold before
   any held-out execution. A positive observed delta alone is not a complete
   effectiveness claim with sparse judgments and one run.
6. Only after protocol approval, create a separately budgeted held-out query
   snapshot and run the paired final evaluation once. Do not tune thereafter.
7. Report matched source-level retrieval outcomes, uncertainty/coverage,
   provider and setup cost, failures and security separately. Any future
   generated-answer comparison needs its own common context/generator budget,
   citation and abstention rubric; it cannot be inferred from retrieval-only
   results or mock generation.

Security gate for every stage: no forbidden/inaccessible/unverifiable evidence;
SQL candidate authorization and lifecycle predicates remain active; no missing
snapshot entries or provenance conflicts; no failed attempt silently converted
to an empty success; all artifacts limited to the approved split and verified
source mappings. A failure is recorded and stops release of comparative quality
claims. Production Hybrid activation is outside this protocol.

## Next bounded task

Implement and test the read-only semantic snapshot/replay path with synthetic
vectors only: sidecar manifest, preflight, vector validation, fail-closed lookup,
same-snapshot configuration fingerprints for vector and hybrid, and zero-network
enforcement. Preserve the historical cache and all benchmark artifacts. Request
separate authorization for any actual Gemini snapshot generation.
