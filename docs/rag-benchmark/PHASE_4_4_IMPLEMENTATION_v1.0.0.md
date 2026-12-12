# Phase 4.4 ? Permission-aware knowledge graph traversal v1.0.0

11 December 2026. **PASS.** Standalone bounded traversal is implemented and verified. Production ingestion/chat/vector retrieval and all existing retrieval strategies remain unchanged. No Phase 4.5 integration, commits, pushes, migrations, new dependencies, external services, embeddings or generation calls occurred.

## Architecture and interfaces

Branch `feature/phase-4-okf`, HEAD `1503edc5706746f8dd753b57232919802d1425f4`; recovery tag `phase-4.3c-dedicated-complete` unchanged. `app/services/okf_traversal.py` adds `TraversalConfig`, `GraphPath`, `GraphEvidence`, `Expansion`, `expand_graph` and `revalidate_expansion`. These are trusted internal contracts, with no public endpoint or ingestion hook. Direct service invocation is explicit opt-in; `enabled=False` returns without touching the database. Semantic expansion is unsupported and rejected, preserving both prior semantic representations as disabled experimental controls.

Inputs are ranked original `RetrievalResult`/`RetrievalSource` objects or chunk UUIDs and a server-owned typed `SourceSnapshot` catalog. The input list order supplies original rank. No score or query embedding is required. Invalid identities, stale metadata/text and missing graph mappings do not become seeds. Baseline evidence is never mutated; an empty optional expansion cannot remove baseline results.

Iterative batched SQL fits the existing source-snapshot, deterministic graph fingerprint and explicit-reference contracts better than a recursive CTE: Python must verify exact original-source mappings and re-resolve reference evidence, while SQL first filters current authorized endpoints. Existing diagnostic inspectors repeatedly reconstruct/lock per endpoint; they are preserved unchanged. The new service batches eligible chunks/documents/versions, builds, concepts and provenance, then makes at most one structural and one explicit edge query per frontier. No per-node SQL inspection loop is used. A bounded authorized catalog is validated before BFS; this intentionally trades additional admission work for straightforward verifiability.

## Seed mapping, graph validation and ordering

The actual `_retrieval_conditions` predicate enforces COMPANY/HR_ONLY/PRIVATE, deletion, active version, complete extraction/embedding, Gemini model, 768 dimensions and non-null original chunk vectors in SQL. Current active/verified user, password-reset state and role are refreshed; user and role locks are retained. Authorized chunk/document/version rows are read-locked in stable order. Inaccessible rows are excluded before graph/provenance limits and neighbour ranking. Unavailable catalog versions are not reconstructed.

For each eligible source, exact extracted text, title, classification, chunk text/offsets and version must match the database. Reconstructed graph fingerprints, published status/counts, concept UUID/key/type/title and complete exact mention/chunk/span/quote/location witnesses must match. Partial builds or provenance fail closed. Catalog text processing is limited to 4 million authorized source characters. A source with no compatible graph is omitted. One chunk can map to multiple concepts, and repeated chunks/concepts are deduplicated. Seeds rank by original retrieval position, then actual mention-span coverage within that chunk, then stable concept key; structural descendant size is never a relevance signal. Seed and initial frontier caps both apply.

BFS is level ordered. Within a level, original seed rank, distance, relationship type, target and origin concept keys determine ordering. First discovery wins; one bounded path per node is retained. Cycles, shared targets and repeated evidence cannot create independent evidence counts. CONTAINS supports outgoing/incoming/both/none with no redundant inverse storage. REFERENCES defaults outgoing; incoming/both are explicit experimental options. Each reference must bind current source/target builds and verified witnesses, a containing eligible reference chunk, exact quote/span/hash and a successful existing resolver result. A reference is evidence of an explicit reference, not equivalence, causation, dependency or precedence.

Path link IDs are canonical endpoint/type UUIDs, not raw ReferenceBatch/ReferenceEdge UUIDs whose global catalog hash can change when private documents are added. No hidden catalog counts or unresolved issues are exposed. Paired tests confirm that adding private reference candidates neither changes authorized output/path identities nor consumes neighbour/edge budgets.

## Safety and resource controls

Values are conservative development admission controls, not benchmark tuning. Strict integer validation rejects booleans, invalid directions, unsupported semantic policy and excessive settings.

| Control | Default | Hard maximum |
|---|---:|---:|
| Seeds | 5 | 20 |
| Depth | 1 | 2 |
| Neighbours per node | 10 | 50 |
| Unique expanded concepts | 30 | 100 |
| Examined authorized edges | 300 | 2,000 |
| Guarded SQL work statements | 120 | 300 |
| Returned chunks | 20 | 100 |
| Provenance/path dependency records | 2,000 | 10,000 |
| Frontier | 30 | 100 |
| Authorized documents | 64 | 128 |
| Materialized concepts | 512 | 2,000 |
| Execution/statement timeout | 1,000 ms | 5,000 ms |

Additionally, server-owned input is capped at 100 original sources and 256 catalog entries. SQL LIMIT+1 detects materialization overflow before building an unlimited graph. BFS enforces edge/node/frontier/degree limits during expansion; returned chunks and total path dependency records are bounded during resolution. Guarded work SQL is capped separately from fixed savepoint/release/timeout-restore housekeeping (three successful-call statements), giving a default total envelope of at most 123 statements. Diagnostics report guarded work, not those fixed housekeeping statements. Budget failure before verified completion returns no unverified evidence. Edge/node/frontier/chunk exhaustion after safe expansion marks `limited`.

Elapsed checks use an injectable monotonic clock and PostgreSQL statement timeout; lock timeout is 100 ms. The deadline is cooperative between bounded CPU operations and does not preempt Python extraction or engine connection/pool checkout. It is not a strict OS-level wall-clock cancellation guarantee. Real PostgreSQL query cancellation, expired clocks, query/provenance/catalog/concept caps and high-degree nodes are tested. An 80-child structural hub returns at most seven frontier nodes/three chunks under the exercised tighter controls.

## Transactions, revalidation and safe failure

The caller owns the outer transaction and must flush pending writes before calling. Dirty/new/deleted ORM state returns unavailable rather than implicitly flushing business changes. A savepoint isolates graph SQL failure; no service commit occurs. Document/version/chunk/build and actor/role locks provide coherent current-read semantics through the caller transaction. Published structural rows are immutable under existing database guards. A concurrent reclassification test verifies the writer is blocked by the caller-owned read transaction.

Every seed, intermediate, target and reference-evidence passage needed by discovered paths is included in final source revalidation. `revalidate_expansion` repeats the entire bounded authorization/path/provenance resolution at a future use boundary. This is not proof against all races after the caller transaction commits. Future context assembly, citations and response/history persistence must revalidate again under their existing transaction contracts. Long caller transactions hold locks across the bounded authorized catalog; production transaction duration/contention needs separate testing.

Internal states: `disabled`, `empty`, `complete`, `limited`, `budget_exhausted`, `timeout`, `unavailable`. Missing graph tables/coverage, stale versions, source mismatch, database exceptions or unexpected service errors return safe empty results. Errors do not contain database/provider details, titles, denied counts or restricted topology. No public graph diagnostics or logs are introduced. Complete timing-side-channel resistance is not established: shared database plans/load, catalog input size and lock timing can affect execution. Catalog admission is trusted server input, not a user-visible graph inventory.

## Original evidence and Phase 4.5 adapter

Each result contains the original chunk UUID/text, document/version IDs, title, filename, version/ordinal, page/paragraph/heading and copied structural metadata in the existing single-passage `RetrievedEvidence`/`RetrievalSource` contracts. `score=None`: there is no fabricated cosine distance or graph confidence. Path metadata separately preserves seed rank, distance, canonical concept/link IDs and all required dependency chunk IDs. `Expansion.fusion_candidates()` preserves original passage identities and contiguous ranks and is accepted by the existing unchanged RRF contract.

IMPORTANT: the single-passage RRF projection cannot carry the entire path sidecar. Phase 4.5 must retain `GraphEvidence` paths keyed by chunk identity alongside fusion, revalidate the full graph dependency set, and fall back to unchanged vector evidence when graph expansion fails. Do not treat the projection itself as an authorization grant or persist graph summaries as citations. The ordering is deterministic, not relevance-optimized.

## Hand-authored synthetic traversal evaluation

`tests/fixtures/okf_traversal_v1.json` independently specifies literal expected paths/passages for three documents and 12 chunks, with one seed and four known relevant passages (three additional). Gold is implementation-authored and requires independent human review. Each of six predeclared policy/depth settings used one unmeasured warmup and ten serial measured repetitions. No parameters changed in response to quality results.

| Policy | Extra relevant / irrelevant | Expansion P / R | Known chunk coverage after | Known source coverage after | Wall P50 / P95 ms | Guarded SQL |
|---|---:|---:|---:|---:|---:|---:|
| contains_1 | 1 / 1 | 0.500 / 0.333 | 0.500 | 0.333 | 22.05 / 26.08 | 14 |
| contains_2 | 1 / 1 | 0.500 / 0.333 | 0.500 | 0.333 | 20.97 / 22.76 | 15 |
| references_1 | 1 / 0 | 1.000 / 0.333 | 0.500 | 0.667 | 22.28 / 24.41 | 14 |
| references_2 | 2 / 0 | 1.000 / 0.667 | 0.750 | 1.000 | 25.95 / 29.46 | 15 |
| combined_1 | 2 / 1 | 0.667 / 0.667 | 0.750 | 0.667 | 21.38 / 22.66 | 15 |
| combined_2 | 3 / 2 | 0.600 / 1.000 | 1.000 | 1.000 | 25.04 / 27.20 | 17 |

Without expansion, known chunk coverage is 1/4 and known source coverage 1/3. Precision divides additional gold chunks by all additional chunks; expansion recall divides additional hits by three known relevant non-seed chunks. Whole-source completion here means all three named source documents are reached, distinct from acquiring all four gold chunks. References depth two completes known source coverage but misses the Alpha first-rule chunk; combined depth two acquires all four gold chunks and adds two irrelevant ones. Duplicate evidence, unauthorized and unverifiable evidence are zero in all 60 measured calls. Seed mapping/discovery rate is 100%; fallback and budget exhaustion frequency are zero in this quality fixture. Separate tests deliberately exercise failures/limits.

Representative path: Alpha Guide ? REFERENCES ? Beta Policy ? REFERENCES ? Gamma Guide; containment Alpha Guide ? CONTAINS ? First Rule. Paths never traverse a denied intermediate even if Gamma is public. Full traces and exact observed original passages are in `synthetic-evaluation-final.json`. These are candidate-pool results, not ranked Recall@5, answer quality or proof of general improvement.

## Frozen semantic development seed comparison

`evaluate_frozen_development.py` reads only the already-saved development runs from Phase 4.1.1, verifies split=development for every record, and takes the unchanged first repetition for each of 60 questions per vector/AND/OR strategy. All 30 synthetic document titles were available in saved metadata. Exact original chunks are aligned to current TXT extraction; 60 exact source-vector cache hits come from the original read-only 120-entry snapshot. Runtime IDs across the three original disposable runs are projected through native document/ordinal identity without changing rank, passage or role. No original retrieval is rerun, no query text or canonical question labels are loaded, and no new embeddings are generated.

All 30 current structural builds publish, and all seed chunks map, but this corpus produces **zero verified CONTAINS and zero REFERENCES edges**. Its SECTION-style headings lack the reliable Markdown hierarchy required by the frozen structural builder, and its policy mentions do not resolve into the explicit relationships supported by the frozen reference detector. Across all 1,080 calls (3 strategies ? 60 questions ? 6 policies), results are complete with **zero additional chunks, zero duplicates, 100% seed mapping and zero fallback/budget exhaustion**. This dataset supplies no graph expansion opportunity under these verified policies. The implementation is not changed to manufacture a benefit.

Expanded candidate coverage therefore remains exactly the original seed coverage. Newly relevant and irrelevant discovered counts are both zero; candidate precision and conditional recall for an empty expansion remain undefined. Existing canonical source coverage/complete multi-source counts are unchanged by identity; they were not rescored. No ranked retrieval or RRF comparison occurs. The preserved semantic source Recall@5 remains Simple RAG 93.33%, Hybrid AND 93.33%, Hybrid OR 97%; no new final Recall@5 claim is made. Canonical labels were not inspected for development. These comparisons ran during regression and are used for coverage only, not controlled latency.

## Operational measurements and query plans

Environment: Python 3.13.5, Windows AMD64, AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD, 16 logical CPUs, isolated PostgreSQL 18.7 (Debian 18.7-1.pgdg13+2) with pgvector 0.8.7. Single-host warm timings are not production scalability or statistically controlled significance evidence.

Seed-mapping timing includes authorized catalog loading, reconstruction and SQL setup; traversal timing covers frontier edge queries/BFS; evidence-resolution timing includes final dependency revalidation. Outer wall timing additionally includes restoration and savepoint housekeeping. Raw ten-repetition values, P50/P95 for every phase, edge/frontier/node/chunk counts and environment are retained in `synthetic-evaluation-final.json`. Guarded queries span 14?17, plus three fixed housekeeping statements; one-to-two-hop increments are one for a single relation policy and two for combined. No per-node query pattern appears in the measured cases.

EXPLAIN shows `ix_okf_sources_chunk` for original chunk provenance and `ix_okf_references_out` for outgoing references on this fixture. Existing structural outgoing/incoming and reference incoming indexes are retained. Full graph admission additionally batches build/node/provenance validation; these small plans do not prove large-corpus performance. No speculative index or migration was added. Exact final service SQL is separately captured in `actual-query-plans.json` by `capture_actual_plans.py`: published builds use `uq_okf_published_version`, concepts use `uq_okf_concept_key`, structural frontier queries use `ix_okf_edges_incoming`, and reference queries use `uq_okf_reference_published`/`uq_okf_reference_pair` on this fixture. The actual batched provenance load uses a sequential scan. The earlier chunk-ID/source-build point lookups are illustrative index checks, not a claim that every service query uses those point-query plans. Future larger-catalog tests should examine this admission scan before proposing an index. All warm measurements share one caller-owned fixture transaction; session/plan caches and read locks are warm, so independent transaction and writer-contention costs remain unmeasured.

### Measured phase boundaries and work counts

| Combined two-hop phase | P50 ms | P95 ms |
|---|---:|---:|
| seed_mapping_ms | 12.774 | 14.532 |
| traversal_ms | 6.301 | 6.789 |
| evidence_resolution_ms | 4.323 | 4.487 |
| wall_ms | 25.036 | 27.204 |

| Policy | Examined edges | Max frontier | Expanded nodes | Returned chunks |
|---|---:|---:|---:|---:|
| contains_1 | 2 | 2 | 2 | 2 |
| contains_2 | 2 | 2 | 2 | 2 |
| references_1 | 1 | 1 | 1 | 1 |
| references_2 | 2 | 1 | 2 | 2 |
| combined_1 | 3 | 3 | 3 | 3 |
| combined_2 | 5 | 3 | 5 | 5 |

All ten measured repetitions per case have identical evidence/work counts. The independent source-span check also confirms all 60 frozen corpus chunks have concept mentions, so the frozen-seed mapping coverage is not merely a document-eligibility count.

## Security and actual regression

COMPANY/HR_ONLY/PRIVATE roles, unauthorized roots/intermediates/final nodes, reference chunk eligibility, stale metadata, versions, classification, role revocation, disabled users, graph retirement/provenance removal, cycles, convergence, incoming directions, high degree, budgets, real cancellation and rollback/fallback are tested. Paired private-node and private-reference additions preserve visible evidence and canonical path identities and examined-edge/query counts. Existing production authorization, citations, provenance and history redaction remain byte-identical.

The full permitted suite passed **944 tests and 86 subtests**, zero failures/errors/skips/exclusions, exit 0, 371.07s. All 889 prior test IDs remain, plus 55 new tests. Existing repository recovery and all PostgreSQL integrations ran. **174 backend Python files compile**; runtime/tests were unchanged after final suite launch. The sole reused-harness anyio rewrite warning is not a failed test.

Guards recorded zero external connections, unauthorized databases, actual held-out retrieval or scoring. Thirty read-only manifest validations occurred solely inside existing authorized regression tests; no manual held-out records were opened. Earlier focused failures (immutable-build test setup and raw-driver timeout classification) are corrected and retained with logs; one saved-seed invocation used an incorrect relative test path and failed collection before execution, then succeeded with an absolute path. No failure or skip is hidden.

All **1770 protected file hashes match** with zero differences, including canonical data/judgments, protocols, frozen semantic/dedicated snapshots and prior graph/Git artifacts. Dedicated snapshot SHA remains `9af6aac39ac2f83d710050455874d3aaccffca9b29df75398c977c4f568ed058`. Source snapshot SQLite SHA remains `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`. Isolated database logical fingerprint remains `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`; zero temporary schemas or disposable containers remain, and the original test container is stopped again. Application database access, provider calls and cost are zero.

## Files, recovery and Git proposal

New service: `backend/app/services/okf_traversal.py`. New tests: `test_okf_traversal.py`, `test_okf_traversal_postgres.py`, `test_okf_traversal_evaluation.py`; new gold fixture: `tests/fixtures/okf_traversal_v1.json`. New docs: this report and `PHASE_4_4_CHECKPOINT.md`. New versioned outputs: `backend/evaluation/results/phase44-traversal-20261211-v1/`, including reproducible saved-seed evaluation, synthetic/coverage results, exact commands, native test output, protected-hash inventory and verification receipt. Existing source/tests/configuration/dependencies/migrations are untouched.

Proposed dependency order: (1) service + contract/security/PostgreSQL tests + synthetic gold (`feat(graph): implement bounded permission-aware knowledge traversal`); (2) evaluation helper, reviewed aggregate results and implementation/recovery docs (`docs(graph): record permission-aware traversal verification`). No staging, commits or pushes are performed. Raw/native logs, pytest copies, database/container/host records and protected-input inventories stay local. No raw vector file is added. Selective publication requires a separate final Git security review, byte-preserving attributes where needed and actual user authorization.

Persistent recovery instructions are in `PHASE_4_4_CHECKPOINT.md`. Complete outputs and checksums live in the versioned directory. Never overwrite earlier outputs or rerun generation. Regression reproduction uses the existing `verify_phase4_checkpoint.py --output <new-directory>`; the development helper must be passed as an absolute `--tests` path because that envelope changes to backend.

## Limitations and recommended Phase 4.5 boundary

The trusted snapshot catalog is bounded, not a general server-wide graph inventory/search API. It must be maintained/rebuilt outside production ingestion for now. Authorized catalog reconstruction/locks are substantial admission overhead and can serialize writers; larger graph/query-plan/load tests remain necessary. One path per concept deliberately discards alternate explanations. Field-level CPU deadlines are cooperative and timing/cache/lock side channels remain. Error fallback is optional evidence only, never an authorization bypass.

The synthetic gold is tiny and not independently adjudicated; the frozen corpus has no verified traversable edges. This phase establishes correctness and bounded candidate discovery, not improved final ranking, faithfulness, calibrated confidence or answer accuracy. The scored held-out set must not be used for OKF development or tuning. Phase 4.5 should add an explicitly selected experimental strategy, preserve vector fallback, retain chunk-to-path sidecars through unchanged RRF, and revalidate all dependencies before context/citation/persistence. Use a separately reviewed development evidence-discovery fixture for quality testing. Keep semantic hints disabled; do not activate production graph retrieval based on these results.

**Stop before Phase 4.5.**

Final coverage note: both concurrent document reclassification and graph-publication retirement are explicitly tested. The first 942-test full run remains a successful earlier receipt. The final 944-test run includes the added graph-publication case and shared-target tie non-interference test. The final tie-breaker uses verified target and origin concept identities; private catalog-dependent database row IDs cannot choose an alternate authorized path. The first extra concurrency attempt hit a connection timeout after the test container had already been restored to stopped state; after readiness, concurrency-final-02 passed both cases. All attempts remain preserved.

Measurement refresh: evaluation-final ran the unchanged six fixtures on the final endpoint-key sorting implementation, after both full regression processes had exited. All expected passages and configurations match the first evaluation. The original synthetic-evaluation.json remains preserved. Frozen saved-seed coverage is unaffected by the tie correction because its verified graph contains no edges.
