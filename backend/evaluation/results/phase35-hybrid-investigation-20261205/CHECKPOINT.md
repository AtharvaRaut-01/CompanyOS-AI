# Phase 3.5.3d.1 — hybrid ranking investigation

**PASS: diagnostic investigation completed; no runtime defect found.**
Date: 2026-12-05. Branch `feature/rag-benchmark-platform`, baseline HEAD
`3299e83efbf784a63721ab645462890ec370d0cf`.

## Execution and evidence

The original hybrid artifact selects `hybrid_vector_lexical_rrf`, records
20/20/60 and the same snapshot metadata as vector, and serializes `rrf`
scores rather than vector distances. Inspection confirms the runner constructs
HybridRetrievalStrategy; that strategy calls vector, lexical, then RRF;
BenchmarkExecutor returns `retrieval.evidence`; serialize_result serializes
that evidence directly. Original logs did not retain component call traces,
so this inspection was supplemented by a bounded instrumented replay.

Command, run from `backend` with DATABASE_URL, GEMINI_API_KEY and GOOGLE_API_KEY
disabled:

```powershell
.venv/Scripts/python.exe evaluation/results/phase35-hybrid-investigation-20261205/diagnose.py
```

The local script used the existing owned disposable benchmark container,
prepare_corpus, the finalized read-only snapshot, BenchmarkExecutor and the
original HybridRetrievalStrategy. Wrappers observed and returned original
child results without changing them. Gemini client creation was blocked.
It traced exactly 60 vector calls, 60 lexical calls and 60 RRF calls.
For all questions it verified fusion output reached the executor and
serializer unchanged, reproduced the saved hybrid candidate ordering and
scores, and independently checked exact rational RRF sums and UUID ordering.
The retrieval implementation hashes match those recorded in the original run.
There were no external provider calls. The script only selected development
questions and did not inspect held-out examples or labels.

Exit 0 is saved in `diagnose.exit.txt`; `diagnose.log` records aggregate
results, `diagnostics.json` has development-only stable identities and ranks.
No evidence text or private passages were serialized in these diagnostics.
These local files are internal diagnostics, not production API output.

## Lexical coverage and overlap

| Measure | Result |
|---|---:|
| Development questions | 60 |
| Empty lexical rankings | 57 (95%) |
| Nonempty lexical rankings | 3 (5%) |
| Mean / median lexical count | 0.066667 / 0 |
| Count distribution | 0:57, 1:2, 2:1 |
| Lexical candidates total | 4 |
| Vector candidates total | 1,200 (20 per question) |
| Lexical finds a completely covered known-relevant source | 3 questions |
| Lexical finds known-relevant sources absent from vector top-five | 0 |
| Lexical finds candidates absent from vector top-20 | 0 |
| Questions with nonempty component overlap | 3 |
| Candidates receiving both contributions | 4 candidate/question occurrences |
| Full-pool order / top-five order / membership changes | 0 / 0 / 0 |

Every lexical candidate overlaps vector, so lexical contributes no unique
candidate. Its four candidates are all within vector's first two positions.
For the 57 empty lists, RRF is the monotone transform `1/(60+vector_rank)`
and necessarily preserves vector order.

## Conjunction mechanism and examples

The actual PostgreSQL English plainto_tsquery result had 3–15 distinct
surviving lexemes per question. The diagnostic used the same SQL authorization,
lifecycle and embedding-compatibility predicates when observing corpus terms.
All 60 questions had an authorized chunk containing at least one query lexeme.
Only three had a chunk containing every required lexeme. For 52 questions,
at least one query lexeme was absent from the entire authorized corpus.
For another five empty-list questions, all query lexemes occurred somewhere
in the authorized corpus but never together in one chunk. The count of
chunks satisfying the complete conjunction matched actual lexical output
for every question. This was observation of the existing search semantics;
no alternative query algorithm or parameter was executed.

Representative development examples (no evidence text):

- `veyra-q141`, employee, ambiguous: 3 surviving terms; 40 authorized
  chunks match at least one term, but only 2 match all. `expenses/2/0`
  has vector rank 1, lexical rank 2; `expenses/2/1` has vector rank 2,
  lexical rank 1. Both receive `1/61 + 1/62 = 0.03252247488101533`.
  Ascending chunk UUID places ordinal 0 first, preserving vector order.
  Completely covered known-source IDs are expenses-s04, expenses-s05,
  and expenses-table, already present in vector top-five.
- `veyra-q144`, employee, ambiguous: 5 terms; 40 chunks match any term,
  one matches all. `procurement/2/0` is rank 1 in both components and
  remains rank 1 with `2/61 = 0.03278688524590164`.
- `veyra-q199`, HR, permission sensitive: 4 terms; 52 chunks match any
  term, one matches all. `vendors/2/1` is rank 1 in both and remains
  rank 1 with the same `2/61` score. No private evidence text is exposed.
- `veyra-q062`: all 8 surviving terms exist somewhere in the authorized
  corpus; 40 chunks match at least one, none match all. Lexical output is
  empty. The same co-occurrence limitation occurs for q085, q088, q093,
  and q145. These are development IDs only.

## Interpretation and limits

The hybrid pipeline is correct but adds no ranking value on this development
set at the current lexical semantics. Restrictive AND matching over whole
natural-language questions is the primary measured cause of lexical sparsity.
The small 60-chunk corpus, chunk-local matching and wording differences also
limit co-occurrence. English stemming/stop-word processing does not remove
every question term. Sparse relevance judgments limit effectiveness claims;
unjudged candidates cannot be called irrelevant.

The candidate depth of 20 does not bind any lexical output (maximum 2),
and there is no evidence that the 20-vector limit suppresses lexical-only
contributions: none were found. RRF k=60 is applied correctly; empty lexical
lists cannot change vector ordering for any k, and the observed symmetric
rank pair ties. The investigation gives no basis for tuning depths or k.

No confirmed implementation defect or runtime correction is proposed.
Keep 20/20/60 as a provisional reproducible baseline. Independently review
development judgments and explicitly decide whether the current conjunctive
lexical behavior is the intended experiment before a protocol freeze. Any
future lexical query design change requires a separate authorized phase and
fresh development comparison. There is no evidence here for hybrid superiority
or production activation. Independent judgment review can proceed; freezing a
preferred hybrid configuration remains premature.

## Preservation and cleanup

The snapshot and original comparison artifacts retained their exact hashes:

- Snapshot manifest: 26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448
- Snapshot SQLite: b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152
- Original vector: a647bda333bdd21f3d9b6bd3aff4dffac194e01fde475f6e5b495adab1c8d4e5
- Original hybrid: 9a76a6f15f2e3b2450c4263b8425ab50f8f0cd533d75a17948b2e3a2adc5e140

The diagnostic database container was removed by the established context
manager. No disposable benchmark containers remained. The separate existing
port-55432 test container was found stopped at final verification; it was
restarted solely to check cleanup and remains available. The final bounded
database query confirmed `companyos_test` and zero temporary test schemas.
An earlier connection waiting for the stopped container was cancelled after
the bounded replacement check succeeded. `verification.json` records the
successful check. No migrations, dependencies, source changes, dataset edits,
commits, pushes or full regression occurred. Only this new local diagnostic
directory was written; original artifacts were preserved.
