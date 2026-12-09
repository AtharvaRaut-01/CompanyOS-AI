# Phase 4.3C checkpoint

9 December 2026. Recovered `feature/phase-4-okf` at `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`; all earlier uncommitted work preserved. Read prior reports/contracts. No held-out record access except existing authorized regression tests; no live provider calls authorized.

Design: additive semantic runs, reproducible pooled concept vectors and directional `SEMANTICALLY_RELATED` nearest-neighbour hints, separated from factual CONTAINS/REFERENCES. PostgreSQL exact cosine search with explicit finite bounds/threshold/config, stable tie order, optional mutual filtering. Admin publication; user inspection reranks within a CURRENT AUTHORIZED vector set before top-k, never filters a global top-k afterward. Private concepts must not suppress accessible neighbours.

Vector baseline: compatible current source-chunk vectors only, normalize each input and pooled result; single/mean/coverage weighting variants. Deduplicate exact content and deterministically suppress overlapping chunks; preserve selected/skipped dependencies and provenance, model/config/revision hashes. Missing/invalid inputs reported, never fabricated. Existing DB fields do not encode embedding format/revision, so explicit verified input receipts are required.

Dedicated concept inputs may combine title, verified hierarchy and original text only, with existing document formatting. No live calls without a concrete request/token/cost bound and explicit approval. Complete pooled work if approval unavailable.

Next: preserve hashes/start isolated test DB; implement pooling, additive schema, pgvector candidate storage/inspection, tests; author synthetic gold over compatible cached source documents plus controlled vector-only tests. Evaluate sensitivity without held-out data. Full regression, reversible migration, cleanup/integrity and final report/seal. Stop before Phase 4.4.

## Pooling/schema verified milestone

- Added pure pooling/config/dedicated-input module, four semantic ORM tables, explicit admin publication and permission-first SQL inspection, additive reversible revision `f43c03de1901` after `f43b02cd1901`. Original A/B graph modules and migrations untouched.
- Canonical undirected stored pairs with directional selection flags avoid duplicated similarity values. Status constrained to candidate, relationship SEMANTICALLY_RELATED. User inspection does not postfilter global pairs: recompute bounded nearest neighbours among CURRENT authorized/provenance-valid vectors before top-k and mutual tests.
- Source vector receipts pin exact input/model/format/revision and float32-compatible hashes. Per-chunk normalization, nonoverlapping/deduplicated support, single/mean/coverage variants and final L2 normalization. Invalid/missing concepts remain private unavailable records.
- Publication complete at transaction boundary. Later FK cascades prune only affected vectors/dependencies/candidates rather than invalidating all users because a private source changed. Per-vector dependency checks suppress stale records. Original graph builds must remain complete/current. Rebuild checks materialization completeness before idempotent return.
- Focused attempt01: 33 passed / 1 failed (test chose an arbitrary dependency whose version could equal the proposed "other" version). Corrected test selects a genuinely different version. Added weighted-coverage and target lifecycle/version cases. Focused02: **40 passed**, exit0, zero prohibited events.
- Authored `tests/fixtures/okf_semantic_v1.json` BEFORE inspecting vector scores: 16 cached synthetic policy documents, primary-header-policy-ID representatives, nine positive undirected pairs, closed-world negatives and explicit limitations; full concept coverage also measured. Gold needs independent human review.

Next: run full suite (expected814 tests), evaluate cached real semantic vectors with frozen configurations/labels, prepare dedicated cost estimate and request approval before any provider call, run full disposable DB migration chain, verify preservation/cleanup/compile, then report/seal. No production traversal.

## Cached semantic evaluation milestone

- `semantic-evaluation/` complete: 16 synthetic cached corpus documents, 32 source-cache hits with identity/input/vector checksums, **168/168 concepts valid**. All15 declared pooling/search configurations executed. No new embeddings or model calls.
- Primary-concept quality population:16 preselected header policy IDs;18 directed positive pairs,12 anchors with positives. At threshold.5 or.8 /k5: P@5 .1375, recall .729167, MRR .725,11 correct/80 returned. Mutual.8/k5: P@5 .125 (returned precision .166667), recall .708333; threshold.95 produces no candidates. k3/.8: P@3 .166667, recall .583333. No threshold selected for production.
- Scores overlap: gold positives .795164-.902251 (mean .839834), negatives .769092-.889173 (mean .818392). Primary single/mean/coverage vectors byte-identical because overlapping source support is deduplicated to one chunk. Full-concept specificity is weak; no RAG/answer-quality claim. Source-format baselines yield no primary CONTAINS/REFERENCES edges under existing conservative detectors.
- Auth inspection: **0 unauthorized results/48 inspections**. Stored global pairs never serve as a postfiltered user top-k. Complete actual user ranking/provenance checks run first.
- Real migration chain passed in disposable DB; removed afterward. First full suite **814 passed +86 subtests**, zero skips/failures. Source code review then found optional dedicated-input formatter labelled non-section identifiers as section paths; fixed to `unavailable` and added a regression case. Pooled algorithm unchanged.
- `evaluation-compatibility.json` proves only `dedicated_input` AST changed against saved pre-correction code; original evaluation remains intact. `dedicated-plan-v2/` contains corrected optional inputs. Final suite rerunning as `regression-final-02/` (expected815 tests); do not launch another copy.
- Dedicated16 embeddings all missing. Approx18.4k tokens, ~$0.0037 estimate; max18 attempts/four per input/serial1s/30s timeout/900s deadline; conservative $0.0295, proposed $0.05 pre-tax ceiling. Explicit approval requested asynchronously; NO approval inferred, no credential/quota/endpoint probe or provider call made. Dedicated experiment pending.

Next: collect final regression; verify preserved hashes with only model registration/table inventory changes; source-only compile161; restore isolated DB/container; write final report including poor precision, representative/full-graph population distinction and pending dedicated experiment; final whitespace/hash seal. Stop before Phase4.4.

## Final verification milestone

- Final complete suite **815 passed, 86 subtests passed**, zero failures/errors/skips/exclusions, exit0; pytest333.92s/envelope334.85s. Earlier814-pass suite retained. No runtime changes after this final suite.
- Source-only compilation **161 backend files**, helpers also compile. Supplemental role-downgrade/physical-private-chunk-cascade checks passed.
- Integrity **1,378/1,380 unchanged**: exactly model registration and four expected-table additions. Original bytes reconstructed after removing only these additions. Tracked preflight1,071/1,073, same exceptions. All earlier benchmarks/code/snapshots/judgments/checkpoints unchanged.
- Zero prohibited network/DB/held-out execution/scoring;30 actual manifest opens only inside existing authorized tests. No held-out development/inspection.
- Isolated DB logical state unchanged; no temporary schemas/databases/owned benchmark containers. Original container restored stopped; application DB untouched. Git whitespace passes, no staging/deletions/commits/pushes.
- Dedicated corrected plan: **16 missing inputs,73,740 characters,approx18,435 tokens,$0.003687 estimate,$0.0294912 conservative bound,$0.05 proposed ceiling,max18 attempts**. Approval remains pending; no fresh calls/probes. Dedicated results undefined, not substituted with cached source vectors.
- Versioned report written at `docs/rag-benchmark/PHASE_4_3C_IMPLEMENTATION_v1.0.0.md`, pooled PASS / dedicated pending. Low precision and gold/population limits explicitly documented. No production threshold chosen.

## Completion boundary

Run phase-owned `seal.py` to check new-source/documentation whitespace, report/result consistency, optional-formatter compatibility and hashes, then record `CHECKPOINT.json` / `SHA256SUMS.txt`. A failed seal is a blocker. After PASS, report pooled completion and pending dedicated approval; stop before Phase4.4. Do not regenerate cache, change gold, rerun retrieval benchmarks, commit or push.
