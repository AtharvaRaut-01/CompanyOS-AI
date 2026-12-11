# Phase 4.3C.1 — Dedicated Concept Embedding Experiment v1.0.0

11 December 2026. **PASS: one bounded generation and the controlled comparison completed.** The hypothesis of improved overall candidate quality was not supported on this fixture. Recommend **Option C: semantic candidates remain experimental and disabled by default**; use verified CONTAINS/REFERENCES first in a separately authorized Phase 4.4. Production chat remains on vector retrieval. No Phase 4.4, commit, push, migration or production activation occurred.

## Architecture and source-grounded inputs

Branch `feature/phase-4-okf`, HEAD/recovery tag `9942981d8e8be8f0e4566b114916a8b2eb2c9a06` / `phase-4.3c-pooled-complete` are unchanged. Existing baseline, extraction, graph/reference and pooled artifacts were preserved.

`okf_dedicated.py` implements typed prepared inputs/specifications/receipts and independently versioned dedicated vectors. Version **2.0.0** selects exact mention sentences plus the preceding original decision sentence, merges overlapping intervals and deduplicates identical passages. Verified unambiguous section ancestry and an original-source document title are retained where available. Duplicate/unsupported hierarchy is unavailable; no fabricated summaries, facts, source IDs, ACL or runtime timestamps are added to embedding text. Original wording, negation and Unicode offsets are preserved. All non-whitespace passages require original chunk coverage. Oversized/unverifiable inputs fail closed, not silently clip.

All **168 concepts on 16 synthetic development documents** prepared successfully: 168 unique inputs, 61,127 characters/UTF-8 bytes, maximum 1,277 bytes. The conservative local bound is 4,096 UTF-8 bytes; it is not an exact tokenizer. The shared SDK type exposes `auto_truncate`, but its Developer API serializer rejects that option. This was caught and corrected with real SDK + mocked HTTP before any live request. No unsupported option was sent. The original input text remained unchanged. See `prepared-inputs-v2.json` and three `representative-inputs.json` examples, with source-span and provenance hashes.

`okf_dedicated_cache.py` reuses the persistent embedding cache in a separate namespace, rejecting historical caches before any write. Identity includes input hash, provider/model/cohort, 768 dimensions, representation version, task/format, local size policy and relevant API parameters. Checksums, finite/nonzero vectors, prepared identity and source provenance are validated. Receipts bind the complete configuration hash. Partial results and attempts persist; unknown outcomes stop rather than silently repeat expenditure. Current-source receipts invalidate stale graph vectors when concept/source/version/configuration changes, while verified identical content may reuse cache data.

The semantic store has one explicit dedicated materialization/specification branch. Existing JSON run/dependency metadata and version/chunk FKs suffice; **no migration** was added. Original pooling, pgvector ranking, thresholding, canonical pairs/directional flags and permission-first inspection are retained. Source chunk vectors are freshness witnesses, never substitutes for dedicated vectors or mixed into their cosine space. No ingestion hook, production retrieval change or public graph endpoint was added.

## Provider compatibility and actual authorized execution

The [official embedding documentation](https://ai.google.dev/gemini-api/docs/embeddings) lists `gemini-embedding-2`, an 8,192-token window, task instructions in text rather than a supported `task_type` field, and normalization for reduced dimensions. The experiment keeps the historical document structure `title: ... | text: ...`, no task parameter, 768 dimensions. One text is sent per request: a list can aggregate into one embedding on this model. The frozen RAG query formatting was not changed. SDK version: 2.34.0; Developer API `v1beta`, explicit `vertexai=False`, official endpoint, no environment proxy routing, 30-second timeout and one SDK attempt. A mutable model alias does not prove an identical vendor revision to the historical pooled snapshot; comparisons use separate compatible spaces and are not causal attribution to representation alone.

The user explicitly approved final plan **`64417401ea233c355dd600cf5228f7179c10d25b906c423486c632128f26fb92`** on the existing free-tier project. The immutable plan/17-file execution contract were not modified. An execution-only, separately recorded quota overlay implements the user's daily-quota stop, structured RPM/TPM handling, Retry-After/RetryInfo, endpoint/input allowlist, process lock and actual HTTP ledger. Unknown quotas stop conservatively. Rolling UTF-8-byte-plus32 pacing units are a conservative proxy, **not measured TPM**. No other local embedding/ingestion/server worker was found; no concurrent embedding workload was launched. Historical peaks were explicitly not treated as current quota consumption.

| Authorization and accounting | Actual / limit |
| --- | --- |
| Unique embeddings / successes | 168 / 168 |
| HTTP attempts / maximum | 168 / 185; 17 unused |
| Failures / retries / quota errors | 0 / 0 / 0 |
| Attempts per input | 1; maximum4 |
| Minimum observed HTTP-start gap | 1.001757s; minimum1s |
| Elapsed generation | 180.282s; maximum900s |
| Observed local peak RPM | 60; reported project limit100 |
| Peak local pacing units/60s | 25,749; not actual tokenizer TPM |
| Reported project limits | 30,000TPM / 1,000RPD; current shared consumption unprobed |
| Historical RPM / TPM / RPD peaks | 59 / 30,330 / 200; not current consumption |
| Availability | First actual embedding succeeded; zero separate probes |
| Generation cold-cache hit rate | 0/168; comparison reused168/168 without calls |
| Historical source cache | 32/32 verified hits; unchanged120-input snapshot |

No billing was enabled, account upgraded, project created or API key rotated. **Expected incremental cost is $0 under the user-reported free tier; actual billing data is unavailable.** The [listed paid text rate](https://ai.google.dev/gemini-api/docs/pricing#gemini-embedding-2) was $0.20/million tokens. The offline estimate remains15,281.75 tokens / $0.00305635, not actual usage/billing. The SDK did not expose reliable token usage; report unavailable, not zero. The previously approved paid-rate worst-case185 x8,192-token bound was$0.303104, ceiling$0.31 pre-tax. No optional representation variant or additional provider requests were made.

HTTP latency (transport only, excluding preparation/pacing/cache writes): mean710.37ms, P50590.21ms, P951406.04ms, linear-interpolated percentiles. Full generation includes those other costs and is not production throughput. Dedicated SQLite is **2,973,696 bytes**, all 168 vector/identity checksums pass, all vectors finite/nonzero/768-D, SQLite integrity `ok`. Cache SHA-256: `9af6aac39ac2f83d710050455874d3aaccffca9b29df75398c977c4f568ed058`. Generation receipt SHA-256: `7e6e098b186505e7f18249613d2ee2c65bca915f3cf1c28c5a0030553b630540`. Durable journal and HTTP counts agree exactly. Requests were never restarted as a new job.

## Frozen comparison methodology and denominators

The same16 preselected primary policy-ID representatives, nine synthetic positive undirected pairs/18 directed relations and12 positive-bearing anchors were used. All 168 concepts receive vectors and are persisted/validated, but the other152 have no invented relevance labels. All gold remains implementation-authored, closed-world and pending independent human review. Similarity means potentially useful additional evidence, not factual equivalence, causation, dependency, contradiction, precedence or authorization.

All15 pooled runs (single/mean/coverage x five original search configurations) reproduced with identical run IDs, rankings, quality/topology and cosine tolerance1e-6. Dedicated vectors have no pooling choice: execute the same five search configurations once, then compare against each pooled method. No threshold, input format, gold, tie-breaker, role condition or discovery algorithm was tuned after seeing results. No optional third representation or fresh source/query embedding was generated.

Precision@K uses16 anchors andK slots; empty slots count zero. Recall/MRR are macro over12 positive-bearing anchors; four zero-positive anchors are excluded only there. Returned precision divides by actual returned directions and is undefined when none return. Micro recall divides directed hits by18; micro F1 is `2TP/(returned+18)`. P/R@1/3/5 are prefixes of the frozen ranked list; K3 has two empty P@5 slots. Global-admin quality and16-node topology are distinct from user-specific authorized inspection and full168-node storage/coverage.

Pooled primary rankings are identical across the three pooling methods. All exact metric/difference records for the90 method/configuration/budget/K comparisons are in `controlled-comparison.json`.

### Pooled results

| Depth / threshold / K / mutual | P@1 | P@3 | P@5 | R@1 | R@3 | R@5 | MRR of returned list |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 / 0.50 / 5 / no | 0.500000 | 0.166667 | 0.137500 | 0.583333 | 0.583333 | 0.729167 | 0.725000 |
| 10 / 0.80 / 5 / no | 0.500000 | 0.166667 | 0.137500 | 0.583333 | 0.583333 | 0.729167 | 0.725000 |
| 10 / 0.95 / 5 / no | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| 10 / 0.80 / 5 / yes | 0.500000 | 0.166667 | 0.125000 | 0.583333 | 0.583333 | 0.708333 | 0.708333 |
| 5 / 0.80 / 3 / no | 0.500000 | 0.166667 | 0.100000 | 0.583333 | 0.583333 | 0.583333 | 0.666667 |

### Dedicated results

| Depth / threshold / K / mutual | P@1 | P@3 | P@5 | R@1 | R@3 | R@5 | MRR of returned list |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 / 0.50 / 5 / no | 0.437500 | 0.187500 | 0.125000 | 0.541667 | 0.625000 | 0.708333 | 0.687500 |
| 10 / 0.80 / 5 / no | 0.437500 | 0.166667 | 0.100000 | 0.541667 | 0.583333 | 0.583333 | 0.625000 |
| 10 / 0.95 / 5 / no | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| 10 / 0.80 / 5 / yes | 0.437500 | 0.166667 | 0.100000 | 0.541667 | 0.583333 | 0.583333 | 0.625000 |
| 5 / 0.80 / 3 / no | 0.437500 | 0.166667 | 0.100000 | 0.541667 | 0.583333 | 0.583333 | 0.625000 |

### Matched-K permissive comparison (depth10 / threshold.5 / K5)

| Metric | Pooled | Dedicated | Absolute change | Relative change |
| --- | ---: | ---: | ---: | ---: |
| P@5 | 0.137500 | 0.125000 | -1.2500 pp | -9.0909% |
| Macro R@5 | 0.729167 | 0.708333 | -2.0833 pp | -2.8571% |
| MRR | 0.725000 | 0.687500 | -0.037500 | -5.1724% |
| Known directed cross-document coverage | 0.611111 | 0.555556 | -5.5556 pp | -9.0909% |
| Micro F1 | 0.224490 | 0.204082 | -0.020408 | -9.0909% |

Both return80 directions, so poorer P@5 is not explained by producing fewer candidates: hits decrease11 ->10, negatives69 ->70, false-positive fraction86.25% ->87.50%. There are localized gains: leave/performance improves from rank4 to1 in both directions. Architecture->API worsens1->2, incident->security response1->2, reverse security response->incident1->4, and support->architecture drops from rank5 outside K5. These changes explain the aggregate MRR loss. No significance claim is supported.

### Matched canonical-pair budgets

Within each matched configuration set `B=min(pooled pairs,dedicated pairs)`, rank canonical pairs by score then stable source/target identity, and retain original direction/order. This is an admin-only comparison, not a production filtering policy. Matching undirected pairs does not imply matching direction counts; both are recorded.

| Configuration | Common pair budget | Pooled / dedicated returned precision | Pooled / dedicated macro recall | Pooled / dedicated MRR |
| --- | ---: | ---: | ---: | ---: |
| 10 / 0.50 / 5 / no | 49 | 0.139241 / 0.125000 | 0.729167 / 0.708333 | 0.725000 / 0.687500 |
| 10 / 0.80 / 5 / no | 16 | 0.250000 / 0.250000 | 0.583333 / 0.583333 | 0.666667 / 0.625000 |
| 10 / 0.95 / 5 / no | 0 | undefined / undefined | 0.000000 / 0.000000 | 0.000000 / 0.000000 |
| 10 / 0.80 / 5 / yes | 16 | 0.250000 / 0.250000 | 0.583333 / 0.583333 | 0.666667 / 0.625000 |
| 5 / 0.80 / 3 / no | 16 | 0.258065 / 0.258065 | 0.583333 / 0.583333 | 0.666667 / 0.625000 |

At fixed threshold.8/K5, returned precision appears to improve .1375 ->.25, but candidates fall80 ->32 and macro recall .729167 ->.583333. At a common16-pair budget **both have32 directions, .25 returned precision and .583333 recall**; dedicated MRR remains lower (.625 vs .666667). Thus the apparent precision gain is explained by pruning/score calibration rather than evidence of better ranking. The K3 matched-budget comparison similarly equalizes returned precision/recall while dedicated MRR is lower. Empty .95 cases keep returned precision undefined. No universal threshold is recommended.

## Representation specificity, score separation and failure analysis

| Full 168-concept property | Pooled | Dedicated |
| --- | ---: | ---: |
| Exact unique normalized vectors | 32 | 168 |
| Redundant exact vectors | 136 | 0 |
| Exact duplicate pairs | 528 | 0 |
| Additional nonexact near-duplicate pairs | 0 | 0 |

Exact normalized float32 tuple equality is separate from near equality (cosine >=1-1e-6). All 168 pooled concepts share selected chunks; concepts per chunk range2-12, mean5.25. However, the16 judged representatives share no selected chunk with each other, so same-chunk ties cannot directly explain their cross-document errors. Dedicated specificity resolves duplicates without establishing better relevance.

Pooled positive/negative cosine means are .839834/.818392; dedicated .795585/.764957. Dedicated positive range .733119-.894637 still overlaps negatives .718709-.853771. Fixed .01-bin overlap decreases .573574 ->.228228, but descriptive positive-negative pair-order separation **worsens .669670 ->.610611**. Histogram overlap and mean gaps are not substitutes for anchor-conditioned ranking, especially with only nine distinct positive pairs and mirrored directions.

| Synthetic pair | Authored relatedness | Pooled / dedicated cosine |
| --- | --- | ---: |
| access / classification | positive | 0.902251 / 0.894637 |
| organization / restructuring | positive | 0.866819 / 0.839854 |
| performance / quarterly | negative | 0.869147 / 0.771586 |
| facilities / support | negative | 0.889173 / 0.845756 |
| expenses / budgets | negative | 0.867801 / 0.808111 |

Employee/business performance similarity drops, while facilities/support and finance-policy negatives remain strong. The broad support directory still misses relevant evidence: dedicated misses8/18 directed positives rather than7/18, losing its architecture relation. Context narrowing, boilerplate, broad concepts, representation choice, incomplete gold and possible mutable-model revision drift are hypotheses, not isolated causes. The fixture is not a clean low-lexical-overlap benchmark. Current organization and the unapproved restructuring proposal remain near and relevant under the evidence-discovery gold; this does not establish approval or factual equivalence. No factual negation/contradiction or generated-answer accuracy was measured.

```mermaid
graph LR
  A[Access policy] -. "dedicated hint .895; authored positive" .-> B[Classification]
  C[Facilities] -. "dedicated hint .846; authored negative" .-> D[Support directory]
  E[Employee performance] -. "dedicated hint .772; authored negative" .-> F[Quarterly business performance]
```

## Graph characteristics, latency and storage

| Representation / configuration | Directions | Unique pairs | Isolates | Components | Density | Avg / max undirected degree |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pooled: 10 / 0.50 / 5 / no | 80 | 50 | 0 | 1 | 0.416667 | 6.250 / 10 |
| Pooled: 10 / 0.80 / 5 / no | 80 | 50 | 0 | 1 | 0.416667 | 6.250 / 10 |
| Pooled: 10 / 0.95 / 5 / no | 0 | 0 | 16 | 16 | 0.000000 | 0.000 / 0 |
| Pooled: 10 / 0.80 / 5 / yes | 60 | 30 | 0 | 1 | 0.250000 | 3.750 / 5 |
| Pooled: 5 / 0.80 / 3 / no | 48 | 32 | 0 | 1 | 0.266667 | 4.000 / 7 |
| Dedicated: 10 / 0.50 / 5 / no | 80 | 49 | 0 | 1 | 0.408333 | 6.125 / 9 |
| Dedicated: 10 / 0.80 / 5 / no | 32 | 16 | 0 | 3 | 0.133333 | 2.000 / 4 |
| Dedicated: 10 / 0.95 / 5 / no | 0 | 0 | 16 | 16 | 0.000000 | 0.000 / 0 |
| Dedicated: 10 / 0.80 / 5 / yes | 32 | 16 | 0 | 3 | 0.133333 | 2.000 / 4 |
| Dedicated: 5 / 0.80 / 3 / no | 31 | 16 | 0 | 3 | 0.133333 | 2.000 / 4 |

These are16-node representative topologies, not full-pool relevance results. Degree can exceed per-origin K because incoming directions count. Permissive max degree falls10 ->9, a modest change, while poor candidate precision remains. Threshold.8 produces three components and fewer hints; connectivity reduction is not automatically evidence quality. Full-pool pairs for the five dedicated runs are572,474,4,258,298, with168/168 vectors each; the .95 full pool still has4 pairs despite an empty representative graph. Full-pool precision/recall and graph-assisted RAG/faithfulness remain unknown.

Dedicated preparation takes302.85-312.14ms/168-input warm pass (measured during regression). Pooled mean construction523.45-560.16ms versus dedicated construction646.61-668.18ms; full publication1,609.11-1,796.29ms versus1,762.18-1,929.83ms. Candidate discovery timings and raw repetitions are retained in each variants file (three warm repetitions after warmup). These are single-host measurements, not controlled production load or statistically established latency differences.

Dedicated five-run semantic-table storage is6,643,712 bytes versus16,343,040 for15 pooled runs. Totals have different run counts and include indexes/TOAST and duplicated per-run vectors; do not interpret the smaller dedicated total as a per-run storage saving. Dedicated generation adds168 requests, about180s at this policy, and a2.97MB cache where pooling reused32 cached source vectors at zero new API calls. Provider cost alone is not the operational trade-off.

## Security, regression and preservation

Source and target authorization, required dependencies, current versions, deletion, complete builds and source/dedicated vector identity are revalidated **before ranking or exposure**. Inspection never postfilters global top-K; inaccessible concepts cannot suppress accessible candidates. No restricted title, score, neighbour count, topology or existence is exposed through a public endpoint. Semantic hints remain non-factual, with no authorization inheritance or promotion to REFERENCES. Existing production RBAC, provenance/citations, history redaction and default vector behavior remain unchanged.

Both actual pooled and dedicated synthetic experiments recorded **0 unauthorized results across48 inspections each**. New and existing tests cover COMPANY/HR_ONLY/PRIVATE, roles/revocation/reclassification, source/target lifecycle, inactive versions, changed/missing vectors and provenance, atomic rollback/idempotency/concurrency, cache integrity/isolation/recovery, deadlines/retry caps, daily/unknown quota stop and RPM/TPM retry handling. Exact HTTP starts, content hashes and status/latency are durable; error bodies, keys, project identifiers and source text are not logged. Separate quota tests passed16 cases with zero external sockets.

**Final permitted regression:889 passed,86 subtests passed; zero failures/errors/skips/exclusions, exit0**,338.66s pytest/339.59s envelope. All 815 original test IDs remain plus74 new tests. One pre-existing `anyio` assertion-rewrite warning is retained. Source-only compilation:170 backend Python files; phase helper compilation and fingerprints are in final receipts. Earlier failed scaffolding tests and superseded readiness receipts were preserved, corrected and followed by complete passing runs; nothing was silently excluded.

Regression guards:0 external connections, unauthorized database attempts, actual held-out retrieval or scoring. Exactly30 manifest reads occurred inside existing explicitly authorized structural/deserialization/integrity tests;0 outside-test reads. No manual held-out records, concepts, graphs or outcomes were used. Existing scored held-out data must not guide future OKF/threshold development.

Of1,636 protected paths,1,635 are byte-identical; only the authorized semantic-store extension differs. Dataset/gold/protocol, original120-input snapshot and all prior benchmark/graph/Git artifacts are unchanged. Original manifest/SQLite hashes remain `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448` / `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`. The dedicated cache is independently hash-locked. Isolated PostgreSQL/pgvector logical fingerprint remains `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`;0 residual schemas/disposable benchmark containers, original container stopped again, application DB untouched. Git whitespace passes,0 staged/deleted files, main/HEAD/tag unchanged. No commits or pushes.

## Reproducibility, artifacts and next decision

Directory: `backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/`. Actual authorization/quota/HTTP records: `approved-run-20261211-v1/`. Finalized vectors/manifest: `dedicated-v2.sqlite3`, `live-job/result.json`, `generation-validation.json`. Controlled values: `controlled-comparison.json`, `study-summary.json`, `pooled-analysis.json`, `candidate-quality-expanded.json`, `pooled-replay/`, `dedicated-evaluation/`. Final integrity: `verification-complete.json` and final hash/checkpoint receipts. `report-at-api-approval.md`, prior plans/readiness/test attempts remain unchanged as history.

The reused evaluator's raw header/stdout retains some old pooled/proposal labels; `dedicated-evaluation/protocol-clarification.json`, actual `variants.json` method/config and the controlled-comparison receipt are authoritative. There was exactly one dedicated cohort and five search settings. No old result was overwritten to fix a label. Exact replay requires the prior retained native synthetic-source archive; public Git capsules are not a substitute for that archive.

Executed root-relative commands (no credentials):

```powershell
backend/.venv/Scripts/python.exe backend/evaluation/run_dedicated_concepts.py --verify-only
backend/.venv/Scripts/python.exe backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/approved_generate.py
backend/.venv/Scripts/python.exe backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/validate_generated.py
backend/.venv/Scripts/python.exe backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/compare_dedicated.py --execute
backend/.venv/Scripts/python.exe backend/evaluation/verify_phase4_checkpoint.py --output backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/regression-post-generation
backend/.venv/Scripts/python.exe backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/verify_completed.py
```

Do not rerun generation or overwrite those output directories. Cache reuse needs no provider calls; a completed job cannot be resumed as a replacement job. Never delete the journal to reset budget/deadline. All original files/artifacts were preserved. Narrow local `**/pytest-temp/` exclusion prevents disposable noise; new evidence/source remains visible.

Changed existing source: `backend/app/services/okf_semantic_store.py`. New source/tests: `okf_dedicated.py`, `okf_dedicated_cache.py`, `evaluation/concept_embedding_analysis.py`, `run_dedicated_concepts.py`, `dedicated_quota_policy.py`, and `tests/test_okf_dedicated.py`, `test_okf_dedicated_postgres.py`, `test_okf_dedicated_quota.py`. Phase-owned preparation/replay/generation/validation/comparison helpers and both versioned report/checkpoint documents accompany them. No dependencies/migrations or production configuration changed.

Proposed later selective commit: `feat(graph): evaluate dedicated concept embeddings for semantic discovery`. Include reviewed source/tests/docs and compact aggregate/configuration/usage/hash receipts plus source experiment helpers. Keep vectors/SQLite, raw HTTP/host logs, XML, large runtime outputs, context copies and pytest scratch local, with their reproducibility hashes and the existing separate archive policy. Do not blindly stage the results directory. No commit is authorized here.

**Decision: Option C.** Neither representation provides adequate evidence for enabling semantic hints by default on this small unreviewed fixture. Preserve pooled as the cheaper experimental control; dedicated vectors are reusable research artifacts but do not demonstrate overall ranking/recall gains here. For a separately approved Phase 4.4, begin with permission-first verified CONTAINS/REFERENCES, strict expansion/evidence budgets and original-chunk revalidation. Any semantic arm remains explicit/experimental and requires independently reviewed development evidence. Do not tune against this study's already-scored held-out material, claim significance, generated-answer improvements or production readiness. **Stop before Phase 4.4.**
