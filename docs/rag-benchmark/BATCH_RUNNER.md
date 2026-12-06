# Phase 2.4 batch runner

> Phase 3 closure, 6 December 2026: this document retains the initial runner
> checkpoint. The final runner also supports explicit Hybrid OR and authorized
> semantic snapshot replay. Test replay requires protocol/readiness/snapshot
> pins, exact input counts and separate authorization; test scoring requires
> all three completed raw locks and its own authorization. Vector remains the
> default and production chat is unchanged. Current results and limitations:
> [final comparison](FINAL_COMPARATIVE_BENCHMARK_REPORT.md) and
> [Phase 3 completion](PHASE_3_COMPLETION.md). Historical commands are not
> permission to repeat completed held-out runs.

Status: internal offline execution infrastructure. Dataset 1.1.0 remains an automatically validated draft awaiting independent review. The runner reports raw results and coverage; deterministic vectors and mocked answers do not establish retrieval or answer quality.

## Architecture and isolation

`backend/evaluation/run_benchmark.py` validates CLI options and calls `app.services.benchmark_runner.run_batch`. The runner loads and fingerprints the existing dataset contract, selects questions, creates a new temporary Docker `pgvector/pgvector:pg18-trixie` container, provisions users and documents, then calls the existing `BenchmarkExecutor` once per question/repetition. The frozen vector strategy remains the default; hybrid retrieval requires `--strategy hybrid_vector_lexical_rrf`. Execution is sequential. There is no public API, chat history or benchmark table writer.

The runner accepts **no database URL**. It creates its own random named container with a temporary PostgreSQL data filesystem, loopback only port binding and a random database password. It verifies the new container's ownership label, name, bind address, database identity and initially empty schema. It never uses `DATABASE_URL`; the CLI clears application and provider environment variables before importing application code. It removes only the container ID returned by its own `docker run`. Docker and the pinned image must be installed locally. Failure to establish isolation fails the run. No existing CompanyOS container or volume is selected.

## Corpus preparation and identities

The existing loader verifies schema, fingerprint, paths, source text, checksums and question references. The runner rechecks every manifest listed document's checksum before uploading it. It never recursively crawls the dataset directory, so manifests, questions, answers, facts, review sidecars, scripts and historical leave revision cannot become retrievable. It uses `upload_document`, the existing ingestion worker, extractor and chunker. The offline SHAKE256 vector provider supplies 768 dimensional unit vectors and a documented whitespace token counter; this changes the measured chunk layout compared with live provider token counting. The runner checks completion, active version, embedding model/dimensions and non-null chunk vectors before queries. Actual document, word and chunk counts appear in each artifact. Runtime document and version IDs map back to stable dataset IDs; chunk IDs are deterministic UUID5 values from dataset fingerprint, document ID/version and ordinal, preserving deterministic vector tie breaks.

Three active, verified database `User` rows are provisioned in the isolated database and linked to real employee, HR and admin `Role` rows. They have random unrecorded password hashes. Each question role label resolves to one of these rows; the string itself is never an authentication credential. Existing candidate SQL filters by role and lifecycle, and the executor checks user and source access before releasing results. Employee sees COMPANY, HR sees COMPANY and HR_ONLY, and admin can see all three classifications.

## Source mapping and coverage

`benchmark_mapping.py` aligns source annotations and actual chunk text to the extracted document after **whitespace only** normalization. Matching is limited to the matching stable document/version and synthetic provenance. Declared exact spans disambiguate repeated source text after verification. For text without a span, zero occurrences is `unmapped` and more than one is `ambiguous`; neither earns a guessed match. The mapping records character offsets in normalized extracted text, per chunk/source overlap, fraction of each source covered, complete coverage flags and union coverage across multiple chunks. A source may span chunks; one chunk can overlap multiple sources. Broad and narrow annotations can overlap. A tiny overlap is recorded as partial, never automatically counted as a relevant source. Future evaluators must decide coverage thresholds and deduplicate original source IDs.

The artifact records unmapped and ambiguous counts. A retrieved chunk must have a mapping with the same runtime document and version IDs or the attempt fails. The initial TXT corpus maps without ambiguity; PDF/DOCX coordinate verification remains future work. A future OKF concept could retain several verified original source IDs with their document/version and coverage, but this phase does not create concepts or change authorization rules.

## Configuration and CLI

Defaults are development split, exact pgvector cosine, retrieval only, Top K 5, one repetition, stable question ID order and offline SHAKE256 provider. `--seed` records an explicit deterministic shuffle. `--limit`, repeated `--question-id`, `--category` and `--role` flags narrow selection. Test split requires both `--split test` and `--allow-held-out`; Phase 2.4 verification does **not** run it. Unsupported strategy/provider, empty selection, invalid fingerprint and incompatible options fail before corpus preparation. The output must be a new directory outside the dataset tree.

Hybrid selection accepts optional `--hybrid-vector-depth`, `--hybrid-lexical-depth` (integers 1–100) and `--hybrid-rrf-k` (positive integer). Defaults are 20, 20 and 60. Each effective candidate depth is the larger of its configured depth and final `--top-k`. These options are rejected for vector runs. Hybrid configuration, effective depths, equal branch weights and checksums of the retrieval/executor modules are recorded in `configuration.strategy_configuration` and its fingerprint. The checksums also cover currently untracked Phase 3 modules, which the existing tracked Git diff hash cannot cover. Vector artifacts retain their existing configuration fields and schema. The runner serializes only final evidence, never component diagnostic rankings.

From `backend`:

```text
.venv/Scripts/python.exe evaluation/run_benchmark.py --help
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/my-new-run --question-id veyra-q004 --question-id veyra-q007 --question-id veyra-q029
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/my-new-mock-run --mode retrieval_and_generation --limit 3
.venv/Scripts/python.exe evaluation/run_benchmark.py --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/my-new-hybrid-run --strategy hybrid_vector_lexical_rrf --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60 --limit 3
```

The second command uses a mocked generator that cites the first supplied passage. Its answer is an offline excerpt, not a correctness or faithfulness verdict. Ground truth is read by the dataset loader for selection and integrity but only the question text and trusted user reach the retriever/executor. Answers, relevance grades, forbidden IDs and reasoning sidecars never reach embedding, evidence selection or generation.

## Artifact and reproducibility

Each new output directory contains versioned `run.json`. It starts `incomplete`, updates after every attempt via a temporary file and rename, and finishes `completed` or `completed_with_failures`. A failed run keeps an incomplete artifact. An existing output directory is refused, preserving prior results. The run ID is unique; the canonical JSON SHA256 **configuration fingerprint** omits run ID, timestamps, output path and measured latencies. It includes dataset identity/fingerprint, selected question IDs and order, split/filters/seed/repetitions, strategy, mode, provider and model ID, chunking, embedding dimensions, code checksums, Git commit/tracked diff, software/database versions and image ID. Identical configurations produce the same fingerprint while each execution has a distinct run ID.

Run metadata also records timestamps, corpus file checksums, actual counts, full source mapping, Docker isolation attestation, timing boundaries, outcome counts, and zero conversation/message row checks. A result row records question ID, split, category, role, repetition, status, ordered evidence IDs/ranks, strategy score and direction (cosine distance for vector; RRF score for hybrid), stable source overlaps/coverage, supplied prompt evidence, answer/citations/abstention, stage times and sanitized failure class. Component diagnostic rankings are not serialized. No connection string, API key, database password or provider secret is stored. Only approved synthetic text can appear in raw answers and evidence. Retrieval-only has null generation time/answer/abstention; successful abstention and execution failure are distinct.

Each attempt uses a new session and rolls back after result serialization, releasing the executor's row locks before the next question. Known provider, mapping and authorization failures become failed rows and later questions continue. A database or unexpected failure records a failed row, leaves the artifact incomplete and aborts because isolation/corpus integrity may no longer be reliable. The runner checks no conversation or message rows were written.

## Verification and limits

Phase 2.4 smoke runs use only development questions spanning employee, HR and admin. The first two attempted artifacts are retained as incomplete diagnostics; their errors were fixed. The successful retrieval artifact is `backend/evaluation/results/phase24-retrieval-final/run.json` (60 chunks, all 181 sources mapped, 181 complete and 40 partial chunk/source overlaps, 3/3 queries successful, zero chat rows). A separate mocked generation artifact and full final test results are reported in the Phase 2.4 final response.

Recovery verification at HEAD `b34b60b7bf50b2b7602d95e84be6d922043f7dea` on `feature/rag-benchmark-platform` completed the interrupted full suite: **328 tests and 86 subtests passed, zero skips** (38 more tests than the Phase 2.3 baseline). The dedicated PostgreSQL/evaluation subset passed **19/19**, unchanged. The generation smoke at `backend/evaluation/results/phase24-generation-smoke/run.json` completed 3/3 queries across the three roles; each mock answer had one validated citation. Both successful smoke artifacts recorded 30 documents, 30,695 words, 60 chunks, all 181 stable sources and all 60 chunks mapped, zero ambiguous/unmapped alignments, zero conversation/message rows and removed disposable containers. The retrieval smoke returned five authorized candidates per role. These are execution checks, not quality results. Earlier incomplete run artifacts remain untouched.

Compilation passed for 104 Python files in app, tests, evaluation and Alembic. `git diff --check` and whitespace checks for eight new source/test/documentation files passed. The phase-owned regression database had zero residual test schemas and zero public tables before its container was stopped. Final tracked and staged Git diffs are empty; eight new implementation/test/documentation files and four preserved smoke artifacts are untracked. Permission-locked historical temporary directories were left untouched. No external provider was called, and no full held-out batch was run.

Independent question review, source level metrics, answer scoring, cost/token use, live model evaluation, OKF execution, concurrency and PDF/DOCX mapping remain for later phases. Hybrid selection is available for controlled offline runs; comparative development and held-out runs are outside this checkpoint. Raw artifacts must not treat an unjudged source as irrelevant or compare unlike strategy scores directly.
