# Phase 3.5.2 development-only comparison checkpoint

Branch `feature/rag-benchmark-platform`; HEAD
`3299e83efbf784a63721ab645462890ec370d0cf`.

## Scope and configuration

Existing `veyra-enterprise` dataset v1.1.0, schema 1; manifest SHA-256
`d583f0344bc3b15264d7fb3f304e9abb6ffaba0591cba76edc1fb09d0241773b`;
dataset fingerprint
`99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.
The existing `development` split selected all 60 questions (33 employee, 13 HR,
14 admin), with no limit or filters. Selected-ID SHA-256 is
`b05f19a4a65b0cc42a00787c35c8d312862f5984076d5f8551c7acd7cd4666ee`.
No held-out question was executed or analyzed.

Both runs used retrieval-only mode, final top_k=5, one repetition, the same
manifest and corpus, deterministic `shake256-offline-v1` provider and no live
credentials. Hybrid used vector depth 20, lexical depth 20, RRF k=60 and equal
weights. Exact invocation text is in `vector-command.txt` and
`hybrid-command.txt`; both exits are 0. The runner created and removed its own
disposable PostgreSQL/pgvector container for each run.

## Artifact integrity

- Vector configuration fingerprint:
  `036436def32bf6cccc0a2f6168c2b0f5c51ba848578807346d056188c6a94fdb`.
- Hybrid configuration fingerprint:
  `d2a62a5b733972ae0c5faba4b27bcf5f167e46195f38ae84972dc038eb2cf68b`.
- Vector raw artifact SHA-256:
  `2111cd8598a82a8d47ab102455feaa75037ee0a67ab796729f75488645529ba0`.
- Hybrid raw artifact SHA-256:
  `7ed3acc15951b14ec0d1e9070b86026d7b9ede63d980da80c20e1c498cf30e78`.
- Full hybrid retrieval/executor module checksums are in `comparison.json` and
  the hybrid `run.json`. Both runs share the same tracked Git diff hash,
  evaluator code hashes, metric configuration, source checksums and stable
  document/source/chunk mapping. Runtime document/version UUIDs are deliberately
  excluded from that equality check.
- Both schema-v2 artifacts completed 60/60 successful attempts with zero
  failures/skips, no conversation/message rows, and no component diagnostics
  serialized. Both evaluation CLIs exited 0 and reported `verified_safe`:
  zero forbidden, inaccessible or unverifiable retrieved/supplied events.

## Frozen metric comparison

All values below are question-macro means from the existing evaluator. Delta is
hybrid minus vector. Known-source recall, candidate precision and MRR have the
same 50 defined questions; 10 have no applicable known-relevant score.

| Metric | Vector | Hybrid | Absolute delta | Defined N |
|---|---:|---:|---:|---:|
| Known-relevant source recall@5 | 0.086667 | 0.146667 | +0.060000 | 50 |
| Candidate precision@5 | 0.024000 | 0.040000 | +0.016000 | 50 |
| Candidate MRR@5 | 0.059000 | 0.119000 | +0.060000 | 50 |
| Candidate hit@5 | 0.120000 | 0.180000 | +0.060000 | 50 |
| Candidate DCG@5 | 0.468970 | 0.958970 | +0.490000 | 50 |
| Candidate judgment coverage@5 | 0.020000 | 0.033333 | +0.013333 | 60 |

Candidate recall@5 and nDCG@5 remain undefined under the frozen evaluator.
Judged-only precision is 1.0 in both runs, but its denominators differ (6 versus
9 questions), so it is not a paired quality gain. Unjudged candidates average
4.900000 versus 4.833333 of five. Citation correctness and abstention accuracy
are not measured in retrieval-only mode.

Per-question comparison criterion: known-relevant source recall@5 from verified
stable source IDs, with a win/loss when hybrid minus vector is positive/negative.
Among 50 defined pairs: **3 hybrid wins, 47 ties, 0 losses**. Ten other pairs
are undefined and excluded from ties. The wins are `veyra-q141` and
`veyra-q144` (ambiguous, employee) and `veyra-q199` (permission-sensitive, HR),
each improving source recall from 0 to 1. No development question degraded on
this criterion. See `comparison.json` for per-question stable gained source IDs
and all category strata. The ambiguous category has only four questions; the
permission-sensitive category has seven, of which five have defined recall.

## Cost and interpretation

Mean retrieval latency: 4.685 ms vector versus 42.832 ms hybrid (+38.147 ms).
P50: 4.524 versus 41.482 ms; P95: 5.699 versus 52.531 ms. Mean executor total:
10.702 versus 49.205 ms (+38.504 ms). Corpus preparation was 44.465 versus
47.144 seconds, excluding container startup. These are sequential local offline
measurements, not production performance; no latency uncertainty estimate is
available from one run per strategy.

The deterministic provider generated inputs for 60 corpus chunks and 60
successful queries in each run; no external provider was constructed or called.
The offline artifacts do not record provider request counters. This provider is
not a semantic embedding quality proxy. Relevance judgments are sparse and
await independent review; no real LLM generation, citation or abstention quality
was measured. Keep 20/20/60 as a provisional reproducible configuration. Do not
freeze it for held-out evaluation until the final protocol and compatible
embedding snapshot are approved. No parameter tuning occurred.

`compare.py` only reads saved development artifacts and writes `comparison.json`.
It checks matched questions, corpus, configuration, evaluator hashes, security,
final top_k and source provenance before computing differences. It never loads
the manifest or held-out questions. Earlier Phase 3 artifacts remain untouched.

Final cleanup: Docker Engine 29.4.1; zero remaining `companyos-benchmark`
containers; isolated `companyos_test` pgvector 0.8.7 database has zero residual
test schemas and 13 existing public baseline tables. `cleanup.exit` records all
three checks exiting 0. Authorized-host `git status` and `git diff --check`
exited 0, with empty stderr and no whitespace findings (`git.exit`). The new
comparison, run and evaluation directories are untracked and preserved. No
source code, dataset or manifest was changed in Phase 3.5.2; no full backend
regression was run. Phase 3.5.2 is complete for this offline development-only
comparison. Phase 3.5.3 may proceed with protocol review, but the held-out
evaluation is not yet approved by these deterministic results.
