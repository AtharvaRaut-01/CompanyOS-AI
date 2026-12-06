# Phase 3 completion â€” retrieval benchmark platform

6 December 2026. Phase 3.6 **PASS**; overall Phase 3 **PASS within the documented offline/synthetic scope**. No production Hybrid activation or OKF implementation occurred.

## Implemented components

The phase provides typed source-preserving retrieval contracts, exact pgvector cosine control, AND and OR PostgreSQL lexical retrieval, deterministic equal-weight RRF, full candidate-union authorization/revalidation, concurrency/transaction tests, BenchmarkExecutor, isolated batch runner, stable source/chunk provenance, offline metrics/reporting, embedding cache, bounded snapshot preparation, integrity-checked replay, label-free held-out inputs and separately authorized post-lock scoring. Production chat continues to use Simple RAG.

## Final verification

- Full unfiltered backend suite plus nine repository recovery tests: **628 passed, 0 failed, 0 errors, 0 skipped, 0 excluded, 0 deselected**; **86 subtests passed**, 0 subtest failures. Final pytest exit 0; duration 279.47 seconds.
- All three earlier focused exclusions now passed: frozen 60+60 development dry-run plan, preparation-failure counter preservation, and synthetic vector/hybrid artifact compatibility. Explicit user authorization permitted read-only mixed-manifest validation; actual held-out retrieval/scoring remained blocked.
- Source-only Python compilation passed for 140 backend Python source files, exit 0. No bytecode execution was used for compilation.
- Final guards recorded zero external connection attempts, unauthorized database connections, actual held-out executions or actual held-out scoring attempts. SDK protocol tests use in-memory transports or client doubles; they make no live model calls.
- Frozen protocol, canonical dataset/judgments, snapshots/cache, historical raw/scored benchmark artifacts and final comparative report retained their hashes. The separate Phase 3.6 checkpoint records all hashes, Git whitespace results and database cleanup.

The initial full run and focused reproductions remain preserved. Its offline envelope incorrectly blocked Windows asyncio's internal loopback socketpair; only that internal operation is now allowed. A legacy selection test expected arbitrary held-out subsets that the frozen protocol correctly rejects; its assertion now verifies fail-closed behavior. One initial reproducibility assertion saw tracked edits during that run; the complete final rerun used stable tracked inputs. These are test/envelope corrections, not retrieval/runtime corrections; no frozen implementation fingerprint changed.

## Canonical conclusions and frozen baselines

| Strategy | Held-out recall@5 | MRR@5 | Mean retrieval ms | Decision |
|---|---:|---:|---:|---|
| exact_pgvector_cosine | 0.961652 | 0.860177 | 3.45 | Production default/control |
| hybrid_vector_lexical_rrf | 0.961652 | 0.882006 | 35.31 | Historical comparator |
| hybrid_vector_lexical_or_rrf_v1 | 0.983776 | 0.913274 | 51.93 | Preferred experimental hybrid |

All 420 final retrieval executions succeeded; all three strategies recorded zero forbidden, inaccessible or unverifiable emitted evidence events. Quality N=113; security/coverage/timing N=140. OR versus vector recall: +2.2124 percentage points, 4 wins / 107 ties / 2 losses. All strategies completely cover 150/156 known question/source pairs; macro gains redistribute coverage. The two ambiguous-question regressions remain visible. SHAKE256 infrastructure, canonical semantic development, exploratory model-assisted development and canonical held-out results remain separate in the [final comparison](FINAL_COMPARATIVE_BENCHMARK_REPORT.md).

Frozen shared semantics are gemini-embedding-2, 768 dimensions, compatible title-prefix formatting, retrieval_only, top-k 5 and one repetition. Both hybrids retain 20 vector / 20 lexical depth, equal weights and RRF k=60. The [protocol](FINAL_EVALUATION_PROTOCOL_v1.0.0.json), readiness compatibility receipt and approved snapshot/raw locks remain authoritative and unmodified. No parameter tuning follows from held-out outcomes.

## Production limitations and technical debt

Production activation requires a separate decision on latency, embedding-time user locks, same-user account/retrieval contention, caller-owned rollback/consumption boundaries, READ COMMITTED statement snapshots and downstream reauthorization. The regression does not establish production throughput or an atomic ranking snapshot. Below-final-k diagnostic identities are not serialized; their safety relies on runtime union validation and tests.

The corpus is small, fictional and TXT-only; canonical judgments are sparse and incompletely independently reviewed. The 2,008 model-assisted development judgments and 208-item optional adjudication queue remain pending human adjudication. Single-repetition, fixed-order snapshot timings omit network embedding, setup and generation. The embedding-model alias is mutable; stored vectors are checksum-pinned. Candidate recall/nDCG, formal fact/essential-source coverage and generated-answer quality remain undefined or unmeasured. Comprehensive human review, larger/diverse untouched data, production contention/load evaluation and future transaction integration remain debt; no significance claim is made.

## Reusable infrastructure and next phase

Phase 4 can reuse source-preserving contracts, authorization predicates, deterministic fusion/control strategies, synthetic fixture factories, isolated PostgreSQL harness, snapshot/cache integrity checks, raw locks and metric definitions where compatible. Compare future OKF with these frozen historical baselines without silently changing corpus, embeddings, security semantics or judgment denominators. Obtain a new protocol and independently reserved evaluation data when compatibility or confirmatory goals require it.

**The scored held-out set is no longer untouched. It must not be used for OKF development, feature selection or parameter optimization.** Develop using authorized development data; do not optimize against its held-out questions or outcomes. Phase 4 â€” OKF is ready for separate planning/authorization; this closure does not start implementation, authorize more held-out runs or activate Hybrid in production.

## Recoverable evidence

Logs and checkpoint: `backend/evaluation/results/phase36-final-regression-20261206/`. Final complete test output: `final-run/regression.log`, `final-run/regression.xml`, `final-run/test-results.json`. Initial failures: top-level `regression.log` and `test-results.json`; focused diagnosis: `diagnosis/` and `diagnosis-corrected/`. Preservation manifests, compilation, previous exclusions, security checks, database snapshots, Git diagnostics and `CHECKPOINT.json` make this phase recoverable. No commits, pushes, dependencies, migrations or unrelated cleanup occurred.
