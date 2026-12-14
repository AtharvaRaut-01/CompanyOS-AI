# Phase 4.5 · Hybrid OR and OKF integration

14 December 2026 · PASS for internal offline integration · Version 1.0.0

## Findings

The internal retrieval and offline answer pipeline can supply verified cross-document evidence, retain its dependencies and withhold an entire answer after a permission change. Production chat continues to use exact vector retrieval. Graph-assisted responses exist only for the duration of the experiment.

**The current fusion policy has a material limitation.** At five seeds and five final slots, the conservative graph weight cannot insert a new, disjoint graph passage into a full Hybrid OR ranking. In the small authored experiment, equal weighting did insert graph passages. Both were distractors. The frozen development corpus reproduced all 60 saved Hybrid OR rankings exactly and incurred additional work without discovering a passage. These measurements support further evaluation of ranking and graph coverage. They provide no evidence of better generated answers.

## Repository and integration boundary

The clean starting branch was `feature/phase-4-okf` at `035208c11eb3fe7ec92db142310a5d91ead0598e`, synchronized with origin and 12 commits ahead of main (`87a5c90a1e3d9e6641b617d9e195eceaf768ab34`). Local and remote annotated tag `phase-4.4-traversal-complete` had object `f70d331a34a4bc22112ce7046b495dbb8b223acf` and peeled to the starting HEAD.

The existing chat route authenticates a persisted principal, obtains vector evidence, builds a grounded prompt, closes its read transaction before generation and reauthorizes sources before recording response provenance. Chat history checks current source access. The production schema records original document, version, chunk and retrieved/supplied/cited flags. It cannot record a complete path through other documents or the ranking influence of an uncited path. The separate experiment has no persistence operation, history reader, route, worker or strategy registry entry.

The existing Hybrid OR implementation runs the exact cosine and normalized English OR queries sequentially with depths 20 and 20. Each query applies the shared SQL access and lifecycle conditions before ranking. Hybrid OR uses equal RRF with k=60 and locks the entire candidate union during final eligibility checks. It returns original single-passage evidence and component rankings. Phase 4.4 returns that same passage projection with no similarity score, plus path data that would otherwise be lost in a plain RRF call.

### Internal interface

- `OfflineQuery` binds an exact query to one supplied, finite, nonzero 768-dimensional vector under the Gemini Embedding 2 input contract. The adapter accepts one matching query with an empty document title. The synthetic study supplies deliberate test vectors. The frozen study verifies exact formatting hashes and real cached vectors. The type alone cannot establish how an arbitrary vector was created.
- `HybridOkfExperiment(query, catalog, experimental=True, config=...)` selects `hybrid_or_okf_rrf_v1` explicitly. Call `retrieve(session, request=...)` with an authenticated server-owned RetrievalRequest, top-k 1–5. A Selection contains separate baseline/final rankings and internal work records. `refresh(session, request=..., previous=...)` requires the same instance and principal. Each read uses a fresh conventional ranking with the original offline vector. No credential, embedding client, generation client or fallback network provider is required.
- `DevelopmentCatalog` is built once from the complete approved fixture inventory, with at most 256 unique typed snapshots. Each pass selects only admitted document IDs using current permissions, model/embedding readiness, active version, deletion and published build state. It compares version, hash, visibility and title before reconstructing eligible sources. Phase 4.4 verifies the full original text, chunk alignment, structural graph fingerprint, nodes and witnesses. The adapter locks admitted reference batches, binds build identities, and re-resolves used references against all admitted snapshots to reject visible ambiguities. The globally catalog-dependent batch UUID stays out of ranking keys.
- The registry assumes a trusted, complete, server-provisioned fixture. It never reconstructs unauthorized source text. Changes outside this registry, hidden title collisions at publication and incomplete ingestion coverage require a production catalog design. No cross-principal access cache or unrestricted document scan was added.

### Traversal and fusion

Use a single ordered seed list per expansion, initially the first five Hybrid OR passages. The default experimental policy uses outgoing REFERENCES one hop. CONTAINS-only, REFERENCES-only and combined policies support one or two hops, with existing outgoing, incoming, both and none direction controls. Semantic candidates are rejected by the Phase 4.4 configuration. Pooled and dedicated experiments remain separate.

The second-stage fusion inputs are the final Hybrid OR ranking and the independently ordered graph passages. The vector and lexical lists contribute only through the original hybrid ranking. Each present list contributes its weight divided by 60 plus its one-based rank, i.e. `w / (60 + rank)`. Absent items contribute zero. The historical RRF engine checks all IDs, positions and provenance conflicts and supplies the equal-weight result directly. The half-weight variant uses exact rational arithmetic and ascending UUID ties. The baseline has weight one. Graph weight is either 0.5 or 1. RRF scores measure rank contribution. No graph cosine distance or confidence is inferred.

The original result is retained. Empty expansion returns the same baseline object, preserving all conventional scores and metadata. With candidates, one chunk UUID occupies one slot. The sidecar exposes dependencies keyed by original chunk UUID and retains candidates even when they lose the final cutoff. Each origin has baseline, graph and final positions where applicable and a graph contribution. Presence in either or both lists defines the origin. Vector and lexical positions remain recoverable from baseline component orders. Seed chunk, seed rank, concept sequence, canonical links, directions, hop count, witness chunk IDs, quote spans/hashes and document/version/build stamps travel separately from citations. Build publication timestamps distinguish same-fingerprint republication. Only the first admitted path is retained per discovered concept.

**Why the conservative ranking stayed fixed.** Traversal excludes its original seeds. For a full five-passage seed list, the largest disjoint half-weight contribution is 0.5/61 = 0.00820. The weakest baseline passage has 1/65 = 0.01538. Consequently no disjoint graph item can enter that top five, even if relevant. Smaller seed lists can overlap the baseline and boost shared passages. Equal weight permits disjoint passages to enter through competing ranks and UUID ties. The overlap and direction tests use narrower seed selections to exercise those paths independently of the fixed quality evaluation.

## Authorization, fallback and lifetime

The service uses current user, role and auth_version checks, password-change and verification status, and the existing COMPANY, HR_ONLY and PRIVATE predicates. Employees receive COMPANY, HR also receives HR_ONLY, and administrators can receive PRIVATE. Read grants do not bypass current classification. A graph edge supplies no permission. The baseline content check reloads up to five rows under the hybrid union locks and compares complete passage text and source metadata, guarding against changes between first selection and the identity lock.

Each selection requires a clean SQLAlchemy session. Savepoints protect the caller's outer transaction and restore statement and lock settings. The experimental service performs no outer commit or rollback. The first admitted expansion verifies edge evidence and all original dependencies before fusion. A second bounded pass repeats the selection and compares the entire ranking and path proof before returning a graph result. Refresh at context and release each repeats a single validated expansion if the earlier result depended on it. A changed baseline or path drops all graph influence. The service never silently substitutes a different path. The fallback for disabled or missing coverage, rejected catalog, missing graph tables, limited/expired expansion or invalidated dependencies is a separately current Hybrid OR result. If baseline authority or a usable transaction cannot be established, the answer interface abstains.

Locks protect decisions within a transaction. The caller must release retrieval locks promptly and use a new read transaction for subsequent authorization boundaries. The offline answer wrapper owns three short sessions, separately for ranking, context and release. It closes the context session before deterministic generation. No lock spans that invocation. A fresh caller must authenticate the principal and enforce token expiry. Release-time checks cannot undo information previously sent to a model or guarantee access after release. Repeated validation does not prove timing-side-channel resistance. Global publication choices, lock contention, resource exhaustion and processing time may still be observable.

### Bounds

| Resource per expansion | Default | Hard ceiling |
|---|---:|---:|
| Seed concepts | 5 | 20 |
| Depth | 1 | 2 |
| Neighbours per node | 10 | 50 |
| Expanded concepts | 30 | 100 |
| Examined authorized edges | 300 | 2,000 |
| Guarded traversal statements | 120 | 300 |
| Graph chunks | 20 | 100 |
| Provenance/path records | 2,000 | 10,000 |
| Frontier | 30 | 100 |
| Authorized documents | 64 | 128 |
| Materialized concepts | 512 | 2,000 |
| Timeout in ms | 1,000 | 5,000 |

The catalog also checks four million source characters and the provenance cap on anchors. One response has at most three conventional reads and four expansion passes (2 + 1 + 1). The outer per-selection guard allows 40 + passes × (max_queries + 24) statements and 2 seconds plus the configured pass allowances. At defaults these sum to 696 guarded statements and 10 seconds over three reads. Savepoint control, outer timeout setup/restoration, initial principal lookup and session management are outside that count. Locks use 100 ms timeouts. The SQL timeout applies per statement. Cooperative checks do not preempt arbitrary CPU work or establish a hard end-to-end service deadline. Exceeding an outer safety envelope can abort the whole optional response.

## Context, citations and response provenance

`run_offline_answer(factory, experiment, user_id=..., auth_version=...)` uses the existing `prepare_vector_evidence`, `mock_generation`, `cited_vector_evidence` and `vector_citation_payload` helpers. Each arm uses the first five nonblank original passages at most. The existing preparation helper has no separate aggregate character ceiling. For this experiment a common additional 16,000-character limit applies to the escaped evidence JSON including delimiters, with whole-passage prefix selection. This conservative cap is a development decision. It excludes template and question length. The tests compare the accounting against the real grounded prompt formatter using a fake client and verify untrusted-data instructions and escaping.

Citations include only supplied originals, preserve document/version/chunk identity, title, page, paragraph and heading, and reject empty or unknown ID sets. Filenames and detailed structural metadata stay on the original retrieval source. No concept, rank score or hidden dependency becomes a citation. A private response proof separates final retrieved, supplied, cited and path-dependent sets. Only answer and citation payloads belong to the public projection. A change after generation to any relied-upon path or ranking suppresses the entire answer and its citations, even if a cited endpoint remains readable. The experiment writes zero chat messages. Durable post-revocation history semantics are deferred to Phase 4.7.

## Development evidence

### Frozen identity replay

The first saved Phase 4.1.1 Hybrid OR repetition supplied IDs, source mapping, roles and comparison scores. Only development questions from the blinded reviewer package were joined by exact prepared-input SHA-256. Original documents were extracted and chunked under the frozen settings, then matched to saved text and offsets in a disposable schema. The read-only snapshot verified 60 document and 60 query inputs. The historical manifest digest is `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`, SQLite digest `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`. No new vectors, answers or judgments were generated.

All 60 controls matched the saved ranks, scores, passage text and source metadata. All 60 experimental returns matched the independent Hybrid OR result, including component metadata and citation projections. Both contexts admitted 181 of the 300 ranked passages after the common cap. No graph path or contribution survived, and there were zero unexpected fallbacks. The 30 documents and 60 chunks had zero verified structural or reference edges. Historical SECTION labels and mentions do not establish the supported Markdown structure and explicit links. The historical semantic Recall@5 values remain 93.33% for vector and AND, and 97% for OR. This check performed no new relevance scoring.

| 60 development queries, ms | Median | P95 | Maximum |
|---|---:|---:|---:|
| Independent Hybrid OR | 50.31 | 67.11 | 69.48 |
| Experimental default | 160.44 | 246.05 | 295.89 |
| Within-query difference | 111.36 | 202.55 | 229.05 |

One pair per development query in fixed control-first order, without a dedicated warm-up. These timings exclude offline vector loading, provisioning and generation. Differences include validation and catalog work. Historical baseline latencies came from different runs and timing boundaries.

### Authored ranking check

One development question, three documents, 12 passages, fixed artificial cosine order plus real PostgreSQL lexical ranks. The pre-existing hand-authored gold includes Alpha Guide, First Rule, Beta Policy and Gamma Guide. The other eight fixture passages count as irrelevant. Independent human review is pending. This is a test of ranking behavior. The artificial vectors do not measure semantic quality.

| Arm | Recall 1 / 3 / 5 | Precision 1 / 3 / 5 | MRR | Relevant / irrelevant at 5 | All 3 sources |
|---|---|---|---:|---:|---|
| Vector | .25 / .25 / .50 | 1 / .333 / .40 | 1 | 2 / 3 | No |
| Hybrid OR | 0 / .50 / .75 | 0 / .667 / .60 | .50 | 3 / 2 | Yes |
| REFERENCES, either depth, half | 0 / .50 / .75 | 0 / .667 / .60 | .50 | 3 / 2 | Yes |
| CONTAINS, either depth, half | 0 / .50 / .75 | 0 / .667 / .60 | .50 | 3 / 2 | Yes |
| Combined, either depth, half | 0 / .50 / .75 | 0 / .667 / .60 | .50 | 3 / 2 | Yes |
| Combined, depth 2, equal | 0 / .25 / .50 | 0 / .333 / .40 | .333 | 2 / 3 | No |

Recall divides relevant passages in the first K by four. Precision divides by K. Reciprocal rank uses the first relevant passage. Complete sources requires a judged passage from each of the three titles. Repeated timings reuse the same single judgment and add no independent quality observations.

Each control contributed five passages. REFERENCES discovered no additional passages with all five seeds because the destination headings were already represented. With Alpha alone in the security fixture, one hop reaches Beta and the second reaches Gamma. A denied Beta blocks the entire path. All structural and combined runs yielded a unique pool of eight with one relevant addition (First Rule) and two irrelevant additions (Second Rule and Beta Detail). Five-seed duplicate removals were zero. Half weighting left all three outside the cutoff. Equal weighting selected Beta Detail and Second Rule and displaced See Gamma Guide and the relevant Gamma Guide heading. The missing First Rule remained outside the cutoff. The resulting loss of complete source coverage is a negative finding. Tests separately forced a shared baseline/graph passage, then revoked its path and checked restoration of its independent score and position.

### Warm performance and SQL

Windows AMD64, 16 logical CPUs, Python 3.13.5, PostgreSQL 18.7 and pgvector 0.8.7 on the isolated loopback service. Each fixed arm had one warm-up and five serial measured repetitions. Median and nearest-rank P95 are in milliseconds. With five samples P95 equals the observed maximum. Retrieval spans the strategy call with the principal already resolved. SQL counts include savepoint and setting statements within that call. A separate fresh transaction rechecks evidence before formatting. Mock generation is excluded.

| Arm | Retrieval median / P95 | Retrieval SQL | Context recheck median / P95 | Recheck SQL |
|---|---:|---:|---:|---:|
| Vector | 3.27 / 4.10 | 2 | 3.23 / 3.74 | 2 |
| Hybrid OR | 14.48 / 16.90 | 8 | 13.92 / 15.89 | 8 |
| REFERENCES 1 | 71.03 / 81.72 | 39 | 34.38 / 43.16 | 16 |
| REFERENCES 2 | 64.02 / 72.73 | 39 | 25.77 / 34.27 | 16 |
| CONTAINS 1 | 96.87 / 108.41 | 64 | 60.99 / 73.98 | 40 |
| CONTAINS 2 | 101.19 / 124.01 | 66 | 61.16 / 67.51 | 41 |
| Combined 1 | 111.61 / 144.41 | 68 | 69.96 / 83.27 | 42 |
| Combined 2 | 118.14 / 118.87 | 72 | 70.19 / 80.16 | 44 |
| Combined 2 equal | 124.47 / 133.50 | 72 | 73.70 / 92.10 | 44 |

For combined two-hop half weight, median / P95 measurements in ms were baseline 21.13 / 22.30, registry admission 13.22 / 13.75, graph reconstruction 27.83 / 29.43, seed mapping 0.23 / 0.28, traversal 17.55 / 18.32, original resolution 0.18 / 0.21, fusion 1.15 / 1.27 and evidence formatting 0.086 / 0.097. The second validation pass consumed 43.80 / 47.60 ms including overlapping stage work. Measurements overlap and must not be added. The full read transaction from retrieval start through session release took 119.64 / 120.92 ms as a lock-window proxy. Individual row-lock durations were not measured.

Two passes reconstructed six concepts each, examined 12 edges in total and peaked at a frontier of three. Graph admission used 14 statements, traversal recheck used 20, and pure fusion used zero. The graph supplied three candidates and the final context had five passages. Across all 45 measured calls there were zero budget exhaustions and zero unexpected fallbacks. The original-source and visibility checks passed for every supplied passage. Actual EXPLAIN plans used the published-build and reference-pair indexes, with sequential scans on the small chunks and concept-source tables. Reconstruction and revalidation cost substantially more than fusion. Larger-corpus plans and lock contention need measurement before any indexing or production change.

## Security and verification

The security suite used separate database transactions and forced real lifecycle changes. It exercised COMPANY, HR_ONLY and PRIVATE, stale classification and snapshots, version deactivation, deletion, role changes, account and session revocation, witness loss, content changes, build retirement and republication. An inaccessible document with a reference to Alpha left permitted rankings, contributions, canonical links, work counts, prompt order and citation payloads equal. Forced writer contention covered reclassification, deletion, user revocation, batch retirement and publication. A SQL lock timeout restored the caller's settings and baseline. A passage edited before the hybrid lock caused rejection. Missing graph tables rolled back only optional reads. Tests also covered invalid sidecars, ambiguous titles, evidence budgets, malformed offline vectors, direction controls and rollback without implicit flush. No unauthorized or unverifiable evidence was observed. The test scope does not establish general resistance to timing or contention side channels.

The first security attempt exposed four test setup errors. Two reused an email and two lacked the intended shared passage. The corrected fixtures exercise those conditions explicitly. Native attempts and both sets of measurements remain available locally. Final measurements followed the additional locked-content check and a separate pre-context validation pass. No external service call, provider spend or application database access was needed.

## Final verification and preservation

The complete offline regression ran in 442.0 seconds and exited 0. All 1,017 tests and 86 subtests passed with zero failures, errors, skips or exclusions. All 944 previous IDs were retained, including the nine repository recovery tests. There were 73 new tests, 57 of them PostgreSQL cases. The verified test envelope recorded 30 read-only combined-manifest accesses in existing tests, zero outside accesses and zero actual held-out execution or scoring attempts. No held-out content entered the experiment. External connection attempts, unauthorized database attempts, provider calls and incremental API expenditure were all zero.

Source-only compilation passed for 183 backend Python files (174 original plus nine new), two evaluation helpers and two private verification helpers. The test service returned to its original stopped state, with only the public schema in the isolated test database and zero disposable benchmark containers. The logical database SHA-256 before and after was `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`.

All 1,904 starting paths matched byte for byte, including the 102 Phase 4.4 seals. The starting inventory SHA-256 was `0bc3e760c9da80e6cd9f13cc98200b698f0ec21750194a56025ed5f67fa65994`. The only difference relative to the older 1,770-file inventory was the previously authorized Phase 4.4 Git attributes appendix. It was present when Phase 4.5 began. The two earlier baseline seal lists (43 and 52 files), pooled and dedicated tag targets, and their public evidence hashes were also verified. Git whitespace and full object integrity checks passed.

## Files and proposed commits

Only new files are proposed. All tracked application, test, configuration and historical artifact bytes were preserved. The feature branch is synchronized with its checked origin reference. No staging, commit, tag creation, merge or push took place in this phase.

1. `feat(rag): integrate and revalidate experimental OKF retrieval and offline answers` groups four services in `backend/app/services/` (`hybrid_okf_experiment.py`, `okf_experimental_catalog.py`, `okf_rank_fusion.py`, `okf_experimental_answer.py`) with the five `backend/tests/test_okf_hybrid_*.py` files. The tests share the experiment fixture. Keeping the complete authorization boundary with the strategy avoids an unsafe intermediate commit.
2. `docs(rag): record Phase 4.5 integration and verification` adds this report and checkpoint, the two evaluation helpers, experiment configuration, final synthetic and frozen aggregates, verification summary and the results-specific ignore rule for native files.

The exact allowlist is in `PUBLICATION_PROPOSAL.json`. The initial measurement files, machine receipt, publication inventory, local seal list, private run logs, scratch, audit details and operational scripts stay local. The new rule is scoped to the native subdirectory of this experiment only. Keep all older exclusions in place.

## Recovery and next evaluation

The durable checkpoint is [PHASE_4_5_CHECKPOINT.md](PHASE_4_5_CHECKPOINT.md). The versioned evidence directory is `backend/evaluation/results/phase45-hybrid-okf-20261213-v1/`. See `experiment-config.json`, `synthetic-final.json` and `frozen-final.json` for inputs, all ranking outcomes, individual timings and plans. Private logs and verification helpers are confined to the local native directory.

Recover from the repository root with the following read-only check. The manifest uses repository-relative paths. It deliberately omits itself and disposable pytest scratch. Native evidence is required for complete local verification.

```powershell
$run = 'backend/evaluation/results/phase45-hybrid-okf-20261213-v1'
Get-Content -LiteralPath "$run/SHA256SUMS.txt" | ForEach-Object {
    $hash, $path = $_ -split '  ', 2
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash -ne $hash) { throw $path }
}
Get-Content -LiteralPath "$run/FINAL_RECEIPT.json" -Raw | ConvertFrom-Json | Select-Object status, stages
```

The guarded entry point is `backend/.venv/Scripts/python.exe -B backend/evaluation/verify_phase4_checkpoint.py --output <fresh-native-directory>`. The full run uses no test filters. For either development check, set process-local `PHASE45_RESULT` to a new absolute JSON path and append `--tests evaluation/results/phase45-hybrid-okf-20261213-v1/evaluate_frozen.py` or the corresponding `evaluate_synthetic.py`. These commands require the attested isolated test container, prior native verifier infrastructure and matching development inputs. Start a new attempt only if reproduction is needed. Never reuse an output name.

For Phase 4.6, preserve the frozen benchmark as an identity control. Use independently reviewed graph-oriented development documents and a separately collected future evaluation split. Include realistic Markdown hierarchies, explicit identifiers, exceptions, multi-document and two-hop questions, unrelated neighbours, denied links, ordinary single-source controls and unanswerable questions. Keep the previously scored held-out set out of development and optimization. Predeclare cutoffs, seed depth and weights before comparisons. Include scenarios where standard retrieval should win. Compare vector, AND, OR and OR with each verified policy at identical passage, character and prompt budgets. Keep semantic traversal disabled.

Measure source and chunk recall, precision, MRR, graded nDCG when supported, multi-source completion, evidence per context budget, abstention, security events, latency and incremental cost. Evaluate correctness, faithfulness and citation accuracy separately with independently reviewed answers and separate approval for any live model calls. For Phase 4.7, require a current server-side catalog, a durable graph-dependency and history design, contention testing and a production activation decision. Phase 4.6 implementation has not begun.
