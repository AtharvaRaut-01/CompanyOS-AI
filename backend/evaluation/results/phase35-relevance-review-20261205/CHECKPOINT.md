# Phase 3.5.3d.3a — blinded development relevance review preparation

**PASS: prepared, not annotated.** Date: 2026-12-05. Branch
`feature/rag-benchmark-platform`; baseline HEAD
`3299e83efbf784a63721ab645462890ec370d0cf`.

## Reviewer and authorization

User-confirmed reviewer: **companyos-reviewer-001, Atharva Raut**. Approved
Admin scope covers all 60 development questions, synthetic Veyra COMPANY,
HR_ONLY and PRIVATE documents, pooled saved evidence and required context.
He is the project developer and designated human adjudicator, **not an
independent external reviewer**. Identity/access authorization is based on the
user's explicit attestation, not a new production database login or external
identity check. No real company data, production DB access, credentials,
held-out records or external transfer is included.

Reviewer Admin scope was checked before evidence packaging, and every source
and chunk was also checked against its question's original role. Employee
questions contain only COMPANY; HR questions contain COMPANY/HR_ONLY; admin
questions permit all three. Explicit forbidden source IDs are excluded. A
classification violation, forbidden overlap or unverifiable mapping aborts
preparation rather than becoming a relevance label. No such failure occurred.

## Existing semantics preserved

Contracts: `benchmark_dataset.py`, `benchmark_metrics.py`,
`benchmark_retrieval_evaluator.py`; documentation: DATASET_CONTRACT.md,
EVALUATION_DATASET.md, RETRIEVAL_METRICS.md and METHODOLOGY_FREEZE.md.
Grades are 0 explicitly irrelevant, 1 marginal context, 2 contributing relevant
evidence, 3 directly supporting/essential evidence. The relevant threshold is
2; missing labels remain unjudged. Same-document membership does not imply
relevance. Question-role ineligibility is a security finding, not grade 0.

Relevance applies to full stable annotated sources. Chunk coverage unions
verified character intervals within the same source/document/version; complete
continuous coverage earns full source credit, partial coverage stays partial.
Candidate grade is the maximum grade among completely covered judged sources;
overlapping support does not expand candidate ranks or create independent facts.
Source recall is against known positives, not exhaustive corpus relevance.
Candidate recall/nDCG and formal fact/essential coverage remain undefined.
Unanswerable questions have no ordinary positive ground truth and are excluded
from ordinary relevance means by the existing reporter. All 60 development
questions remain reviewable without showing their old answerability labels.
Unexpected support, ambiguity or applicability changes must be flagged for
adjudication, not forced to agree with previous categories.

## Pool construction and workload

The local `prepare_review.py` read only saved three-way development artifacts
and canonical corpus files. It reverified exact chunk text hashes, source
alignment, document/version relationships and role permissions using the
existing saved-row verification logic. There was **no retrieval execution**,
database query or provider call. Question records were filtered to development
before individual schema validation/use; held-out wording and labels were not
inspected, copied or used. The whole manifest byte hash was verified against
the prior experiment's preserved checksum without reviewing held-out entries.

Each strategy contributes exactly 300 top-five candidate appearances. The
900 appearances deduplicate to 388 question/chunk pairs (512 duplicates removed)
by stable document/version/ordinal/exact chunk-text hash, independent of runtime
UUID. All source overlaps, including partial and broad annotations, are retained.

| Work item | Count |
|---|---:|
| Development questions | 60 |
| Source-overlap appearances across retrieved candidates | 3,674 |
| Unique question/source pairs from candidate union | 1,517 |
| Duplicate source-overlap appearances removed | 2,157 |
| Extra known-positive pairs with no source intersection in union | 0 |
| Same-document neutral context source pairs | 491 |
| Final unique question/source review pairs | **2,008** |
| Previously judged / unjudged pairs | **76 / 1,932** |
| Unique question/chunk context records | 388 |
| Chunks without source intersections | 0 |
| Prior known-positive pairs not completely covered by any run | 1 |

All known-relevant sources are included in full, regardless of whether any
strategy retrieved them completely. The one incompletely retrieved known
positive already intersects a pooled chunk and therefore needs no extra source
ID added. Existing grades are stored only in a separate restricted file.

Neutral context includes all permitted source annotations from the same
documents as mandatory pooled/known-positive sources. This prevents an unlinked
source from uniquely revealing that it was added because of a prior positive
label. Context additions receive no labels and are treated uniformly. The
pool is architecture-neutral but not exhaustive over all corpus sources for
every question. Its source-pair workload differs from candidate judgment
coverage because each chunk can overlap several source annotations.

| Category | Questions | Source pairs | Previously judged | Unjudged |
|---|---:|---:|---:|---:|
| Direct fact | 10 | 314 | 13 | 301 |
| Semantic paraphrase | 9 | 288 | 9 | 279 |
| Exact identifier | 7 | 247 | 11 | 236 |
| Multi-source | 7 | 204 | 17 | 187 |
| Numerical | 7 | 219 | 11 | 208 |
| Conflict | 1 | 30 | 3 | 27 |
| Ambiguous | 4 | 152 | 7 | 145 |
| Unanswerable | 8 | 296 | 0 | 296 |
| Permission sensitive | 7 | 258 | 5 | 253 |

Role distribution is 33 employee, 13 HR and 14 admin questions. Planning only:
at 1–3 minutes per source pair, first-pass grading is **33.5–100.4 hours**,
plus familiarization, chunk/mapping checks and adjudication. Sources contain
347,025 words with repeated context; chunk records contain 252,631 words with
repeated/overlapping context. These counts are not additive unique reading
volume. Actual effort depends on reuse of familiar document context and review
depth. No annotation-time measurement or new relevance assignment occurred.

## Package and blinding

Hand off **only BLINDED_REVIEW.zip or the reviewer directory**:

- `reviewer/INDEX.md`: randomized navigation to 60 human-readable question pages.
- `reviewer/INSTRUCTIONS.md`: grades, role limits, coverage, completion and lock rules.
- `reviewer/blinded_records.jsonl`: question text/role, full source passages,
  document title/version/classification/checksum/location, source boundaries,
  chunk text/hash/boundaries and source/chunk relationships.
- `reviewer/blank_judgments.jsonl`: 2,008 pending, null-grade source-pair forms.
- `reviewer/blank_context_notes.jsonl`: 388 pending chunk-context forms for
  missing context, mapping issues or possible support outside current annotations.
- `reviewer/manifest.json`: dataset/artifact/pool fingerprints and file checksums.

Question, source, pair, document and chunk review IDs are opaque deterministic
HMAC identifiers. Question, source, chunk and template order is deterministically
randomized using a fixed seed held only in the coordinator mapping. No strategy
identifier, original rank, score, win/loss, old answerability/category, expected
answer, rubric, old grade or judged/unjudged status appears in blind records.
Original stable identities and all 900 strategy memberships remain in
`restricted/identity_and_strategy_mapping.json`. Prior development labels and
context are separately in `restricted/existing_labels.json` and
`restricted/development_question_context.json`. Full instructions for discrepancy
review are `restricted/COORDINATOR_PROCEDURE.md`; authorization and workload
records are beside them.

The restricted directory is a **procedural**, not OS-enforced access boundary.
The same local project account can reach the original data. Distribute only
the blinded archive; do not hand off the package root, restricted files,
preparation scripts, logs or this checkpoint as first-pass annotation material.
Prior developer knowledge of results cannot be removed by file blinding.
No independent external review or completed human annotation is claimed.

## Review, adjudication and later evaluation

1. The designated reviewer works from a fresh template copy, confirms
   question-role eligibility, records an integer grade, quote, rationale and
   uncertainty/context findings, and hashes/locks the blind first pass.
2. A second separately authorized reviewer may be appointed for independently
   conducted annotation, without access to first-pass labels or mappings.
   Model assistance requires separate authorization and a fresh context with
   only permitted blinded evidence; it is not independent human review. This
   implementation agent assigned no labels and made no external calls.
3. Only after first-pass lock release prior labels for discrepancy discussion.
   Adjudicate from text/version/applicability and record reviewer identity,
   assistance disclosure, initial decisions, accepted changes and rationale.
4. Escalate permission, provenance, source-boundary and answerability issues
   separately. Do not fabricate new sources, silently fill missing grades with
   zero, or regenerate canonical authoring files.
5. A later approved change requires a new dataset version/fingerprint and a
   traceable development-only revision applied equally to all strategies.
   Existing evaluator artifacts bind the old fingerprint: plan an explicitly
   approved migration/re-evaluation adapter or matched reruns; never rewrite
   fingerprints simply to bypass validation. Address snapshot compatibility
   explicitly. Preserve original and revised metrics, undefined handling and
   common denominators. No such revision or re-evaluation ran here.

## Integrity and readiness

Dataset fingerprint:
`99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.
Composite review-pool fingerprint (stable source bounds, stable chunk identities,
question text hashes and dataset fingerprint):
`dcd802c0587038ebe92fa673f63aaffcb2e0e16f900e5926a9bf6ed5f32972ac`.
Named artifact hashes are coordinator-only; sorted anonymous artifact digests
appear in the reviewer manifest. Reviewer files and the blinded archive are
checksummed in the local package manifest. The source-only provisional digest
in prepare.log was superseded by the composite digest above before handoff.

Preparation and rendering exits were 0. Every template remains pending/null;
every candidate occurrence maps to its deduplicated chunk; every required source
pair is present; all permission and mapping checks passed. Inputs, snapshots,
cache and original artifacts are hash-preserved. No canonical file or runtime
source was changed, and no commit/push or full regression occurred. Readiness:
**ready for the designated human's blinded first pass**. Independent external
review, final adjudication and any protocol/configuration freeze remain pending.
