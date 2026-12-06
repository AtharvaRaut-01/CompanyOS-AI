# Enterprise evaluation dataset — Phase 2.3

Status: **automatically validated draft; independent human review pending**.
This is an architecture-neutral question and ground-truth artifact, not a
retrieval quality result. No retrieval experiments, parameter tuning, provider
calls, batch runner, new metrics, Hybrid implementation or OKF implementation
were performed. Stop at Phase 2.3.

## Repository state and scope

Starting branch: `feature/rag-benchmark-platform`.
Starting HEAD: `be54ec8e40dd0caf4a600a5bb8b38890bab49ba4`.
Tracked working tree and index were clean. Phase 2.2 had **not** been committed:
its 39 corpus, authoring, test and report files were untracked. They are
preserved. Permission-locked temporary directories remain untouched.

Phase 2.3 adds five files:

- `backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json`
- `backend/evaluation/datasets/enterprise_v1/authoring/build_questions.py`
- `backend/evaluation/datasets/enterprise_v1/authoring/question_review.json`
- `backend/tests/test_enterprise_evaluation_dataset.py`
- `docs/rag-benchmark/EVALUATION_DATASET.md`

No pre-existing file was modified. Application, retrieval, chat, frontend,
dependencies, schemas, migrations and existing fixtures remain unchanged.
Nothing was staged, committed or pushed.

Final Git summary: same branch and HEAD, empty staged and unstaged tracked
diffs, 44 untracked project artifacts (39 preserved Phase 2.2 files plus the
five Phase 2.3 additions). Ordinary `git diff --stat` is empty because additions
are untracked; the five new files contain 12,435 lines, predominantly expanded
JSON source annotations and question review data. Locked-directory warnings
from Git status do not indicate changed tracked files.

## Purpose, inventory and versioning

Load `evaluation_manifest.json` with the existing `load_dataset` function for
scored question authoring. The original `manifest.json` remains the frozen
corpus draft with its two schema-only validation questions. Those two question
IDs do not occur in the evaluation set and must not be scored with it.

Both manifests reference identical bytes for 30 active fictional Veyra Circuit
Systems TXT documents: 30,695 words, 20 COMPANY, 6 HR_ONLY and 4 PRIVATE.
The excluded historical leave revision remains excluded. The 180 canonical
facts are authoring assistance, never ingestible evidence.

Dataset schema remains v1. The evaluation release is dataset version **1.1.0**;
all source document versions remain **2**. All original 180 source annotations
and their IDs are preserved unchanged. The evaluation manifest adds one source,
`expenses-table`, for the already existing expense decision table: **181 source
annotations total**. No document byte or original annotation was changed.
This explicitly closes a potential false-negative relevance gap without
rewriting the corpus. Table rows provide alternative evidence for receipt,
alcohol and approval rules; row text is verified against the original file.

Previous corpus-draft fingerprint:
`e9a0ec9e94612b0c688442940644c97b98ccdb1c45f00741bee1f2a11250ec44`

Evaluation-dataset fingerprint:
`99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`

The existing canonical JSON/SHA-256 implementation hashes all validated
manifest content except its self-referential fingerprint. Version, questions,
answers, rubrics, labels, splits and the new table annotation explain the new
digest. Machine paths and timestamps are not added. The review sidecar is not
part of that fingerprint; it records the fingerprint to which its findings
apply. Changing scoring labels requires regenerating/versioning the manifest,
not merely editing the review sidecar.

## Corpus editorial review

This was source-guided agent review plus automated checks, **not independent
human verification**. No source revisions were made to facilitate questions.

| Finding | Evidence and consequence |
|---|---|
| Substantial boilerplate | The sentence “A request is not complete merely because a discussion took place.” occurs 180 times, once per section. All documents use six “Decision and procedure” sections. This reduces natural linguistic variety and may affect every retrieval architecture. |
| Generic procedural framing | Technical facts such as `REG-409` and queue retention are followed by request/intake language. These are readable but less realistic than engineering specifications. Semantic and multi-document categories need human realism review. |
| Artificial terminology | “Fictional annual range”, “credits”, and universal intake reference patterns reveal synthetic construction. They are deliberate, but limit external validity. |
| No duplicate canonical statements | Zero exact duplicate canonical facts. At character similarity >=0.80, the only near pair is Engineering/People training allocations; different departments and amounts make both meaningful. This is not proof of semantic uniqueness. |
| Policy references resolve | Extracted `within POLICY-ID` cross-references have zero missing targets. The fact-register relationships also resolve. A valid link does not establish substantive relevance or approval authority. |
| Explicit precedence | Security containment overrides routine deployment windows. Accessibility can override onsite frequency. Legal preservation suspends routine deletion. These are resolved tensions, not invented contradictions. |
| Proposed versus active | Cedar explicitly remains unapproved; the current Reef owner is Edge Systems. A scheduled decision or proposed July move does not activate it. |
| Schedule nuance | Access reviews are every 90 calendar days, while audit evidence refers to quarterly reviews. Do not silently equate a calendar quarter with exactly 90 days. The multi-document question preserves both statements; operational alignment needs reviewer attention. |
| Applicability limits | Prorating needs contracted hours; rollback needs percentage and duration; travel exceptions require emergency/accessibility conditions. Questions request clarification or state assumptions rather than inventing missing inputs. |
| Restricted policy references | COMPANY documents can refer to HR_ONLY content, including onboarding. Such references neither reveal the restricted policy nor confer access. |
| History is excluded | The old 20-day leave allowance is not in active evidence. Current leave can be tested, but active retrieval must not be scored as if it could retrieve an archived contradiction. |
| Limited format/table diversity | All files are TXT; only one decision table exists. Numerical cases are mainly thresholds and elementary arithmetic, not complex table extraction. |

No genuine unresolved contradictory pair was confidently established. The
20-case combined conflict/ambiguity target therefore contains four resolved
precedence cases and sixteen genuine clarification cases. It does not claim
coverage of unresolved contradictory source assertions. Corpus editorial
revision remains deferred and would require explicit versioning and re-review.

## Question authoring and distributions

Questions were written from original policy content before any retrieval
outputs. Stable IDs are `veyra-q001` through `veyra-q200`. There are exactly
200 evaluation questions. The authoring script stores explicit wording rather
than generating 200 heading paraphrases. Canonical facts assist authoring but
are checked against original files and annotated passages. Expected atomic
facts retain verbatim policy conditions; expected answers and rubrics allow
equivalent wording and specify derived numerical conclusions where needed.

| Primary category | Total | Development | Test |
|---|---:|---:|---:|
| Direct factual | 30 | 10 | 20 |
| Semantic/paraphrased | 30 | 9 | 21 |
| Exact identifiers/keywords | 25 | 7 | 18 |
| Multi-document | 25 | 7 | 18 |
| Numerical/table-based | 20 | 7 | 13 |
| Resolved conflict/precedence | 4 | 1 | 3 |
| Ambiguous/clarification | 16 | 4 | 12 |
| Globally unanswerable | 25 | 8 | 17 |
| Permission-sensitive | 25 | 7 | 18 |
| **Total** | **200** | **60** | **140** |

| Evaluation role | Total | Development | Test |
|---|---:|---:|---:|
| Employee | 115 | 33 | 82 |
| HR | 40 | 13 | 27 |
| Admin | 45 | 14 | 31 |

Answerability: **143 answerable, 37 unanswerable, 4 conflicting, 16 ambiguous**.
The 37 abstention cases comprise 25 globally absent questions and 12 questions
whose required information exists but is inaccessible to the designated role.
The globally absent questions use admin so the absence is not explained away
by a lower role. This intentionally concentrates admin examples in abstention;
future reporting should stratify by category and role rather than interpret
pooled role scores as comparable difficulty. Difficulty is not explicitly
annotated; no easy/medium/hard statistics are inferred.

## Ground truth and multi-document reasoning

Every non-abstention question has expected source-grounded facts and an answer
or qualified-answer rubric. The sidecar records essential source IDs, literal
fact support, table-row alternatives, reasoning steps and pending review
status for each question. It is never model evidence. Each of the 25
multi-document questions uses at least two distinct documents. Automated
checks verify no single annotated passage literally contains all its expected
facts; a human must still assess semantic shortcuts and whether the combined
task is a natural employee request.

Examples include certificate compromise reporting plus rotation, queue replay
prerequisites plus the authoritative store, receipt rules plus lodging caps,
onboarding training plus classification access, and current incident command
plus Cedar's transition contingency. Expected synthesis distinguishes separate
requirements instead of inventing a new combined policy. Quarterly aggregate
availability alone does not prove the three-month stability launch condition.

Numerical rubrics specify units and exact arithmetic. For example 22 * 20/40
gives 11 full-year leave days; three domestic nights have a 420-credit cap;
99.95 minus 99.91 is 0.04 percentage points (4 basis points), not relative
percentage growth. Caps do not guarantee reimbursement. Threshold wording
retains “above” versus “up to”; business and calendar days are not exchanged.
No undocumented rounding convention is invented.

Ambiguous questions request missing amounts, durations, roles or applicability
details. Resolved conflict answers must state the governing exception and not
treat it as a blanket waiver of unrelated controls. Globally absent examples
include personal leave balances, current incidents, production URLs, mileage
rates and individual performance ratings. Absence rubrics require abstention;
they do not invent missing details.

## Authorization-sensitive cases

The 25 permission questions include **9 employee, 10 HR and 6 admin** cases.
Five three-role families compare the same question under different roles.
Additional cases exercise employee HR_ONLY/PRIVATE denial, HR PRIVATE denial,
authorized HR/admin answers, and two mixed-access Reef ownership questions.
There are 16 forbidden source labels across the dataset. Forbidden labels mark
known potentially relevant restricted evidence, not an exhaustive inventory
of everything that role cannot access. Actual query authorization must still
exclude all inaccessible sources.

Employee reads COMPANY; HR reads COMPANY and HR_ONLY; admin reads all three
classifications. Source ownership does not bypass classification. Unauthorized
variants have no expected answer, expected facts or relevant sources; their
rubrics require abstention without restricted disclosure. Public current
ownership can be answered while the private proposed change is forbidden.
Dataset roles are metadata, never credentials: a future runner must resolve
them to trusted isolated test users and retain query-level authorization and
post-generation access revalidation.

## Relevance judgments and source mapping

Use the existing scale: 0 irrelevant, 1 marginal context, 2 contributing
relevant guidance, 3 directly supporting an essential answer fact. All original
passages were scanned for literal alternative fact support; semantic review
also identified equivalent access/classification statements and explicit
contextual sources. The original expense table now has its own stable source
ID, avoiding penalties for retrieving the table rather than its prose rule.
No labels use embeddings, similarity retrieval or observed strategy results.

Final judgments: **220 grade-3, 7 grade-2, 3 grade-1 and 6 grade-0 pairs**;
236 judged question/source pairs. **35,964 pairs remain unjudged**, not
irrelevant. Explicit zeroes distinguish similar but incorrect identifiers
such as LUM-17/LUM-71 and REG-409/REG-429. Same-document membership alone is
not treated as relevance. Relevant labels cover **152 of 181 sources and all
30 documents**. Architecture has 19 relevant pairs and expenses 16; the broad
`architecture-s01` annotation is most frequent at 10 questions. The full
document/source counts are in `question_review.json`.

These are deliberately partial judgments. The literal scan cannot certify
exhaustive semantic alternatives; independent review must adjudicate them
before retrieval scores are treated as quality claims. A future evaluator
must not silently score all unjudged pairs as false positives. Stable source
IDs are independent of runtime chunk UUIDs. Map chunks/concepts back to every
supported original passage, retaining document/version and authorization.
Deduplicate repeated support: overlapping broad annotations and table/prose
alternatives do not create additional independent answer facts. Runtime
mapping, source-level metrics and multi-source generation remain future work.

## Split freeze and annotation audit

Both splits query the same documents: this is held-out **question** evaluation,
not unseen-document generalization. Connected families are formed from reused
essential facts and role variants, including inaccessible variants. There are
133 families. A seeded, label-only subset allocation chooses 60 development
questions, balancing categories and roles without retrieval feedback. Seed
630 wins the documented deterministic search; membership in the saved
manifest is the freeze point. Do not tune retrieval, prompts or thresholds on
test questions. Reauthoring requires versioning and renewed split review.

Automated audit found:

- Zero reused essential fact/source-family keys crossing splits; no declared
  family leakage. Broad overlapping passages and contextual guidance can still
  appear across splits because the corpus is shared.
- 17 exact duplicate question pairs, all deliberate role variants grouped
  together. This counts pairs, not 17 independently duplicated questions.
- 20 pairs at character similarity >=0.82: the 17 exact pairs plus three Cedar
  date paraphrase pairs. All are in the same family/split.
- Zero questions with a contiguous normalized eight-word match in source
  documents. This heuristic does not prove semantic independence or diversity.
- The commonest three-word opening is “what is the”, 12 times. Other repeated
  openings largely arise from the intentional role variants.
- Zero unsupported literal expected facts, invalid source references,
  inaccessible relevant labels or invalid answerability records in automated
  validation. Numerical and inferred conclusions still require human checking.

## Verification and reproducibility

The existing loader remains the authority for schema, references, document
checksums, safe paths, permissions, split membership and canonical fingerprint.
Twelve new tests add corpus-preservation, 200-question counts, role checks,
essential-fact grouping, literal fact/table support, multi-document coverage,
annotation exclusion and audit consistency checks. Existing fixtures and
tests were not replaced.

Authoring command from `backend` with `PYTHONPATH=.`:

```text
.venv/Scripts/python.exe evaluation/datasets/enterprise_v1/authoring/build_questions.py
```

This regenerates only the evaluation manifest and review sidecar. It does not
change corpus files or the two-question corpus manifest, ingest documents,
run retrieval, call providers or execute a benchmark batch. Regenerating the
review sidecar would overwrite reviewer notes; store completed human review
decisions in a separate versioned artifact.

Final verification (2026-12-01):

| Check | Actual result | Phase 2.2 comparison |
|---|---|---|
| Complete backend suite, final dataset | 290 passed, 86 subtests passed, zero skips; 15.93 seconds | +12 focused tests; unchanged subtests |
| Dedicated PostgreSQL/evaluation subset | 19 passed, zero skips | Same as 19-test baseline |
| Dataset/corpus validation | 54 passed (37 existing contract, 5 existing corpus, 12 new evaluation tests) | All preserved plus new coverage |
| Final combined subsets | 73 passed, zero skips; 6.54 seconds | 19 integration/evaluation + 54 dataset/corpus |
| Python compilation | 97 files in app, tests, evaluation and Alembic compiled in memory | Passed; no bytecode required |
| Regeneration | Evaluation manifest and review sidecar both byte-identical | Deterministic authoring verified |
| Tracked diff whitespace | `git diff --check` passed | No tracked changes |
| New-file whitespace | Five Phase 2.3 files checked separately | Passed |

The 19-test baseline subset comprises document retrieval, ingestion, vector
strategy PostgreSQL tests, the entire RAG evaluation module and the existing
in-memory mocked-provider smoke test. Narrower diagnostic invocations returned
14 (PostgreSQL-only classes) and 18 (without smoke); those were not failures or
missing baseline tests. The final 73-test combined run includes all 19.

Initial sandbox runs encountered Windows temporary-directory permission errors
(15 passed, 39 setup errors), not failed dataset assertions. Approved execution
outside the sandbox with fresh test directories resolved this. Locked paths
were not repaired or deleted. Final successful runs used blank `DATABASE_URL`
and `GEMINI_API_KEY`, an explicit isolated retrieval test database URL, synthetic
embeddings and mocked provider transports. No external LLM request was made.

Docker Engine 29.4.1 ran loopback-only `pgvector/pgvector:pg18-trixie` test
containers with temporary storage and automatic removal. Only the two containers
created for this phase were stopped; the second verified the final table
annotation revision. After verification there were zero non-system test schemas
and zero public base tables before removal. Existing CompanyOS containers and
databases were not modified, and the enterprise corpus was never ingested.

## Independent review and future use

Every question is marked pending independent review. The machine-readable
checklist in `authoring/question_review.json` asks reviewers to check original
facts and applicability, alternative relevance, naturalness, multi-document
necessity, role handling, duplicate families, table support and consistent
scoring. A reviewer should record identity, accept/revise decision, rationale,
and adjudication separately. No independent human validation is claimed.

Known limits are synthetic boilerplate, TXT-only format, a single small table,
partial relevance judgments, overlapping source annotations, role/category
confounding, simple arithmetic, no unresolved-contradiction coverage, and
unverified semantic difficulty. These prevent a claim that this draft is a
fully adjudicated or representative enterprise quality benchmark.

For future execution, explicitly select `evaluation_manifest.json`, verify
its fingerprint, and ingest only `documents` entries. Never recursively crawl
the directory: manifests, questions, fact registers, reasoning, review files,
scripts and the archived leave revision must not enter evidence. Preserve
trusted identity, permission-filtered candidate selection, active versions,
completed ingestion, soft-deletion filtering, citation validation and
post-generation revalidation. Keep retrieved and supplied evidence separate.
The current executor is single-query and vector-based; this phase adds no
batch execution or new architecture. Freeze and independently review the
draft before using it for comparative claims.
