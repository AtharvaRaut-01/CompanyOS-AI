# Phase 3.5.3d.2b — three-way semantic development comparison

**PASS.** Completed 2026-12-05 on `feature/rag-benchmark-platform`, baseline
HEAD `3299e83efbf784a63721ab645462890ec370d0cf`. Each strategy completed
60/60 development questions, with zero failed or skipped executions. Each
existing evaluator invocation reported `verified_safe`. No live provider call,
held-out evaluation, tuning, runtime change, dataset/judgment change, production
activation, commit, push or full regression occurred.

## Preflight and exact commands

`experiment.py` is a local orchestration script invoking the existing benchmark
CLI and evaluator. It checked the canonical dataset fingerprint, complete
development selection, 60 document/query snapshot identities, corpus and query
fingerprints, complete build report, model/dimensions and replay. Docker Engine
29.4.1 and the existing `companyos_test` PostgreSQL/pgvector 0.8.7 instance on
port 55432 were available. All new output directories were initially absent.
DATABASE_URL, GEMINI_API_KEY and GOOGLE_API_KEY were blank in the experiment
and child environments. Snapshot replay has no live fallback.

The historical compatibility exception was inspected and exercised. It accepts
only manifest SHA-256
`26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`
and changes only the expected runner hash to
`0d55058e6a0203d97b7fa6a5679bb86ad24a5b3aa828a4d338d35d42255430f6`.
All other dependencies and input, corpus, model and vector checks still run.
No compatibility exception was broadened.

From `backend`, exact benchmark arguments were:

```powershell
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase35-threeway-vector-20261205 --split development --strategy exact_pgvector_cosine --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase35-threeway-and-20261205 --split development --strategy hybrid_vector_lexical_rrf --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1 --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase35-threeway-or-20261205 --split development --strategy hybrid_vector_lexical_or_rrf_v1 --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1 --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60
```

Each evaluator used `.venv/Scripts/python.exe -m evaluation.evaluate_benchmark
--run <run-directory>/run.json --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json
--output <run-directory>-evaluation`. Exact executable paths and arguments
are in `*-command.txt` and `*-evaluation-command.txt`; exits and wall times are
in `exits.json` (all six exits 0). `experiment.exit.txt`, `compare.exit.txt`
and `diagnostics.exit.txt` are also 0.

Configuration fingerprints:

- Vector: `7f738c28c3bf0c6139b384b3907a960e77432e9042f49b1ba810bf44c2ae4f06`
- AND: `69d04f4c4fb1803333e990cc8a642fde230e31ec308260184f1048e60a67cdf3`
- OR: `03c3006dc76df41a6a7308d413d94038043a5c9a86cce33cbedd8013fbd4e790`

All current implementation checksums are preserved in raw artifacts and
`comparison.json`. Source bytes stayed fixed through the experiment.
Before OR execution/interpretation, both new vector and AND runs reproduced
all 60 original ordered top-five rankings by dataset document/version/chunk
identity. Reproduction records are `vector-reproduction.json` and
`and-reproduction.json`. No mismatch was found.

## Frozen metrics and paired comparisons

Primary metric: paired question-macro known-relevant source recall@5, using
complete verified coverage of stable source IDs. Common denominator: **50**.
The same 10 questions are undefined/excluded: 8 unanswerable and 2 permission
sensitive. They are not counted as ties. There are no failed executions to
exclude. `comparison.json` lists excluded development IDs and paired values.

| Metric | Vector | AND hybrid | OR hybrid | OR minus vector/AND | Relative difference |
|---|---:|---:|---:|---:|---:|
| Known-source recall@5 | 0.933333 | 0.933333 | 0.970000 | +0.036667 | +3.9286% |
| Candidate precision@5 | 0.236000 | 0.236000 | 0.244000 | +0.008000 | +3.3898% |
| MRR@5 | 0.775000 | 0.775000 | 0.886667 | +0.111667 | +14.4086% |
| Hit@5 | 0.940000 | 0.940000 | 0.980000 | +0.040000 | +4.2553% |
| DCG@5 | 6.559868 | 6.559868 | 7.310355 | +0.750488 | +11.4406% |
| Complete relevant sources, mean | 1.340000 | 1.340000 | 1.380000 | +0.040000 | +2.9851% |
| Partial relevant sources, mean | 0.020000 | 0.020000 | 0.020000 | 0 | 0% |

The above use 50 defined questions. Across all 60 questions, judged candidate
fraction is 0.200000 / 0.200000 / 0.206667; mean unjudged candidate count is
4.000000 / 4.000000 / 3.966667. Judged-only precision is 0.989362 on 47
defined questions for vector/AND and 0.989796 on 49 for OR; these differing
denominators must not be treated as a paired improvement. Candidate recall,
nDCG, essential-source coverage and fact coverage remain undefined. No
generated-answer, citation or abstention correctness is measured.

| Primary recall comparison | Wins | Ties | Losses | Undefined |
|---|---:|---:|---:|---:|
| OR versus vector | 3 | 46 | 1 | 10 |
| OR versus AND | 3 | 46 | 1 | 10 |
| AND versus vector | 0 | 50 | 0 | 10 |

Category recall changes (vector and AND are equal): conflict 0.666667 to 1.0
(one question); permission sensitive 0.6 to 1.0 (5 defined of 7, two wins);
exact identifier 1.0 to 0.928571 (7 questions, one loss). Direct fact (10),
semantic paraphrase (9), multi-source (7) and numerical (7) remain at 1.0;
ambiguous (4) remains 0.75. All unanswerable questions remain undefined.
Category samples are small and are not independent evidence of general gains.

Development examples:

- `veyra-q132`, admin conflict: recall 2/3 to 1.0; gains catalog-s05.
  `catalog/2/1` moves from vector rank 7 to fused rank 4 with lexical rank 3.
- `veyra-q191`, employee permission sensitive: recall 0 to 1.0; gains
  catalog-s05. The same chunk has vector rank 7, lexical rank 1, fused rank 2.
- `veyra-q192`, HR permission sensitive: the same recall gain and chunk ranks.
- `veyra-q061`, employee exact identifier: recall 1.0 to 0.5; loses
  architecture-s01. `architecture/2/0` was vector rank 5 but lexical rank 17
  and falls outside final top-five. This is a demonstrated ranking regression.
- `veyra-q147`: OR lexical finds classification-s05 beyond vector top-five,
  but fusion does not recover it; recall remains zero.

All three recall wins involve the **same source**, catalog-s05; they must not
be presented as three independent new source discoveries.

## Lexical/fusion diagnostics

`diagnostics.py` reused existing disposable database preparation and executor,
with Gemini client creation blocked. Both branches and RRF were observed 60
times per hybrid variant. Diagnostics reproduced each saved hybrid final
ranking. Independent exact-rational RRF calculations checked all final ranks
and scores. Existing evaluator security checks passed for observed lexical,
vector top-five and fused candidates. Only stable identities and source IDs,
not evidence text, were saved in the internal local `diagnostics.json`.

| Measure | AND | OR |
|---|---:|---:|
| Questions with nonempty lexical pool | 3 | 60 |
| Lexical count mean / median | 0.066667 / 0 | 17.166667 / 20 |
| Total lexical candidate occurrences | 4 | 1,030 |
| Questions with overlap | 3 | 60 |
| Dual RRF contributions / overlap occurrences | 4 | 704 |
| Lexical outside vector top-20 occurrences | 0 | 326 |
| Questions with lexical outside vector top-20 | 0 | 56 |
| Questions with known lexical sources beyond vector top-five | 0 | 4 |
| Top-five ordering changes versus vector | 0 | 59 |
| Top-five membership changes versus vector | 0 | 55 |
| Final candidates outside vector top-20 | 0 | 1 |

Candidate count distributions: AND `{0:57, 1:2, 2:1}`; OR
`{4:3, 6:2, 8:3, 9:2, 10:1, 11:1, 14:1, 15:1, 16:1, 18:1, 20:44}`.
Both vector pools contain 20 candidates per question (1,200 total).
Mean component overlap per question is 0.066667 versus 11.733333.

OR's increased coverage provides measurable known-source and ranking gains,
primarily by promoting candidates already in the vector top-20. It also
causes a known-source loss and extensive changes among sparsely judged
candidates. Unjudged candidates cannot be described as confirmed noise or
irrelevance. Four OR questions change ordering without changing membership;
one retains the entire ordered top-five. More coverage alone is not proof
of better final evidence for every query.

## Latency, safeguards and preservation

| Offline latency (ms) | Vector | AND | OR |
|---|---:|---:|---:|
| Retrieval mean | 3.455 | 35.430 | 52.841 |
| Retrieval p50 | 3.409 | 33.916 | 50.312 |
| Retrieval p95 | 3.896 | 41.487 | 68.168 |
| Executor total mean | 8.084 | 39.446 | 57.173 |
| Executor total p50 | 7.785 | 38.751 | 54.620 |
| Executor total p95 | 10.382 | 45.561 | 72.227 |

These sequential isolated runs are preliminary, not production performance
estimates. Each benchmark locally replays 60 document and 60 query embeddings;
external embedding requests are **zero for all three**. Diagnostics also make
zero external requests. No generation-model call or token usage is measured.

All evaluator reports have zero forbidden, inaccessible and unverifiable
retrieved/supplied events. All three runs use the same 60 development IDs,
corpus, snapshot hashes, model, 768 dimensions, prepared-input bindings and
metric definitions. Shared configuration equality is asserted apart from
strategy-specific metadata. Candidate diagnostics are not exposed through APIs.

Dataset fingerprint:
`99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.
Corpus fingerprint:
`5b652fe9240d43c5ae5f8b60f8ac6eda04e573e860cb986aa2ba69aaabda616d`.
Question-set fingerprint:
`dbed7967292b094ba14050fac350f8bf4a5630e270bbe855e863a7b44eac5f96`.
Manifest and SQLite hashes remain respectively
`26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`
and `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`.
Historical embedding-cache hash remains
`6a62650c26efab09f95ba2b31eadd112cbeb64573d02a4cb74045e3ab5b2fc0e`.
Forty preserved files (original run/evaluation/comparison artifacts, dataset
manifest, snapshot and cache) match their pre-experiment hashes.

Zero residual test schemas remain in `companyos_test`, and zero disposable
benchmark containers remain (`verification.json`, `docker-cleanup.txt`). Raw
artifacts and evaluator reports remain in the three new run directories and
their `-evaluation` siblings. All results, paired differences, categories,
configuration and implementation fingerprints are in `comparison.json`.
Authorized-host Git results are in `git-checks.txt`; only new local experiment
files were written during this phase.

## Recommendation and boundary

Carry OR hybrid 20/20/60 forward as the provisional experimental candidate
for independent development judgment review, retaining vector as the control
and AND as the historical comparison. There is a small measured recall gain,
an MRR gain and one exact-identifier regression, with gains concentrated on
one source. Review the gains, the loss, and pooled unjudged candidates before
choosing a final preferred configuration. No parameters were tuned and no
configuration was frozen here. Independent judgment review is ready; held-out
execution and production activation remain outside this experiment.
