# Public Phase 4 reproducibility evidence

These compact exports accompany the implementation reports and tests. Each phase has an evidence manifest mapping its public copies to the original artifact SHA-256. Original reports and source files retain their verified bytes. JSON copies normalize the workspace prefix and omit per-question/runtime-result arrays; they are explicitly exports, not replacements for the frozen originals.

Included: aggregate benchmark metrics, test summaries, source/configuration fingerprints, synthetic gold judgments, synthetic OKF examples, graph metrics/plans and semantic sensitivity results. Gold remains implementation-agent authored and pending independent human review. Pooled semantic candidates are non-factual hints; dedicated embeddings were not generated.

Retained locally and **not committed**: raw runtime logs/XML, host-specific commands and metadata, database/container diagnostics, pytest scratch trees, redundant source copies, prepared embedding inputs, and 3-14 MB retrieval run JSON files that may contain vector/context duplication. Existing finalized embedding snapshots already tracked by the repository are left untouched; no additional embedding database is published here. No original artifact is deleted, moved or rewritten.

Exact raw audit replay requires the preserved local artifact archive. A private versioned archive with checksums is the proposed storage policy for these larger/native records; no upload or new remote storage has been authorized. Compact evidence supports code/configuration/result review but is not a substitute for native raw runs. The Git checkpoint report records exclusion counts and hashes.

The global manifest is finalized with the Phase 4 Git checkpoint; per-phase manifests remain usable independently. Historical reports refer to original local artifact paths; use these manifests to find public counterparts.

For backend verification, reuse the isolated PostgreSQL test infrastructure and run from the repository root:

```powershell
backend/.venv/Scripts/python.exe backend/evaluation/verify_phase4_checkpoint.py --output backend/evaluation/results/my-new-verification
```

The output must be new. The wrapper clears live API/application database settings, derives only isolated test credentials privately, blocks external sockets and actual held-out execution/scoring, and restricts actual manifest deserialization to existing authorized regression tests. It includes repository recovery tests. `--tests` and `--source-root` support reviewing staged source exports; they do not enable providers. No production migration runs.

The already-scored held-out dataset is present in the repository's pre-existing tracked history. This checkpoint does not add or republish held-out content. It must not be treated as private/untouched data or used for future OKF tuning. Future genuinely blind evaluations need separate protected data storage.
