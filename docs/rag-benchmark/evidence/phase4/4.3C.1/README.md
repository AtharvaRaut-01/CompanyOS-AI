# Reviewed public Phase 4.3C.1 evidence

This directory records the completed dedicated concept embedding experiment. It supplements the historical Phase 4 evidence README, whose statement that dedicated generation was pending described the earlier pooled-only checkpoint.

The implementation report and recovery checkpoint retain their original verified bytes. `manifest.json` maps each reviewed export to the SHA-256 of its original local artifact and records implementation/document fingerprints. JSON serialization is the only change unless the manifest explicitly describes a projection. None of these historical receipts authorizes another provider request.

Included are aggregate generation/accounting results, the completed experiment receipt, the frozen plan summary, source/model configuration, all 90 matched comparison records, synthetic candidate metrics, configuration sensitivity, topology, timing, duplicate-vector analysis and pooled reproduction verification. Ranked candidates refer only to the dedicated synthetic development fixture; there are no held-out questions, labels, source passages or raw embedding values here. Synthetic gold is implementation-authored and pending independent human review. Similarity is a non-factual discovery hint.

The dedicated result did not improve overall quality: at depth 10, minimum similarity 0.5 and K=5, pooled/dedicated Precision@5 is 0.1375/0.125, macro Recall@5 is 0.729167/0.708333, and MRR is 0.725/0.6875. Do not interpret these as RAG answer-quality metrics. Both representations remain experimental and disabled by default; pooled remains the experimental control.

Retained locally and excluded from publication: raw embedding caches/vectors, prepared concept inputs, provider HTTP ledgers and job receipts, credentials/environment files, infrastructure and host metadata, native test logs/XML/scratch, superseded plans and redundant context copies. No original artifact was deleted, moved or rewritten. Existing tracked snapshots remain unchanged. Exact native replay requires the separately preserved private archive; compact exports alone cannot regenerate paid/provider-specific vectors. No archive upload is authorized.

Reproducible evaluation code is preserved at the original experiment paths: `compare_dedicated.py`, `reproduce_pooled.py` and `validate_generated.py`, together with `backend/evaluation/concept_embedding_analysis.py`. These historical helpers require the local sealed experiment archive and write to original paths that already exist; do not rerun them in place or launch generation. Future replay requires separately authorized fresh output paths and the same verified vectors. No new experiment was run for the Git checkpoint.

To verify implementation behavior without providers, reuse the existing isolated PostgreSQL regression envelope from the repository root, selecting a new output directory:

```powershell
backend/.venv/Scripts/python.exe backend/evaluation/verify_phase4_checkpoint.py --output backend/evaluation/results/my-new-phase43c1-verification
```

This includes isolated PostgreSQL integration and repository recovery tests, disables live credentials/application database access, and blocks external sockets and actual held-out retrieval/scoring. Only existing regression tests may perform the previously authorized read-only manifest validation. The old scored held-out set must not be used for OKF development or tuning. `git-checkpoint-verification.json` is added only after the committed implementation passes the full permitted suite.
