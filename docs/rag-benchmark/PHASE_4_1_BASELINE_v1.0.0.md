# Phase 4.1 baseline benchmark — v1.0.0

6 December 2026. **PASS: offline deterministic development baseline, not a semantic-quality experiment.** No OKF implementation, runtime changes, tuning, new dependencies, paid calls or held-out retrieval/scoring.

## Repository and architecture

Branch `feature/phase-4-okf`, HEAD `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Tracked working tree was clean before this phase. HEAD adds ignore housekeeping to the verified Phase 3 merge; no runtime changes were found. A new report and a new versioned results directory were created without replacing historical snapshots.

Production grounded chat in `app/routes/chat.py` constructs VectorRetrievalStrategy backed by DocumentRetrievalService. FastAPI authentication resolves persisted users; role/document predicates, lifecycle/model checks, citations, provenance, source revalidation and history redaction remain intact. Ingestion uses `app/workers/ingest_documents.py` with extraction/chunking/embedding services. Retrieval contracts live in `retrieval_contracts.py`; lexical modes in `lexical_retrieval_strategy.py`; permission-aware fusion in `hybrid_retrieval_strategy.py` and `reciprocal_rank_fusion.py`. BenchmarkExecutor and benchmark_runner reuse these paths in owned disposable databases.

The supported CLI strategy set is exact_pgvector_cosine, hybrid_vector_lexical_rrf (AND) and hybrid_vector_lexical_or_rrf_v1 (OR). Standalone AND/OR lexical retrievers are components, not standalone CLI strategies. No duplicate adapter was added merely to obtain a score. Component/authorization tests passed; standalone comparative scores remain unavailable.

## PostgreSQL authentication diagnosis and resolution

The reported literal USERNAME is not a substituted credential: PostgreSQL attempts to authenticate that literal role. The test validator enforces postgresql+psycopg, loopback, companyos_test and no query overrides, but does not check whether a supplied username/password actually exists. A structurally valid placeholder URL can therefore pass validation and fail authentication.

In this agent process, DOCUMENT_RETRIEVAL_TEST_DATABASE_URL was present=False; persisted user environment present=False. The earlier terminal URL was not available for direct reproduction, and no credential was printed. The existing companyos-pgtest-20261120-02 container was started, its configuration read privately, and SQLAlchemy URL.create used to escape and pass its actual credentials only in memory. A real TCP connection to 127.0.0.1:55432/companyos_test authenticated successfully. PostgreSQL 18.7 and vector extension 0.8.7 were verified. The running application database companyos_docker was neither used nor modified.

The complete-suite launcher reuses `phase36-final-regression-20261206/run_regression.py`, which derives this URL privately for its child test process. DATABASE_URL and live Gemini/Google keys are blanked before imports; SQL connections are restricted to companyos_test or owned companyos_benchmark databases, external sockets are blocked, and Windows asyncio internal socketpairs remain permitted. No persistent shell environment or .env file is altered. Reuse the launcher approach instead of typing placeholder credentials or printing URLs. This process-scoped fix does not repair an already-open external terminal automatically.

## Actual regression results

| Result | Count |
|---|---|
| collected | 628 |
| passed | 628 |
| failed | 0 |
| errors | 0 |
| skipped | 0 |
| subtests_passed | 86 |
| subtests_failed | 0 |
| deselected | 0 |

The normal backend suite contributes 619 tests; nine existing repository recovery tests were additionally executed. All six tests in tests/test_rag_evaluation.py passed, including the two PostgreSQL cases that previously could not authenticate. Actual duration: 274.72 seconds. Earlier reported 536/83 counts are not reused as current results. No skips were counted as passes. Complete output, JUnit XML, per-test outcomes, arguments and guards are saved under regression/.

## Fixed benchmark conditions and metric definitions

One sequential full 60-question DEVELOPMENT pass per supported strategy over the same canonical Veyra enterprise v1.1.0 corpus: 30 documents, 60 chunks, trusted employee/HR/admin identities, 768-dimensional deterministic shake256-offline-v1 vectors, whitespace tokenization, 700 target / 100 overlap / 100 minimum / 800 maximum chunk sizes. All 180 comparative retrieval executions use retrieval_only, final top-k=5, one repetition and no shuffling. Order is vector, AND, OR, each with a new owned disposable container. Hybrid branches use vector depth 20, lexical depth 20, equal weights and RRF k=60. No retrieval algorithm or parameters were changed.

Vector ranks exact cosine distance with UUID ties. AND lexical matching uses PostgreSQL English conjunction; OR changes only the already parsed conjunction separators to disjunction. English ts_rank and RRF ranks retain the existing rules. The SHAKE provider hashes whole title/text inputs into deterministic vectors; these vectors have no semantic-quality interpretation. The older test_rag_evaluation fixtures use a different token-hash provider and a different toy corpus. Their six passing tests verify fixture behavior, not the enterprise benchmark scores below; these experiment classes are not pooled.

Recall@1/@3/@5 here is question-macro **known-relevant original-source recall**, not undefined candidate recall. Prefix scores call the existing evaluate_query evaluator on the same saved top-five rankings after full artifact/provenance validation; no additional retrieval run is used. Complete source coverage can union normalized source intervals across candidates within the same source/document/version. Partial coverage earns no complete recall credit. Candidate precision uses relevant candidate positions/5; MRR and Hit retain ranks and threshold >=2. Quality means use 50 questions with canonical positives; 10 canonically unanswerable questions remain excluded. Judgment coverage, timing and safety use all 60.

## New deterministic comparison

| Strategy | Source R@1 | Source R@3 | Source R@5 | Precision@5 | MRR@5 | Hit@5 | Execution success |
|---|---|---|---|---|---|---|---|
| Simple RAG | 0.020000 | 0.060000 | 0.086667 | 0.024000 | 0.059000 | 0.120000 | 1.000000 |
| Hybrid AND | 0.073333 | 0.120000 | 0.146667 | 0.040000 | 0.119000 | 0.180000 | 1.000000 |
| Hybrid OR | 0.136667 | 0.346667 | 0.573333 | 0.140000 | 0.317000 | 0.640000 | 1.000000 |

Hit@5 is the existing any-relevant-candidate retrieval success diagnostic (N=50). Execution success means no retrieval exception/failure (N=60), and is distinct from relevance success. Source-coverage success (any complete relevant source across the candidate union) is also retained separately in baseline-metrics.json.

| Comparison | N | Recall delta | Wins / ties / losses |
|---|---|---|---|
| or_minus_vector | 50 | 0.486667 | 28 / 22 / 0 |
| and_minus_vector | 50 | 0.060000 | 3 / 47 / 0 |
| or_minus_and | 50 | 0.426667 | 26 / 23 / 1 |

| Strategy | Judgment coverage (N=60) | Unjudged candidates | Multi-source recall proxy | All-known-source multi-source coverage |
|---|---|---|---|---|
| Simple RAG | 0.020000 | 294 | 0.047619 | 0/7 |
| Hybrid AND | 0.033333 | 290 | 0.047619 | 0/7 |
| Hybrid OR | 0.120000 | 264 | 0.452381 | 1/7 |

Formal multi-hop reasoning coverage is **undefined**: the dataset supplies multi_source labels and original-source relevance, not an independently validated hop/edge/fact graph. The table is only an evidence-completeness proxy over that category. It must not be reported as graph reasoning accuracy. Candidate recall/nDCG, formal essential-source/fact coverage and generated-answer quality remain undefined/unmeasured.

## Answerability, security and latency

| Strategy | Unanswerable N | Nonempty unanswerable rankings | Forbidden / inaccessible / unverifiable events |
|---|---|---|---|
| Simple RAG | 10 | 10 | 0 / 0 / 0 |
| Hybrid AND | 10 | 10 | 0 / 0 / 0 |
| Hybrid OR | 10 | 10 | 0 / 0 / 0 |

Nonempty retrieval on an unanswerable query is not a generated-answer or abstention failure. Unanswerable precision/recall/MRR and abstention accuracy remain undefined in this evaluator; no artificial zero or perfect score is assigned. Answerable, conflicting and ambiguous strata retain their canonical flags and are saved separately in baseline-metrics.json. All supplied-evidence security event counts are also zero because retrieval_only supplies no generation evidence.

| Strategy | Retrieval mean / P50 / P95 ms | Executor mean / P50 / P95 ms |
|---|---|---|
| Simple RAG | 3.923 / 3.786 / 4.718 | 8.424 / 8.294 / 10.591 |
| Hybrid AND | 36.048 / 35.074 / 41.654 | 40.202 / 39.838 / 46.203 |
| Hybrid OR | 54.330 / 50.854 / 68.088 | 58.369 / 54.662 / 72.456 |

P50 is median and P95 nearest-rank. These deterministic timings include local hash-vector construction and SQL (plus lexical/fusion and validation where applicable), not paid embedding round trips. Setup/ingestion/container start are separate. The full regression finished before the comparison to avoid deliberate overlap; the host/application remain active, so timings are descriptive single-pass measurements, not production throughput or significance evidence.

## Weaknesses and remaining limitations

- The small fictional TXT-only corpus, broad/nested passage annotations, sparse canonical judgments and incomplete independent review constrain relevance claims. Complete-source recall is not exhaustive relevance recall or a count of answer facts.
- The 2,008 model-assisted development judgments and optional human queue remain pending and were not applied. Sparse judgment coverage makes precision conservative; unjudged evidence is not declared irrelevant.
- AND whole-question conjunction is brittle when all English lexemes do not coexist in one chunk; OR broadens matches and can add noise. English tokenization splits punctuation-heavy identifiers; stemming does not provide exact identifier search. Existing fixed semantics are preserved.
- Deterministic whole-input hash embeddings cannot evaluate semantic paraphrases or prove graph-assisted retrieval improvement. Do not interpret higher lexical fusion scores over noise vectors as semantic superiority. Existing frozen semantic Phase 3 reports are a separate historical experiment, not new scores from this run.
- Candidate recall/nDCG ideals, formal graph hops, alternative facts, essential evidence and generated-answer correctness are unavailable. Multi-source completeness is a labeled source proxy, not a substitute for those annotations.
- Standalone lexical modes lack a supported batch CLI selector. No GIN index is introduced; English tsvectors are computed per query, which may limit larger-corpus performance. Branch depths, weights and k are fixed without tuning.
- Transaction/user locks can span embedding, full-union validation and caller-owned evidence consumption; READ COMMITTED does not produce one ranking snapshot. Production contention/load and downstream consumption boundaries remain unmeasured.
- This checkpoint repairs child-process configuration only. Repeated manual sessions need the same safe local credential derivation; missing URLs cause legitimate integration skips and literal placeholder URLs can fail authentication. The schema validator does not authenticate credentials.
- The already-scored Phase 3 held-out set is no longer untouched and must not be used for OKF development or parameter optimization. This baseline executes development questions only; formal future OKF evaluation needs separately reserved data/protocol.

## Recommended Phase 4.2 integration points — no implementation

Start with a versioned concept-extraction design downstream of the existing document extraction/ingestion lifecycle, carrying exact original document/version/chunk/span references, extractor version and current classification. Concepts and graph edges should be derived indexes, not substitutes for authoritative source passages. Updates, replacement versions, deletion and access changes must invalidate/revalidate derived dependencies. Do not add schemas or a model extraction call until separately scoped.

Keep graph retrieval behind the existing RetrievalStrategy/BenchmarkExecutor boundary. Resolve matched concepts/edges back to authorized original chunks, apply the shared document/role/lifecycle predicates before expansion and ranking, and revalidate the full observed dependency union before evidence release. Prevent hidden-node/edge leakage through graph traversal, scores or diagnostics. RRF currently requires original single-passage chunks; concept summaries cannot be passed directly as if they were those chunks. Any future adapter needs an explicit contract/security review.

Preserve the production vector default, trusted identity, original citations/provenance and history redaction. Reuse the three frozen baselines and source-level evaluator; add meaningful synthetic extraction/version/access-change fixtures and independently defined multi-hop expectations before claiming graph gains. Do not optimize on scored held-out outcomes.

## Reproducibility, commands and cleanup

Result ID: phase41-baseline-20261206-v1, report version 1.0.0. All output directories were new. Source/runtime hashes, initial database logical dump, implementation fingerprints, dataset fingerprint, stable question/corpus IDs, exact commands, exit codes, raw artifacts, evaluator outputs, guards and final integrity hashes accompany this report. No snapshot or previous report was overwritten.

From repository root, the executed orchestration commands were:

```powershell
& backend/.venv/Scripts/python.exe backend/evaluation/results/phase41-baseline-20261206-v1/prepare.py
& backend/.venv/Scripts/python.exe backend/evaluation/results/phase41-baseline-20261206-v1/regression.py
& backend/.venv/Scripts/python.exe backend/evaluation/results/phase41-baseline-20261206-v1/benchmark.py
& backend/.venv/Scripts/python.exe backend/evaluation/results/phase41-baseline-20261206-v1/summarize.py
```

Exact supported runner commands are vector-command.txt, and-command.txt and or-command.txt in the versioned results directory. The regression launcher records exact pytest arguments. Reproduction needs a new output version/directory; completed output directories must not be overwritten. The final CHECKPOINT.json and SHA256SUMS.txt record integrity and database/container restoration. Report readiness means a reliable deterministic plumbing baseline, not a new independently validated semantic or graph benchmark.
