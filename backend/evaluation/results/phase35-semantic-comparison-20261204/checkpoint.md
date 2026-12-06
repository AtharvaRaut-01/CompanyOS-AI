# Phase 3.5.3c — paired semantic development retrieval comparison

**Verdict: PASS for the controlled offline comparison.** Branch
`feature/rag-benchmark-platform`; HEAD
`3299e83efbf784a63721ab645462890ec370d0cf`. No live Gemini call,
held-out execution, dataset/judgment edit, parameter tuning, production
activation, commit or push occurred. No backend full regression was run.

## Preflight and exact execution

Preflight (`preflight.py`, `preflight.json`, exit 0) verified Docker Engine
29.4.1; isolated `companyos_test` PostgreSQL with pgvector 0.8.7 on port
55432; complete snapshot build report; read-only replay of all 60 corpus
and 60 development query identities; `gemini-embedding-2` with 768 dimensions;
matching dataset, corpus and question-set fingerprints; no live Gemini
credential in either benchmark process; and new, distinct output directories.
The snapshot's recorded manifest and SQLite SHA-256 hashes matched. The
first preflight attempt stopped before either benchmark because its script
mistook an absent Windows environment variable for an empty string. That
verification check was corrected, and the subsequent preflight passed.

Working directory for benchmark and evaluator commands was `backend`.
Exact benchmark commands are in `vector-command.txt` and
`hybrid-command.txt`:

```powershell
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase35-semantic-vector-20261204 --split development --strategy exact_pgvector_cosine --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase35-semantic-hybrid-20261204 --split development --strategy hybrid_vector_lexical_rrf --provider semantic-snapshot-v1 --embedding-snapshot evaluation/results/phase35-semantic-development-20261204 --snapshot-model gemini-embedding-2 --mode retrieval_only --top-k 5 --repetitions 1 --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60
```

Both exits were 0 (`vector.exit.txt`, `hybrid.exit.txt`); both schema-v2 raw
artifacts completed 60/60 questions without failures or skips. The first
vector launch command had malformed shell escaping and never started; the
corrected command above is the one that produced the artifact. The evaluator
was invoked as `python -m evaluation.evaluate_benchmark`, with exact commands
in the corresponding `*-evaluation-command.txt` files. Both evaluator exits
were 0 and both security statuses were `verified_safe`. Invoking the evaluator
file directly initially failed before output creation because the backend
package path was missing; module invocation corrected it.

Vector configuration fingerprint:
`c3e6f36080832b71330d154c566bf3391edec536d8b793b924e8bf5d674c55bd`.
Hybrid configuration fingerprint:
`f28d835271c241c3985c9757370b4cca8b1071a5ce62f4d21f881e6df56322e5`.
The complete reproducibility configuration is in each `run.json`.

## Primary paired result

Primary metric: question-macro **known-relevant source recall@5**, with
verified complete source coverage from stable dataset source IDs. The
denominator is 50 development questions with a defined score; 8
unanswerable and 2 permission-sensitive questions have no defined ordinary
known-relevant recall and are excluded from wins/ties/losses.

| Metric | Semantic vector | Semantic hybrid | Absolute difference | Relative difference | Defined N |
|---|---:|---:|---:|---:|---:|
| Known-relevant source recall@5 | 0.933333 | 0.933333 | 0 | 0% | 50 |
| Candidate precision@5 | 0.236000 | 0.236000 | 0 | 0% | 50 |
| Candidate MRR@5 | 0.775000 | 0.775000 | 0 | 0% | 50 |
| Candidate hit@5 | 0.940000 | 0.940000 | 0 | 0% | 50 |
| Candidate DCG@5 | 6.559868 | 6.559868 | 0 | 0% | 50 |
| Complete relevant sources, mean count | 1.340000 | 1.340000 | 0 | 0% | 50 |
| Partial relevant sources, mean count | 0.020000 | 0.020000 | 0 | 0% | 50 |

Per-question recall: **0 hybrid wins, 50 ties, 0 losses, 10 undefined**.
All 60 top-five candidate lists were also identical in order when compared
by stable dataset document/version/chunk identity. There are consequently
no improved or degraded development questions under this criterion.
Examples of unchanged incomplete coverage are `veyra-q132` (conflict,
recall 2/3), `veyra-q147` (ambiguous, 0), `veyra-q191` (employee permission
sensitive, 0), and `veyra-q192` (HR permission sensitive, 0). These examples
are development IDs only.

Category means for defined known-source recall were identical between the
strategies: direct fact 1.0 (10 questions), exact identifier 1.0 (7),
semantic paraphrase 1.0 (9), multi-source 1.0 (7), numerical 1.0 (7),
ambiguous 0.75 (4), conflict 0.6667 (1), and permission sensitive 0.6
(5 defined of 7). All 8 unanswerable questions were undefined for this
metric. No category had a hybrid win or loss.

Candidate judgment coverage was 0.2 of five positions on average, leaving
4.0 unjudged candidates per question. Judged-only precision was 0.989362
among 47 questions where it was defined; 13 were undefined. Unjudged
candidates are **not** presumed irrelevant. Candidate recall@5 and nDCG@5
remain undefined under the frozen evaluator. Retrieval-only execution does
not measure generated-answer, citation, or abstention correctness.

## Four-way descriptive comparison

The existing SHAKE256 and new semantic runs have matching source checksums,
stable corpus, 60 development question IDs, retrieval implementation hashes,
evaluator code hashes and metric configuration. Embedding provider changed;
the primary comparison remains semantic vector against semantic hybrid.

| Metric | SHAKE vector | SHAKE hybrid | Semantic vector | Semantic hybrid |
|---|---:|---:|---:|---:|
| Known-source recall@5 | 0.086667 | 0.146667 | 0.933333 | 0.933333 |
| Candidate MRR@5 | 0.059000 | 0.119000 | 0.775000 | 0.775000 |
| Candidate precision@5 | 0.024000 | 0.040000 | 0.236000 | 0.236000 |
| Candidate hit@5 | 0.120000 | 0.180000 | 0.940000 | 0.940000 |
| Judged candidate fraction@5 | 0.020000 | 0.033333 | 0.200000 | 0.200000 |

These results describe this fixed development corpus and sparse judgments.
They do not isolate production answer quality or establish a general
performance effect of the embedding provider.

## Security, latency and artifacts

Both evaluator reports found **zero forbidden, inaccessible and unverifiable
retrieved or supplied evidence events**. Neither raw run serialized hybrid
component diagnostics, supplied evidence, citations or answer text. Both
used the same snapshot hashes, source checksums, question set, model and
final top-k. Configuration metadata reports zero external embedding requests;
each run replayed 60 corpus vectors and 60 query vectors locally. No provider
token counter is available for replay.

Mean retrieval latency was 3.433 ms vector versus 37.983 ms hybrid
(+34.549 ms); p50 3.318 versus 38.117 ms; p95 4.002 versus 45.448 ms.
Mean executor total was 7.825 versus 42.834 ms (+35.009 ms).
Corpus preparation was 42.692 versus 41.318 seconds. These are isolated
sequential offline measurements, not production performance estimates.

Raw artifacts are `../phase35-semantic-vector-20261204/run.json` and
`../phase35-semantic-hybrid-20261204/run.json`; evaluator artifacts are in
their respective `-evaluation` directories. Detailed aggregates, category
strata, per-question stable source differences, four-way metrics and artifact
hashes are in `comparison.json`. The semantic vector raw artifact SHA-256 is
`a647bda333bdd21f3d9b6bd3aff4dffac194e01fde475f6e5b495adab1c8d4e5`;
hybrid is
`9a76a6f15f2e3b2450c4263b8425ab50f8f0cd533d75a17948b2e3a2adc5e140`.

Post-execution snapshot hashes were unchanged: manifest
`26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`,
SQLite `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`.
No approved Gemini credential appeared in run/evaluation artifacts or logs.
The isolated `companyos_test` pgvector database had zero leftover test
schemas, and zero disposable benchmark containers remained. Authorized-host
Git status and `git diff --check` exited 0 with no whitespace findings.
No tracked source, dataset or judgment file changed in this phase.

## Decision boundary

Keep 20/20/60 as a reproducible provisional configuration, **not** a
frozen superiority claim: hybrid produced the same ranked candidates and
known-source recall as semantic vector while adding local retrieval latency.
Independent development judgment review is ready and should precede any
parameter review or protocol freeze. Held-out evaluation and production
Hybrid RAG remain outside this phase.
