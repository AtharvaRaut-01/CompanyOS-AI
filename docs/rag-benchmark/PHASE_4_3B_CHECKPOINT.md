# Phase 4.3B checkpoint

9 December 2026. Recovered `feature/phase-4-okf` at `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Three tracked Phase 4.3A modifications and its untracked source/tests/evidence remain valid and preserved. Read Phase 4.2/4.3A reports and sealed checkpoint. No subagents, provider calls or held-out record inspection.

Current status: implementation, final regression, evaluation, preservation and cleanup PASS. Final evidence seal is the last step below.

Design milestone: existing structural edges require identical build/version, so cross-document references need a separate reversible extension, not weaker CONTAINS constraints. New reference batches, edges with independent endpoint scope FKs and reference spans, and private unresolved records. Only REFERENCES; no semantic/factual inference. Publication is atomic and immutable, scoped to an exact complete eligible catalog. Admin-only discovery; actual current predicates and evidence revalidation for both endpoints at inspection. Lock documents in canonical order for multi-document writes. Cyclic REFERENCES allowed.

Conservative forms: explicit UUID, internal document Markdown link, explicit cue plus exact named/quoted title, optional section identifier/heading. Incidental, ambiguous, missing, historical/incompatible and unsupported references remain private issues. No URL/path fetching. Document-level targets require a unique existing concept matching the document title; no arbitrary root fallback. Source concept must be a unique preceding section.

Next: preflight/protected hash capture; implement pure detector/resolver, additive schema/migration, persistence/inspection, synthetic gold/tests/evaluation. Run full isolated regression and disposable DB migration chain, restore DB/container, seal report/hashes. Stop before Phase 4.3C.

## Implementation milestone

- Added pure detector/resolver, independent reference batch/edge/private-issue models, reversible additive migration `f43b02cd1901` after `f43a019dc901`, admin-only complete-catalog publication and authorized bound-endpoint inspection. Existing CONTAINS schema/builder/store and extractor/serializer remain unchanged.
- Multiple reference occurrences for the same directed concept pair use one published edge (earliest supported span); additional support remains a private redundant issue. Endpoint witness FKs bind source and target builds/versions separately. Cyclic REFERENCES are allowed; self-concept references stay unresolved.
- Important security decision: inspection revalidates the original published binding against current authorized endpoints, not current hidden catalog cardinality. Unrelated private catalog additions must not alter visible results. Complete catalog is required only for admin discovery; rediscovery is explicit and never silently rebinds old edges.
- First focused run: 42 passed, 1 failed (43 collected), no prohibited events. The general title rule shadowed `Refer to Section 3 of ...`; moved the more specific grammar first. Gold fixture saved before quality scoring; no score-driven tuning.
- Added new imports/table expectations only to existing `models/__init__.py` and `tests/test_models.py`. Preserved earlier LF additions in byte-preserved CRLF tracked files; no global configuration or historical artifact normalization.

Next: add deeper lifecycle/publication tests, run the full guarded suite in new output directories; evaluate the frozen 23-case synthetic fixture with explicit denominators and actual metrics; run real disposable DB migration chain; verify old hashes/cleanup and write/seal final report.

## Test/evaluation execution milestone

- Corrected focused suite: **47 passed**, exit 0; source/target version replacement, unresolved retry, immutable/incomplete publication, chunk cascades and hidden-catalog noninterference included. Three additional precedence/restricted-source cases are in the full suite (expected **774** total = 724 existing + 50 new).
- Full suite running in `regression-final/`; do not launch another copy or change runtime code during it. External calls, application DB, new-test manifest reads and actual held-out retrieval/scoring remain blocked.
- Real Alembic chain passed: base -> `f43b02cd1901` -> `f43a019dc901` -> head -> base in a newly created disposable DB; reference-only downgrade preserves structural schema. Disposable DB removed. See migration receipt/log.
- Synthetic gold fixture frozen at `tests/fixtures/okf_references_v1.json`: 23 source cases and five targets, including deliberate unsupported wording. Evaluation protocol pins hashes/denominators before scoring. First helper attempt failed only on `dict(SQLAlchemyResult)` materialization after successful persistence/security assertions; schema cleaned. Corrected `.all()` and reran in `reference-evaluation-02/` without rule/gold changes.

Next: collect actual evaluation metrics and full regression outcome, verify preservation except model registration/table inventory, restore isolated DB/container, compile, check Git whitespace, write final report/checkpoint and seal. Stop before Phase 4.3C.

## Quality evaluation milestone

- Authoritative `reference-evaluation-02/`: 28 synthetic documents (23 source cases + five targets), 19 gold reference occurrences, 10 gold unique relationship pairs. No rule/gold tuning after scoring.
- Detection **17 TP / 0 FP / 2 FN**: precision 100%, recall 89.4737%, F1 94.4444%. Resolution correct 17/19 across all gold occurrences; conditional recognized accuracy 17/17.
- End-to-end **9 TP / 0 FP / 1 FN**: precision 100%, recall 90%, F1 94.7368%. Nine published relationships, eight cross-document and one within-document. All nine grounded. Missed relationship is the unsupported `Follow Payroll Policy...` wording; plural `Payroll Policies` also misses detection. Preserve these errors.
- Private issues: unresolved 4, ambiguous 2, redundant support 1, incidental 2, unsupported 3, historical 1. No issue rows returned by inspection. Unauthorized events **0/69**; allowed results employee 1 / hr 8 / admin 9.
- Weak components including isolates: 30 -> 22, on 32 nodes / two unchanged structural edges. Pure discovery mean 0.285 / p50 0.282 / p95 0.581 ms (69 measurements). Fresh catalog-validated committed persistence mean 281.780 / p50 278.359 / p95 323.000 ms (23). Single-host synthetic timings while regression runs, not retrieval metrics.
- Gold is agent-authored and requires independent adjudication. No real-world relationship accuracy, retrieval improvement or generated-answer claim.

Next: finish full regression; verify original file hashes with exactly two new existing-file changes, source-only compile (expected155), verify DB state/container restoration and whitespace, then finalize report and hash seal. Full suite still running; do not start another copy.

## Final verification milestone

- Full permitted regression **774 passed, 86 subtests passed; zero failures/errors/skips/exclusions**, exit 0. Pytest 316.56 seconds, envelope approximately317.37. One known anyio assertion-rewrite warning only. All 724 previous tests included, plus 50 reference cases.
- Source-only compilation **155 backend Python files**, exit 0; phase-owned helpers also compile.
- Hash preservation: **1,325/1,327 original hashes unchanged**; exactly two expected additions (reference model import and three table-inventory lines). Removing those additions reproduces exact original bytes. Overlapping tracked preflight **1,071/1,073**, same exceptions. Phase 4.2/4.3A modules, migration, snapshots, benchmarks, datasets/judgments and prior reports/checkpoints unchanged.
- Guards: zero external connections, unauthorized DB attempts or actual held-out execution/scoring; exactly 30 canonical manifest opens inside existing authorized tests only. No content printed or used for implementation.
- Dedicated test DB logical fingerprint unchanged; only original public schema and database inventory remain. Zero disposable schemas/databases/owned benchmark containers. Original test container restored stopped; application DB untouched.
- Git whitespace passes. Current tracked changes from HEAD remain the two earlier model files and model test file; only `models/__init__.py` and `tests/test_models.py` changed further in this phase. No stages, deletions, commits, pushes or global Git changes.
- Final report written: `docs/rag-benchmark/PHASE_4_3B_IMPLEMENTATION_v1.0.0.md`. All prior failures and conservative misses retained and explained.

## Completion and recovery boundary

Run the phase-owned `seal.py` to verify documentation/source whitespace, report-result consistency and frozen hashes, and create `CHECKPOINT.json` / `SHA256SUMS.txt`. A failed seal is a blocker. After a successful seal, no further file changes are needed: report Phase 4.3B PASS and stop.

Limitations: narrow explicit grammar, private abstentions, exact chunk support, admin complete catalog capped256, whole-catalog lock/validation costs, no automatic retry/retention, no production graph API/traversal. Gold requires independent human review. No semantic edges, new embeddings or provider calls. Phase 4.3C is not started; it requires separate scope/authorization. No commits or pushes.

Final seal note: first attempt found a whitespace-only blank line in the new `verify.py` helper. Removed it, asserted unchanged Python AST, and repeated sealing. No runtime or quality change. A PASS receipt/hash manifest is required before the final completion response.
