# Phase 4.2 - OKF Concept Extraction Engine v1.0.0

**Status: PASS. Verified 9 December 2026.** Independently testable, deterministic extraction and draft serialization are complete. Production ingestion and retrieval remain unchanged. Stop before Phase 4.3.

## Recovery and baseline

Resumed on `feature/phase-4-okf` at `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Recovery found no staged or modified tracked files. The two OKF modules, their tests and the synthetic quality fixture were already present as untracked work. They were retained and completed. Earlier focused verification covered 45 tests; the final focused run covers 57. Existing untracked Phase 4.1/4.1.1 reports and execution artifacts were preserved.

Read [Phase 4.1](PHASE_4_1_BASELINE_v1.0.0.md) and [Phase 4.1.1](PHASE_4_1_1_SEMANTIC_BASELINE_v1.0.0.md). Their semantic development recall@5 remains Simple RAG 93.33%, Hybrid AND 93.33%, Hybrid OR 97.00%. No retrieval benchmark was rerun or tuned in this phase. Extraction metrics below do not measure improvement over those baselines.

## Official specification and producer profile

Verified the [official OKF repository](https://github.com/open-knowledge-format/open-knowledge-format) and pinned [OKF v0.3 specification](https://raw.githubusercontent.com/open-knowledge-format/open-knowledge-format/527e81aff55992be21507e97004286789126f88c/SPEC.md) at commit `527e81aff55992be21507e97004286789126f88c`. Its SHA-256 is `a1fcc51be23fce5c1e4e198f0a71af6046a5286503959caa4009311f74fac3f1`. The previous specification receipt was retained; recovery rechecked the pinned bytes before completing serialization.

The implementation produces Markdown with YAML 1.2 core-compatible **JSON mapping frontmatter**. A nonempty `type` is supplied, source entries contain `resource`, generated attribution includes tool/version and an explicit RFC3339 timestamp, and CompanyOS-specific fields use `x-companyos-*`. Source citations refer to versioned external CompanyOS resources. There are no internal concept links or graph relationships.

Each file is a **draft, unverified deterministic candidate**, with no `verified` field and no claim of human or factual approval. `parse_companyos_okf` deliberately reads only this JSON-frontmatter subset. It is not a general YAML parser or a complete OKF ecosystem validator. `validate_companyos_okf` additionally checks this producer's complete evidence profile against the caller's current authorized source. General OKF lifecycle/approval features are outside this producer profile.

Specification evidence: `official-specification.json` and `spec-recovery-verification.json` in the artifact directory below. The fixed timestamp used for reproducible synthetic examples is a fixture value, not a measured per-file execution time.

## Implemented architecture

`backend/app/services/okf_concepts.py` contains immutable typed dataclasses for source snapshots, location anchors, chunk anchors, mentions and concepts. `source_from_extraction` explicitly adapts the existing complete `ExtractionResult`; it does not invoke extraction or install ingestion hooks. Each location is aligned by an exact sequential match against extracted text, preserving available page, paragraph and heading metadata. Missing or misaligned locations fail rather than using fuzzy offsets. Caller-supplied chunks require exact boundaries and text checksums.

Four fixed rules emit candidate types:

| Type | Detection | Deliberate boundary |
| --- | --- | --- |
| Section | Markdown headings and explicit numbered/SECTION headings | No inference from an unmarked title or style-only heading |
| Defined Term | Quoted term followed by `means` or `is defined as` | No inferred definition from prose |
| Identifier | Uppercase technical hyphenated identifiers | No ID alias resolution |
| Acronym | Uppercase tokens with a fixed stop list | Ordinary uppercase words can be false positives |

Backtick and tilde code fences are excluded, including unclosed fences. Grouping uses document-scoped `(type, NFKC/casefold/whitespace-normalized label)` keys, preserving exact original labels and all distinct mention spans. No aliases, cross-document merges, graph edges or inferred relationships are produced.

Concept IDs are `concepts/<SHA-256>` over extractor version, document ID, version ID, visibility, full extracted-text hash, type and normalized label. They are deterministic within the same versioned source; content, version or visibility changes invalidate the old candidate. Chunk/location evidence is rechecked separately and is not guessed from the ID.

Every mention records exact quote, zero-based Unicode codepoint offsets with exclusive end, full-line context bounds, one-based line number, extraction rule, fully containing chunk IDs and containing location indices. These offsets describe **extracted Unicode text**, not PDF/DOCX byte positions. Optional missing chunk mappings remain empty; a partial chunk is never claimed as complete provenance. No raw-file cryptographic authenticity or live-database freshness is implied.

`backend/app/services/okf_serialization.py` reauthorizes and recomputes the candidate before rendering. It emits source/version/hash/visibility/mention metadata and verbatim line contexts. Conditions such as `except temporary allowances` and `unless an owner approves` remain in the evidence rather than being reduced to invented facts. Untrusted Markdown/HTML/link text is placed inside dynamically sized code fences. The module returns text; it does not write files or register an endpoint.

## Security and malformed inputs

The pure role check mirrors employee -> COMPANY, hr -> COMPANY/HR_ONLY, admin -> all three visibilities. Unknown roles and unauthorized source visibility fail before extraction/export. This is defense in depth: the caller must authenticate the role, obtain trusted metadata and supply a **current** source. This layer does not query live ACLs, handle revocation events or replace existing document authorization.

Source identity, visibility, Unicode, content hashes, exact anchor bounds and duplicate chunk identities are validated. Stale or altered concepts, span/chunk changes, forged generated attribution, added approval claims and modified serialized evidence fail validation. Limits are 1,000,000 source characters, 1,000 concepts, 10,000 mentions and 4,000,000 serialized/profile characters. Exceeding a limit raises a safe error; there is no silent truncation. Duplicate JSON keys, nonfinite numbers, deeply malformed frontmatter and invalid timestamps fail safely. No source text is placed in `ConceptError` messages.

Production authentication, RBAC, ingestion, vector default, evidence revalidation, citation behavior and history redaction files are byte-for-byte preserved. Only the new serializer imports the new concept module within `backend/app`; no existing execution path invokes either layer.

## Development-only extraction evaluation

Inputs are the **15 pre-existing standalone synthetic documents** in `backend/tests/fixtures/okf_concepts_v1.json`. They are not the benchmark manifest, held-out records or private documents. The gold set was authored by the implementation agent; independent human review is pending. No quality-driven rule or gold adjustment was made after scoring.

Before evaluating correctness, `extraction-evaluation/evaluation-protocol.json` froze fixture/module hashes, exact matching and denominator rules. Protocol SHA-256: `7493c94aa1fbc91d5c20c0b57e25b1a1b31c5e9e1f4fdb3571a510289bf94f92`.

Each TXT fixture passed through the existing document extractor and explicit adapter, with one verified full-document synthetic chunk. Scoring uses document-scoped unique `(type, normalized label)` micro counts. Precision = TP/(TP+FP); recall = TP/(TP+FN); F1 = 2TP/(2TP+FP+FN). Zero denominators remain undefined. No fuzzy matching is used.

| Population | Gold | Predicted | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All authored targets | 37 | 33 | 32 | 1 | 5 | 96.97% | 86.49% | 91.43% |
| Four supported types only | 35 | 33 | 32 | 1 | 3 | 96.97% | 91.43% | 94.12% |

| Type | TP / FP / FN |
| --- | --- |
| Section | 11 / 0 / 1 |
| Defined Term | 5 / 0 / 2 |
| Identifier | 10 / 0 / 0 |
| Acronym | 6 / 1 / 0 |
| API Endpoint (unsupported) | 0 / 0 / 1 |
| Team (unsupported) | 0 / 0 / 1 |

The false positive is `HELLO`, an ordinary uppercase message token. Misses are two implicit terms (`incident commander`, `maintenance window`), an unmarked `Payroll Review` section, an API path and a team name. These errors document the rule boundaries; they were not removed from the primary denominator. Type-level precision is undefined for the two types with no predictions.

All **35/35 mentions** passed exact quote, line context, containing chunk and extracted-location checks. All **33/33 OKF drafts** passed current-source validation and repeated byte-identical serialization. Across 60 document/role cases, 38 were allowed and 22 denied; 18 denied export checks passed, while four denied cases had no extracted concept to export. There were zero network attempts, provider calls or database calls in this evaluator. Structural grounding does not prove semantic importance or factual correctness.

`quality-details.json` records every TP/FP/FN; `metrics.json`, `concept-index.json` and `artifact-manifest.json` preserve the results and file hashes. Thirty-three full synthetic OKF examples are saved under `extraction-evaluation/okf/concepts/`.

Representative example: `f307ae56f01f71a41f646a8f9b292d98de7213bebff42d0dbdd5d59ccc69f370.md` records `compensation band`, type `Defined Term`, visibility `HR_ONLY`, source `companyos-source:/documents/payroll/versions/synthetic-v1`, mention `[19,36)`, paragraph 1 and `payroll-chunk`. Its verbatim context is:

```text
"compensation band" means the approved salary range, except temporary allowances.
```

Additional examples include identifier `LUM-E17` (`c6ba195b452b023ce4be3a3f0eca269bfdcb91cc4d1b80ff8e991c01132a7525.md`) and section `Exception Handling` (`9da14957a21c30baa7449e082e642f0b1b6e5534c644c65102b1c4804ac90e36.md`). These files contain provenance and draft status, not graph edges.

## Tests and compilation

| Verification | Actual result | Exit |
| --- | --- | ---: |
| Focused OKF unit tests | 57 passed; no failures/skips | 0 |
| Complete permitted backend suite plus repository recovery tests | 685 passed, 86 subtests passed; 0 failed, 0 skipped, 0 excluded | 0 |
| Source-only Python compilation | 143 backend source/test files passed; artifact helpers also compiled | 0 |
| Extraction evaluator | 15 documents, 33 drafts; all structural/security assertions passed | 0 |
| Preservation, database restoration and tracked Git whitespace | PASS | 0 |

The full pytest run took 294.11 seconds (envelope 294.82 seconds). Its only warning was `PytestAssertRewriteWarning` for already-imported `anyio` in the reused in-process harness. No failure was skipped or deselected. Unit coverage includes deterministic/versioned identities, duplicate mentions, Unicode/CRLF, code fences, bounds, wrong/stale sources, role checks, altered chunks, limits, malformed metadata, unsafe Markdown, source adapter alignment and serialized evidence tampering. Existing security/concurrency, ingestion, retrieval, cache/snapshot, benchmark and held-out safeguard tests remained included.

The full regression used isolated PostgreSQL 18.7, pgvector 0.8.7, `companyos_test` on loopback port 55432. Credentials were derived privately from the existing isolated container, escaped using the existing utility and never printed. Application database settings and live API credentials were disabled in the child process. Network/database guards recorded zero external or unauthorized database attempts.

The prior regression envelope read held-out text hashes outside tests. The phase-owned wrapper removes that read without changing the historical helper. It adds an audit boundary allowing actual manifest opens only inside existing tests, and blocks actual held-out execution/scoring. There were **30 manifest opens inside existing authorized tests**, zero outside-test attempts and zero actual held-out retrieval/scoring attempts. No held-out content was inspected manually, printed, scored or used for implementation decisions.

## Reproducibility and preservation

Artifacts: `backend/evaluation/results/phase42-concept-extraction-20261208-v1/`. The recovered directory date is retained; completion is 9 December. `CHECKPOINT.json` and `SHA256SUMS.txt` seal final report, source and evidence hashes; `PHASE_4_2_CHECKPOINT.md` is the human-readable recovery checkpoint.

Root-relative commands executed (no credentials in commands):

```powershell
backend/.venv/Scripts/python.exe backend/evaluation/results/phase42-concept-extraction-20261208-v1/prepare.py
backend/.venv/Scripts/python.exe backend/evaluation/results/phase42-concept-extraction-20261208-v1/regression.py
backend/.venv/Scripts/python.exe backend/evaluation/results/phase42-concept-extraction-20261208-v1/evaluate_concepts.py
backend/.venv/Scripts/python.exe backend/evaluation/results/phase42-concept-extraction-20261208-v1/verify.py
backend/.venv/Scripts/python.exe backend/evaluation/results/phase42-concept-extraction-20261208-v1/seal.py
```

Focused pytest arguments and full collection/results are retained in the logs/XML and receipts. Execution helpers use exclusive output creation and intentionally refuse to overwrite a completed run. A future rerun requires a fresh versioned output directory, not deletion of these artifacts.

Preservation verification checked **1,170 recovered original file hashes**, plus the overlapping 1,073-file runtime preflight inventory: zero mismatches. This covers existing datasets/judgments, frozen protocol, both finalized snapshots, historical benchmark evidence, both Phase 4 baseline reports and existing application/test sources. Integrity reads of actual dataset files outside tests were raw byte hashes only.

| Artifact | Unchanged SHA-256 |
| --- | --- |
| Frozen protocol v1.0.0 | `5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d` |
| Canonical manifest bytes | `d583f0344bc3b15264d7fb3f304e9abb6ffaba0591cba76edc1fb09d0241773b` |
| Development snapshot manifest | `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448` |
| Development snapshot SQLite | `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152` |
| Held-out snapshot manifest (hash-only verification) | `54e8bfa3dd8a017a3e08701df409758bd0785f6569437b0a169f069c32f53c74` |
| Held-out snapshot SQLite (hash-only verification) | `38c5bca46fa0c3b19d8cb1644510098cfefc5ca0cf0d14104ab6722e45f4a08c` |

The isolated database logical dump fingerprint remained `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`, with only the original public schema. No temporary schemas or owned disposable benchmark containers remain. The originally stopped isolated container was stopped again. Application containers/database were untouched. HEAD remained unchanged, with no staged changes, tracked deletions or modified tracked files; all Phase 4.2 additions remain uncommitted. Host Git verification used only the existing process-scoped line-ending recovery context.

## File-change summary

- Recovered/completed: `backend/app/services/okf_concepts.py`, `backend/app/services/okf_serialization.py`, `backend/tests/test_okf_concepts.py`.
- Retained unchanged: `backend/tests/fixtures/okf_concepts_v1.json`, original Phase 4.2 specification/preservation receipts, all earlier phase reports/results and tracked files.
- Added documentation: this report and `docs/rag-benchmark/PHASE_4_2_CHECKPOINT.md`.
- Added phase-owned helpers/evidence under the artifact directory: `prepare.py`, `regression.py`, `evaluate_concepts.py`, `verify.py`, `seal.py`; focused/full logs and XML; preflight, policy and integrity receipts; frozen evaluation protocol/results; synthetic source files; 33 OKF drafts; final checkpoint/hash manifest. Disposable pytest files are retained locally; no historical cleanup was performed.
- No changes to requirements, configuration, schemas/migrations, existing ingestion/retrieval paths, datasets, judgments or frozen baselines. No commits or pushes.

## Limitations and next boundary

This is a conservative candidate extractor, not general NER, entity resolution, fact extraction or a knowledge graph. It misses implicit terminology and style-only headings and can mistake ordinary uppercase words for acronyms. Its agent-authored synthetic gold set is small and not independently adjudicated. Evaluation validates exact structural grounding, not semantic truth, retrieval relevance, ranking, answer faithfulness or generalization to private documents. PDF/DOCX raw-file offsets and real production chunk alignment are not claimed by the TXT fixture evaluation.

Source freshness and permissions must be supplied by a trusted future caller; changing ACLs/revisions require revalidation. The serializer repeatedly recomputes extraction per candidate, so large-source throughput is unbenchmarked. Only this producer subset is supported; no new YAML dependency or third-party conformance validator was introduced. Files saved by the evaluation helper are synthetic local artifacts, not a production export service.

Future integration can call the pure adapter/extractor explicitly with trusted versioned source and verified chunk anchors, and keep candidates unverified until reviewed. Any production ingestion, persistence, relationships, graph-assisted retrieval or answer-quality evaluation requires a separately scoped phase. Reuse the frozen semantic baseline without tuning against its already-scored held-out set. No held-out records or outcomes were used for this implementation.

Phase 4.2 is complete with no execution blocker. Phase 4.3 has not started.
