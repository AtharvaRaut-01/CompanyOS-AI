# Phase 4.5 local Git checkpoint

The Phase 4.5 implementation remains experimental. Production chat uses vector retrieval. The new graph strategy requires explicit internal activation, and graph-dependent answers remain transient.

## Published implementation and findings

The implementation commit `018bed9a0cd87f0c849aed3ba520e9499f24b638` contains the four internal strategy, catalog, ranking and offline answer services, five corresponding test modules and an append-only `.gitattributes` section. The added attribute rules preserve the exact bytes of the 18 sealed publication candidates and this checkpoint report. The prior `.gitattributes` content is an exact byte prefix of the current file. The documentation commit contains the implementation report, recovery checkpoint, development-only evaluation helpers, configuration, reviewed aggregate results and regression summary.

The original Phase 4.5 receipt has SHA-256 `800cdfa626d1afdf93618b20a1af9b997e993dffcfedeeeb4ec8191d5be7718c`. Its 83 sealed files are byte-identical. The prior inventory has 1,904 protected paths, with only the authorized Git attributes appendix added after it was recorded. All 102 previous Phase 4.4 seals remain verified. Existing source files and benchmark outputs remain unchanged.

The frozen corpus yielded 60/60 exact Hybrid OR rankings, preserved 300 original passages and added zero graph passages. Median additional experimental retrieval latency was 111.36 ms. With five baseline seeds and five final passages, a disjoint half-weight graph candidate cannot enter the full top five. Equal weighting lowered Recall@5 from 75% to 50% on the one authored synthetic fixture. Answer quality and general retrieval improvement remain unproven. Durable graph-dependent persistence and history authorization remain deferred.

All security-reviewed candidate contents exclude credentials, raw vectors, private caches, private documents, actual held-out content, host-specific paths and native operational logs. The private native evidence, initial measurement files, original final receipt, original publication proposal and original SHA-256 manifest stay local. The only new ignore rule applies to the native subdirectory of this Git checkpoint. The Phase 4.5 implementation evidence retains its own narrow native exclusion.

## Verification and recovery

The complete guarded regression suite ran against the implementation commit on the existing isolated PostgreSQL test database and pgvector. It passed 1,017 tests and 86 subtests in 437.77 seconds with exit code 0. There were zero failures, errors, skips or exclusions. All 944 original test IDs remained, with 73 new tests, including 57 PostgreSQL cases. Nine repository recovery tests passed. Compilation passed for 183 backend Python files and two evaluation helpers. The guarded suite recorded 30 read-only combined-manifest accesses inside existing schema validation tests, zero outside accesses, zero held-out execution or scoring attempts, zero external connections and zero unauthorized database attempts.

The isolated database returned to its original logical SHA-256 `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7` and contained only the public schema. The original test container was returned to its stopped state. Zero disposable benchmark containers remain. The report and machine-readable receipt retain complete logs and exit codes. No provider call or API expenditure occurred.

The local checkpoint directory is `backend/evaluation/results/phase45-git-checkpoint-20261214-v1/`. Its native subdirectory holds complete logs, original and final database states, Git checks and security review. The Phase 4.5 implementation report is `docs/rag-benchmark/PHASE_4_5_IMPLEMENTATION_v1.0.0.md`. The committed aggregate results are `synthetic-final.json` and `frozen-final.json` within the Phase 4.5 evaluation directory.

The annotated recovery tag is `phase-4.5-hybrid-okf-complete`. Verify its tag object and peeled commit against the local checkpoint receipt. Preserve earlier tags and main. The feature branch can be pushed later only under separate authorization. No push is part of this checkpoint.
