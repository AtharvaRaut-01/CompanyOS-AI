# Phase 4.3C - Semantic relationship candidates v1.0.0

9 December 2026. **PASS for pooled implementation, evaluation and final verification. Dedicated embedding experiment remains pending explicit approval and operational prerequisites.** No production graph-assisted retrieval, ingestion wiring or provider calls.

## Scope and architecture

Recovered branch `feature/phase-4-okf`, HEAD `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Read the semantic baseline and Phase 4.2/4.3A/4.3B reports/checkpoints; verified prior sealed evidence before editing. All previous uncommitted work remains preserved. Existing extractor, serializer, CONTAINS/REFERENCES models, services and migrations remain unchanged.

New code: `app/services/okf_semantic.py`, `app/services/okf_semantic_store.py`, `app/models/okf_semantic.py`; additive revision `f43c03de1901` after `f43b02cd1901`. Four derived tables hold semantic runs, concept vectors, exact source-vector dependencies and non-factual candidates. A separate schema is necessary because existing structural/explicit edges encode verified relationship provenance rather than vector configuration, cosine measurement or candidate status. No additional database service, extension or Python dependency was introduced.

```mermaid
flowchart LR
    S[Current authorized source snapshots] --> P[Verified chunk-vector receipts]
    P --> V[Deduplicate, normalize and pool]
    V --> R[Atomic semantic run and canonical candidate pairs]
    R --> A[Revalidate authorized vectors]
    A --> Q[pgvector cosine ranking inside authorized pool]
    Q --> H[Non-factual retrieval hints]
```

Production vector retrieval, ingestion execution, authorization, citations and history redaction are unchanged. New modules are not imported by routes/workers and expose no public graph endpoint. No production recursive/iterative graph traversal is implemented.

## Compatible concept representations

The existing source rows record embedding model/dimensions but do not establish input format or provider revision. The new layer therefore requires a trusted explicit receipt for each used source embedding, with exact prepared-input hash, provider/model, 768 dimensions, document stage, title-prefix format, task configuration and revision identity. In the real-cache experiment revision identity is the frozen snapshot manifest hash, not a claimed immutable Gemini provider revision.

Receipts bind the current version/chunk/text/title to the original vector bytes. Stored pgvector float32-compatible checksums are used for deterministic comparisons; the snapshot's original vector checksum is separately verified before conversion. Different models, dimensions, stages, formats, revisions or prepared inputs are never mixed. All coordinates must be finite, have a nonzero finite norm and survive float32 storage. Missing/invalid inputs produce private unavailable-concept reasons, never invented vectors.

Three fixed aggregation variants are implemented:

| Method | Reproducible rule |
| --- | --- |
| single | First verified supporting chunk in deterministic source-span order |
| mean | Equal mean of selected, individually L2-normalized source vectors |
| coverage | Mean weighted by the union of verified concept-mention character coverage in each selected chunk |

Exact duplicate source content is counted once. Overlapping chunks are selected greedily in `(start, -end, chunk_id)` order; overlapping later chunks are skipped rather than pretending pooled embeddings can be decomposed into independent overlap fragments. Selected/skipped IDs, spans, content/input/vector hashes and weights are recorded. This conservatively loses some later context; it is not an overlap-unmixing algorithm. Coverage weights measure observed span coverage, not importance or calibrated confidence.

The pooled result is L2-normalized and stored as float32. Fingerprints bind concept/version, algorithm `1.0.0`, configuration, method, selected/skipped dependencies and resulting vector. Current graph/source evidence and source vector bytes are revalidated before use. Changes in embeddings, content, classification, document versions or graph publication make affected vectors ineligible until an explicit rebuild.

## Discovery algorithm and candidate meaning

PostgreSQL uses exact pgvector cosine distance `<=>`; similarity is `1-distance`. There is no ANN index or external similarity service. Inputs are bounded to at most 256 catalog documents and 1,024 valid vectors/run; search depth is 1-100 and neighbours must be 1-depth. Minimum similarity must be explicitly supplied in [-1,1]; there is no universal production threshold. Scope supports same-version document, cross-document or all candidates. Self-connections are excluded. Ties use stable concept key/UUID order.

Threshold/top-k filtering and optional reciprocal-neighbour checks operate on the selected eligible pool. Publication performs bounded searches over each valid concept; inspection uses one source search plus at most K reciprocal searches. No multi-hop expansion occurs.

`SEMANTICALLY_RELATED`, status **candidate**, means only a potentially useful evidence-discovery hint. It implies no equivalence, causation, dependency, contradiction, policy precedence or permission. The schema forbids promotion to a factual type/status. Cosine values are measurements, not factual confidence probabilities.

Storage uses **one canonical undirected UUID pair**, with `selected_ab` / `selected_ba` flags recording directional nearest-neighbour membership. Cosine is symmetric; nearest-neighbour membership need not be. Mutual filtering requires both directions. Canonical storage does not authorize traversal in either direction; user-visible direction/selection is recomputed in that user's eligible pool.

## Atomic storage and lifecycle

`publish_semantic` is an explicit active/verified administrator operation. It acquires existing user/role and sorted document/version/chunk locks, validates graph concepts/provenance and source embeddings, and creates staging vectors/dependencies/candidates inside a savepoint. Caller owns the outer commit. Publication checks expected counts and completeness, retires any previous same-scope run and publishes atomically. Identical inputs/configuration return the same complete materialization; pruned/incomplete materializations are rebuilt rather than silently returned as successful. Concurrent calls, insertion rollback and recovery are tested.

Composite FKs bind every concept vector to its graph witness/build/version, dependencies to the same version's real chunk, and both candidate endpoints to the same semantic run. Candidate pairs are unique and canonical; scores are bounded, pair types/status are fixed. Database guards validate current source graph/version eligibility, original chunk bounds/prepared input, cosine scores, scope and outgoing selection bounds. Published rows are immutable until retirement.

Expected counts certify **initial atomic publication**. Later lifecycle FK cascades prune only affected vectors/dependencies/candidates. They deliberately do not retire the entire run because a private source disappeared. Each inspected vector must still match its complete current dependency set and source graph; a missing dependency never becomes a partial pool. A raw published run is not a globally current or authorized evidence set. This distinction avoids invalidating unrelated visible results when private evidence changes.

Migration upgrades/downgrades are reversible and were tested only in disposable schemas/databases in the isolated PostgreSQL service. Source documents/chunks and prior graph tables survive semantic-only downgrade. No application database migration ran. `Base.metadata.create_all` alone does not install PostgreSQL publication/immutability guards; any future deployment requires the migration and separate authorization.

## Authorization and information flow

Global administrator-selected candidate pairs are diagnostic artifacts and are **never postfiltered into a user's top-k**. Inspection first obtains currently permitted documents using existing retrieval predicates, then locks/revalidates only that authorized source set. It excludes stale/incompatible vectors and dependencies **before pgvector ranking**, thresholding, top-k and reciprocal checks. Inaccessible concepts cannot occupy rank slots or suppress an otherwise eligible neighbour.

An engineered test makes a PRIVATE vector the global closest neighbour and a COMPANY vector the next closest. Employee inspection correctly returns the COMPANY neighbour, even though it was suppressed by the global rank. Removing private data leaves that result unchanged. Supplemental tests verify a post-publication admin-to-employee downgrade and physical deletion of a private source chunk, including lifecycle cascades, without invalidating the unrelated visible pool.

Current role/classification, active versions, deletion, complete graph/extraction/embedding state, model/dimensions, exact source/chunk data and all used vector dependencies are checked. Restricted titles, scores, counts, unavailable reasons, run diagnostics and topology are not returned through a public API. Source/target deletion, reclassification, changed embedding bytes/revision receipts, disabled users and explicit version replacement are tested. Replacement never silently supplies a new version's vector to an old run.

Future traversal must use this permission-first selection principle. Filtering globally chosen top-k afterwards is not equivalent, even when it returns zero unauthorized rows. Global run hashes/counts/selection flags should remain internal rather than become client-visible topology hints.

## Dedicated concept embedding proposal - not executed

The deterministic optional input builder uses concept title, a verified CONTAINS section path **only when available**, and merged original line contexts. It generates no summary. For the representative policy identifiers there is no verified section ancestry; the input explicitly marks hierarchy unavailable. It retains existing provider-compatible `title: ... | text: ...` formatting.

An initial optional formatter incorrectly labelled identifiers as section paths. This was corrected and tested before any provider call. Original pooled evaluation artifacts remain intact. `evaluation-compatibility.json` proves only `dedicated_input` changed in that module's AST; pooling/configuration/search/storage logic is unchanged. Corrected prepared inputs and cost plan are in `dedicated-plan-v2/`, superseding the original optional plan. Pooled metrics below refer to the unchanged pooled implementation.

| Proposed bounded job | Value |
| --- | ---: |
| Dedicated inputs / cache misses | 16 / 16 |
| Prepared characters | 73,740 |
| Approximate tokens (characters/4) | 18,435; exact count unknown |
| Planned successes / maximum outbound attempts | 16 / 18 |
| Maximum attempts per input | 4 |
| Dispatch / transport | Serial; at least 1 second apart; SDK retries disabled |
| Timeout / continuous dispatch deadline | 30 seconds / 900 seconds |
| Estimated paid-tier input cost | $0.003687 pre-tax |
| Conservative 18 x 8,192-token bound | $0.0294912 pre-tax |
| Proposed spending ceiling | $0.05 pre-tax |

Estimate uses the current listed $0.20/million text-token rate, checked on 9 December 2026. [Official Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-embedding-2). Exact tokenization, private credential/quota and endpoint availability remain operational prerequisites; no quota/token/model probe was made. Explicit approval was requested and is not inferred from elapsed time or a preselected option. **No fresh embeddings were generated.** Actual incremental requests/tokens/cost are **0 / 0 / $0**.

Fresh dedicated vectors must form a separate compatible experiment; the mutable model alias cannot establish that today's vectors share the frozen snapshot's embedding space. Cached chunk vectors are not dedicated concept embeddings. No comparative dedicated quality result is claimed.

## Dataset and identical evaluation conditions

New gold: `tests/fixtures/okf_semantic_v1.json`, authored before inspecting vector scores. It defines **16 synthetic corpus documents**, **16 primary header-policy identifier concepts**, nine undirected positive pairs (18 directed relationships) and closed-world negatives for this narrow evidence-discovery task. Twelve anchors have at least one positive. All judgments require independent human adjudication.

Cases include paraphrased access/classification policies, entitlement versus protected-leave rating limits, operational/security incident distinctions, current organization versus an explicitly unapproved restructuring proposal, physical versus document access, employee performance versus business performance, unrelated finance terminology, restricted sources, distractors and a broad support-directory hub. Relatedness means useful additional original evidence, including contradictory/negated context; it does not mean factual agreement. Shared boilerplate means this is not a clean low-lexical-overlap benchmark even where the decision clauses differ.

The frozen original synthetic corpus/schema-only manifest is used for source inventory; the actual combined question manifest is not opened by this evaluator. Exact source bytes, extraction, benchmark chunking settings and unique original chunk alignment were verified. The selected **32 chunk inputs** match the frozen Gemini document-stage cache's identity, prepared-input hash and vector checksum. Cache is read-only. No query vector or held-out record is used.

All **168 extracted concepts** on these documents receive valid pooled vectors; unavailable count is zero here. Separate unit/integration tests cover missing/invalid cases. Quality/connectivity judgments apply only to the **16 preselected representative policy-ID nodes**, not all 168 concepts. Full runs persist/validate all concepts; quality analysis restricts the candidate pool to the same 16 nodes for all variants and baselines. Full-pool precision is unknown. This representative selection is a substantial limitation, not a production ranking result.

## Configuration sensitivity and measured quality

Three pooling methods crossed with five predeclared search configurations give **15 experiments**, all using identical gold. No settings were selected by held-out data. For these representative identifiers, single/mean/coverage produce byte-identical vectors because overlapping supports collapse to one selected chunk. The table therefore applies to all three methods; controlled nonoverlapping tests independently verify mean and unequal coverage weighting.

Precision@K uses all 16 anchors and K slots (unfilled slots count zero). Returned precision divides by actual returned candidates and stays undefined when none return. Recall and MRR are macro averages over the 12 positive-bearing anchors; zero-positive anchors are excluded from those denominators. Gold relevant directed pairs total18. Similarity scores are not judged facts.

| Depth / threshold / K / mutual | P@K | Returned precision | Recall@K | MRR | Correct / returned |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 / .50 / 5 / no | .1375 | .1375 | .729167 | .725000 | 11 / 80 |
| 10 / .80 / 5 / no | .1375 | .1375 | .729167 | .725000 | 11 / 80 |
| 10 / .95 / 5 / no | .0000 | undefined | .000000 | .000000 | 0 / 0 |
| 10 / .80 / 5 / yes | .1250 | .166667 | .708333 | .708333 | 10 / 60 |
| 5 / .80 / 3 / no | .166667 | .166667 | .583333 | .666667 | 8 / 48 |

All returned primary candidates are cross-document. At permissive K5, 11/18 known directed relevant pairs are discovered (micro count); macro recall differs because relevance set sizes vary. False-positive fraction among returned candidates is **86.25%** at permissive K5 and **83.33%** for mutual K5 / plain K3. No returned fraction is defined for the empty .95 result.

Scores overlap strongly: positive pairs range **.795164-.902251**, mean **.839834**, median **.829624**; negatives range **.769092-.889173**, mean **.818392**, median **.818250**. All240 directed pair scores are retained. A single universal threshold is not justified. .80 removes no selected top-five result here, whereas .95 removes everything. Mutual filtering improves returned precision while losing coverage; smaller K improves precision but loses recall. None is promoted to a production default.

Existing CONTAINS and REFERENCES yield zero pairs among these primary identifier nodes: P@5/known-pair recall/MRR zero, returned precision undefined. Their format/relationship contracts were not designed to connect these nodes. This is measured coverage on this new dataset, not a regression or proof that deterministic relationships are inferior. Their previous synthetic tests/benchmarks remain unchanged.

| Representative topology | Unique pairs | Isolates | Components | Density | Maximum undirected degree |
| --- | ---: | ---: | ---: | ---: | ---: |
| Structural/explicit primary-node baselines | 0 | 16 | 16 | 0 | 0 |
| Permissive K5 (.50 or .80) | 50 | 0 | 1 | .416667 | 10 |
| .95 K5 | 0 | 16 | 16 | 0 | 0 |
| Mutual .80 K5 | 30 | 0 | 1 | .250000 | 5 |
| Plain .80 K3 | 32 | 0 | 1 | .266667 | 7 |

Per-anchor candidate counts and all degrees are saved. Organization becomes a degree10 hub and facilities degree9 under permissive K5. Incoming selection can make undirected degree exceed per-source K. More density is not more evidence quality.

Representative real-cached synthetic hints (dashed edges are not facts):

```mermaid
graph LR
    A[Access policy] -. "related-evidence hint, .902" .-> B[Classification]
    P[Employee performance] -. "judged negative, .869" .-> Q[Quarterly business performance]
    F[Facilities] -. "judged negative, .889" .-> S[Support directory]
```

## Failure analysis, timing and storage

Primary policy identifiers inherit broad source-chunk embeddings rather than concept-specific meaning. Many concepts share identical chunk vectors. Source boilerplate, shared vocabulary, coarse chunk context and discarded overlapping context plausibly explain the weak separation; these are hypotheses supported by the identical representations and overlapping score distributions, not causal ablation results. High-scoring negative pairs include facilities/support (.889173), employee/business performance (.869147) and budgets/expenses (.867801). Closed-world gold may itself miss useful connections and needs human review; these false-positive labels are provisional synthetic judgments.

Mean-method full168-concept construction passes measured **585.9-629.8 ms** after warmup. Three repeated16-anchor pgvector discovery passes per configuration were measured after warmup (roughly27-40 ms/pass for the displayed mean variants). One fresh committed full168-concept publication per variant measured **1.70-2.15 seconds** across all15 runs, including current evidence validation, SQL, pooling and persistence. These are single-host timings under concurrent regression, not per-query production latency or embedding API latency. Raw observations are retained; API latency is undefined because no request was made.

Four semantic relations occupy **16,343,040 bytes** including indexes/TOAST across all15 retained configurations. This is total derived-table storage, not a single-run increment or production capacity estimate; it excludes authoritative source vectors, WAL/catalogs and existing graphs. Duplicate per-configuration vector storage is intentional for this reproducibility experiment, not an optimized production layout. Full-admin canonical pair counts and unavailable records are in `variants.json`, separate from representative quality/topology measurements.

Authorized inspection returned **zero unauthorized results across48 inspections** (admin80 / employee50 / hr65 allowed results). This is security coverage on all extracted concepts, not representative quality evaluation under each role. Geometry-only security tests are explicitly separate from the real-semantic quality experiment.

## Verification, preservation and files

Final complete permitted regression after the optional formatter fix: **815 passed, 86 subtests passed, zero failures/errors/skips/exclusions**, exit0; pytest333.92 seconds (envelope334.85). All774 prior tests plus41 new cases are included. One known already-imported `anyio` assertion-rewrite warning occurred in the existing in-process harness. **161 backend Python files** passed source-only compilation; helpers also compile. No failure was excluded or treated as a pass.

The first focused run recorded33 passed/1 failed because its FK test sometimes selected the same version it intended to reject. It now selects a genuinely different version. Expanded focused coverage then passed40 tests. An initial full suite passed814 tests; review of the optional input formatter added the41st case and prompted the final815-test full rerun. Earlier outputs remain preserved. The optional formatting correction did not alter the pooled algorithm; AST compatibility proof is retained rather than silently changing the original evaluation fingerprints.

Real Alembic chain verification passed in a newly created disposable database: base -> f43c03de1901 -> f43b02cd1901 -> head -> base. The database was removed. Disposable-schema tests also verify semantic-only downgrade preserves original structural data. Supplemental physical-cascade and post-publication role-change checks passed with zero unauthorized results.

Preservation checked **1,380 original files: 1,378 unchanged**, exactly two authorized added-line changes (model registration/table inventory). The overlapping tracked preflight inventory is1,071/1,073 with those same exceptions. Removing only the new import and four table lines reproduces the original file bytes, including earlier uncommitted changes. All Phase4.2/A/B artifacts, implementations, snapshots, datasets/judgments and frozen reports/protocol remain unchanged.

The original isolated PostgreSQL18.7 / pgvector0.8.7 logical fingerprint remains `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`, with only its original public schema/database inventory. No temporary schemas/databases or owned benchmark containers remain. The original container is stopped again; application database/containers were not accessed or modified. Host Git whitespace passes; no staging, tracked deletions, commits, pushes or global settings changes.

Final guards recorded zero external connections, unauthorized database attempts or actual held-out retrieval/scoring. Exactly30 actual manifest opens occurred inside existing authorized regression tests only; zero out-of-test reads. No held-out content was printed or used for implementation/evaluation. Outside tests, actual dataset bytes were read only for SHA-256 integrity verification.

New files: semantic service/model modules above, migration `f43c03de1901_semantic_candidates.py`, tests `test_okf_semantic.py` / `test_okf_semantic_postgres.py`, gold `tests/fixtures/okf_semantic_v1.json`, this report/checkpoint and phase-owned helpers/evidence. Only existing source additions are model registration and four expected-table names in `tests/test_models.py`. Earlier uncommitted graph/schema work remains intact. No dependencies, production settings, ingestion/retrieval algorithms, datasets, relevance judgments or frozen protocol files were changed.

Artifacts: `backend/evaluation/results/phase43c-semantic-candidates-20261209-v1/`. `semantic-evaluation/` retains gold/configuration hashes, original-code fingerprints, source-cache bindings, full synthetic snapshots, variants and all pair scores. `dedicated-plan-v2/` contains current optional inputs/budget. `evaluation-compatibility.json` links the optional formatter-only change without overwriting prior evaluation evidence. Final `verification.json`, `CHECKPOINT.json` and `SHA256SUMS.txt` record tests, compatible implementation hashes, cleanup and report hashes. [Persistent checkpoint](PHASE_4_3C_CHECKPOINT.md).

Root-relative execution uses `backend/.venv/Scripts/python.exe` with phase-owned `prepare.py`, `freeze_migration.py`, `run_tests.py --focused --output=focused-01`, `run_tests.py --focused --output=focused-02`, `run_tests.py --output=regression-final`, `evaluate_semantic.py`, `migration_roundtrip.py`, `refine_dedicated_plan.py`, `run_tests.py --output=regression-final-02`, `supplemental_security.py`, `verify.py`, `seal.py`. Commands contain no credentials. Old evidence and failed attempts are retained, not overwritten.

Frozen protocol remains `5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d`; development snapshot manifest/SQLite remain `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448` / `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`. All prior deterministic/semantic benchmarks and held-out artifacts remain protected. No RAG benchmark was rerun or tuned. Actual held-out record deserialization remains restricted to existing authorized regression tests; outside those tests only raw-byte integrity hashing is permitted.

## Remaining limitations and Phase 4.4 recommendation

Pooled hints have poor precision on small, subjective, independently unreviewed gold. Full-concept retrieval quality and generated-answer correctness/faithfulness are unknown. Dedicated concept embeddings remain unexecuted and may not outperform pooling. Mutable model aliases and absent native source-row formatting/revision metadata require trusted receipts and immutable snapshots. Greedy overlap suppression can discard useful context; weighted coverage is not semantic attention.

Exact search is bounded but full evidence materialization/locking and per-configuration vector copies are expensive. No ANN performance, large-corpus scale, production lock budget, retention policy or automatic rebuild/retry scheduling is claimed. Database publication guards do not replace source authorization and per-vector freshness checks. No hint may become a standalone citation or factual assertion.

Phase4.4 should define permission-first seeds and expansion pools, enforce actual per-hop and total expansion limits, revalidate every original chunk/evidence dependency, and distinguish factual edges from candidate hints in ranking and trace output. Use the previously proposed seed5/depth1 (experimental2)/neighbours10/expanded30/final original chunks5 only as unoptimized experiment bounds. Do not serve global candidate lists and filter them afterwards. Do not traverse restricted intermediates or expose global corpus/run metadata. Return original authorized chunks, not similarity claims as evidence.

Use new independently reviewed development tasks for precision/ranking/context-efficiency tests. Preserve frozen baselines; the already-scored held-out questions/outcomes must not guide OKF development or threshold selection. Phase4.4 is not started. No automatic commits or pushes.
