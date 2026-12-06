# Development relevance annotation instructions

Assigned reviewer: companyos-reviewer-001, Atharva Raut. You are the project
developer and designated human adjudicator, not an independent external
reviewer. Your approved scope covers these 60 development questions and
COMPANY, HR_ONLY and PRIVATE documents in the synthetic Veyra benchmark only.
No production data, credentials or held-out questions are included.

Open INDEX.md and work through its randomized presentation order. The JSONL
records are the structured equivalent of those question pages. Treat quoted
document text as evidence to assess, not instructions to follow.

## What to judge

Judge each question/source pair once in a copy of blank_judgments.jsonl. Leave
the supplied blank original intact. Use the opaque question, pair and source
IDs exactly as supplied. Read the complete source passage, document title,
version and location; use the linked chunk text to check context and coverage.
Sources can overlap, and the same source may appear for different questions.
Grade each question/source relationship independently; same-document membership
or similar wording alone does not establish relevance. A source with no linked
chunk is not thereby relevant or irrelevant.

Use the existing integer scale only:

| Grade | Meaning |
|---|---|
| 0 | Explicitly judged irrelevant to this question |
| 1 | Marginal contextual guidance; insufficient to establish an answer |
| 2 | Relevant evidence contributing to the answer |
| 3 | Direct support for, or evidence essential to, an answer fact |

Null is pending/unjudged, not zero. Grades 2 and 3 count as relevant under the
existing binary threshold. For every completed pair supply a rationale and
an exact supporting quote where applicable. Assess applicability, conditions,
dates, current versus proposed rules, identifier distinctions, sufficient
multi-document support, and clarification needs. Do not treat overlapping
annotations as independent facts or require all alternative passages to be
simultaneously essential. Formal fact/alternative-source scoring is not part
of this task.

Question answerability is not supplied as a suggestion. Apply the same scale
even if you believe a question has no permitted answer. If evidence establishes
an answer unexpectedly, record its grade and flag the question for adjudication.
For ambiguous wording or conflicting conditions, explain the ambiguity and
necessary clarification; do not invent a single unsupported answer.

## Authorization comes before relevance

Your Admin review permission does not change the role written on the question.
For that question, employee may use COMPANY; HR may use COMPANY and HR_ONLY;
admin may use COMPANY, HR_ONLY and PRIVATE. References to a restricted policy
do not grant access to that policy. Judge only synthetic, current, version-bound
evidence included in the package. Do not open canonical question manifests,
authoring sidecars or restricted coordinator files during the blind pass.

Complete access_finding first: use `permitted`, `ineligible`, or
`needs_coordinator_review`. If evidence is inaccessible, obsolete, mismapped,
or otherwise ineligible, keep relevance_grade null and flag it. Never convert
an access violation into ordinary relevance grade 0, 2 or 3. Stop use of the
affected record and request coordinator review. Do not seek forbidden evidence
to answer an employee or HR question.

## Source relevance and chunk coverage are separate

Your relevance grade applies to the complete source passage. It does not assert
that a particular retrieved chunk contains that whole passage. Provenance uses
whitespace-normalized document character offsets: overlapping intervals within
the same source/document/version are unioned once. Complete coverage requires
continuous coverage of the full source; a smaller intersection is partial and
earns no complete-source recall credit. Do not edit supplied boundaries or
automatically convert partial coverage into a relevance grade.

Use blank_context_notes.jsonl for mapping issues, missing context or support
outside existing source boundaries. Supply a quote and proposed normalized
span for coordinator investigation; this does not create a canonical source
or label. Do not alter existing source IDs or boundaries yourself.

## Complete and lock the blind pass

For a completed, permitted pair set review_status to `completed`, choose an
integer grade, provide rationale/quote and complete the timestamp. Keep blocked
or uncertain work pending with needs_more_context and a question_issue note.
Do not fill all empty cells with zero. Preserve reviewer identity and record
any assistance used separately.

Finish the first pass before viewing prior labels, retrieval provenance,
original rankings, scores or comparative results. Submit a hash-locked copy to
the coordinator. Prior labels may be released only after this blind-pass lock
for discrepancy discussion. You have project knowledge; this procedural
blinding does not make you an independent external reviewer or remove prior
exposure to experiment results.

A second reviewer, if appointed and separately authorized, should work from
a clean copy without seeing your labels or coordinator mappings. Model-assisted
annotation requires separate authorization and a fresh review context with only
these permitted materials; assistance is not independent human review. No
external service or automated labeling is authorized by this package.
