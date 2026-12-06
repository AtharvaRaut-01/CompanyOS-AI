# Offline evaluation reporting — Phase 2.5 Part 2

The standalone `evaluation.evaluate_benchmark` command reads one saved schema-v1 run and its validated dataset. It never runs retrieval, embeddings, generation or database queries. It verifies the dataset identity, fingerprint and file checksums; recomputes the configuration fingerprint; checks question IDs, role/category/split, strategy, repetition uniqueness, outcome/mode and timing consistency; then evaluates each attempt. Raw files remain unchanged. Development artifacts only are accepted during this phase.

## Provenance and compatibility

Per-candidate mappings must agree with the run's corpus chunk map, runtime document/version IDs and dataset document/version/checksum. TXT source positions are independently aligned against original text with whitespace-only normalization. Overlap intervals and source lengths must match the actual intersection of recorded chunk positions with original sources. Missing, ambiguous or inconsistent mappings are explicitly unverifiable; their metrics are excluded rather than scored as zero. Schema v1 does not include raw chunk text hashes, so these checks establish internal consistency against original sources, not cryptographic authenticity of a past retrieval. A future artifact version should include content hashes/extraction identity before stronger provenance claims. Unannotated candidate regions do not establish source-level relevance.

Only one run/configuration is summarized at once: fingerprints, provider configurations, modes, strategies and K are not pooled. No raw answers, credential fields or connection strings are copied to reports. The report includes the original run ID, raw SHA256, dataset/configuration fingerprint, evaluator code hashes, evaluation timestamp and metric configuration. The dataset remains an automatically validated draft with incomplete relevance judgments and independent review pending.

## Aggregation and repetitions

For each metric, average its defined successful repetitions **within each question**, then average the question means with equal question weight. Each metric reports contributing questions, contributing executions, undefined executions and excluded failed executions. A question with only failures contributes no relevance score; failure rate still reports those attempts. Missing repetitions are skipped, not successful empty retrievals. Unanswerable questions are separate: only judgment coverage diagnostics enter their ordinary metric fields. This avoids interpreting nonempty retrieval as failed abstention. Undefined essential/fact coverage remains null. No fact relationships are inferred from the unreviewed authoring sidecar.

Groups are provided by category, role, answerability, split, mode and strategy with question/execution counts. Role/category confounding prevents treating role means as equally difficult tasks. Candidate precision and source recall keep separate names. Candidate recall is never fabricated. Candidate nDCG is now undefined because Part 1 mistakenly used only returned candidates to construct an ideal; the pure ranked-ID nDCG implementation is unchanged. Source coverage is neither answer correctness nor semantic faithfulness.

Latency is descriptive per-execution data, not question-macro scoring: arithmetic mean, median P50, nearest-rank P95 (`sorted[ceil(.95*n)-1]`), minimum, maximum and count for retrieval, preparation, generation and total nanoseconds. Null/unexecuted stages are excluded. Retrieval includes query embedding and SQL; total includes access revalidation. Generation timings from the mock do not represent production LLM latency. Modes are never pooled; no token cost is estimated.

## Security and failures

Forbidden and classification-inaccessible retrieval/supply events remain independent lists with question and repetition IDs. Any verified exposure sets security status to `violation`, even alongside unknown provenance. Unknown evidence produces `unverifiable`, never a pass. Original execution failures stay failed; mapping uncertainty is visible separately. The evaluator is not a replacement for authorization inside candidate SQL. The report does not infer abstention quality or answer correctness.

## CLI and files

From `backend`:

```text
.venv/Scripts/python.exe -m evaluation.evaluate_benchmark --help
.venv/Scripts/python.exe -m evaluation.evaluate_benchmark --run evaluation/results/phase24-retrieval-final/run.json --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --output evaluation/results/new-report-directory
```

Output must be a new directory; existing directories are refused. Input validation completes before output creation. Files are `evaluation.json` (metadata, all per-query results, strata, latency and security), `per_query_metrics.csv` (one row per attempt; null values blank, explicit status), and `summary.md` (human-readable macro means, denominator counts and security status). A write failure can leave a partial output directory; it must not be mistaken for a completed report. No old report is overwritten.

Smoke reports live at `backend/evaluation/results/phase25-retrieval-report/` and `backend/evaluation/results/phase25-generation-report/`. Each evaluates three existing development queries across employee, HR and admin. Both report verified-safe mapped evidence; original raw results were preserved. These are deterministic infrastructure checks, not semantic performance claims. Independent annotation review, valid candidate-level ideal relevance, fact alternative annotations and stronger artifact provenance remain prerequisites for broader comparisons. Phase 2.6 is not implemented here.

## Final verification

Use the final reports in `backend/evaluation/results/phase25-retrieval-report-final/` and `backend/evaluation/results/phase25-generation-report-final/`; earlier reports remain preserved. Both contain JSON, CSV and Markdown. Each has three successful attempts, no failures/skips and verified-safe mapped evidence. Candidate precision and judgment coverage each have macro mean 0.0666667, and known-relevant source recall is 0.3333333, with three contributing questions each. These values are mechanical checks of deterministic vectors, not semantic quality measurements. Candidate nDCG/recall, essential and fact coverage remain null with explicit denominators. Retrieval-only has three retrieval/total timing samples and zero generation/preparation samples; mocked generation has three samples for every stage.

Actual final regression: **354 backend tests passed, 86 subtests passed, zero skips** (57.69 seconds). The dedicated PostgreSQL/evaluation subset passed **19 tests**, unchanged from baseline. The increase over 328 is 13 Part 1 tests, 12 reporting tests, and one new security edge-case test. Focused reporting/metric integration initially passed 25 tests before the final security edge case was added. In-memory compilation passed for 111 Python files. Git whitespace and new-file whitespace checks passed. Test schemas and public tables were checked empty before removing the disposable regression container; the existing application infrastructure was not used.

Starting/final branch is `feature/rag-benchmark-platform`, HEAD `66257a075b541dd509b274e9105ba6dec3c86738`. The five Part 1 files were already untracked at start. Part 2 added the reporting service, offline CLI, reporting tests and this document; updated the existing untracked evaluator, its tests and metric documentation; and added twelve output files across four preserved report directories. Tracked/staged diffs remain empty. Nothing was staged, committed or pushed. The historical locked temporary directories were left untouched. Phase 2.5 execution infrastructure is complete within the documented metric/provenance limitations; Phase 2.6 has not begun.
