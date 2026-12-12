# Reviewed Phase 4.4 checkpoint evidence

The original implementation report, persistent implementation checkpoint and selected aggregate results are committed at their original repository paths. `manifest.json` records their exact SHA-256 values and maps the local experiment seal to this publication. These historical artifacts describe the pre-commit experiment; the separate Git checkpoint report and fresh verification receipt describe the local commits.

No experimental finding changes: synthetic expansion precision is 60% (three relevant/two irrelevant additions), and the unchanged frozen development corpus produces zero traversable edges and zero additions across 1,080 saved-seed expansion calls. Empty expansion metrics remain undefined. No ranked retrieval, answer quality or significance improvement is claimed. Synthetic judgments require independent human review.

Included native aggregate results contain only synthetic development identities, observed evidence/work counts, timing/environment descriptors needed to interpret measurements, query plans and source/configuration fingerprints. There are no raw vectors, actual private documents, credentials or actual held-out records. Native runtime logs/XML, pytest scratch, database/container/host receipts, private inventories, raw embedding caches and superseded records remain local and are not uploaded. No original file is deleted, moved or modified.

Reproducible helpers remain under `backend/evaluation/results/phase44-traversal-20261211-v1/`: `evaluate_frozen_development.py` reuses saved development rankings and exact read-only source vectors without rerunning retrieval; `capture_actual_plans.py` captures the actual traversal SQL on synthetic fixtures. They depend on the existing local native benchmark archive and test fixtures. Their completed output files are exclusive: do not rerun them in place or initiate provider calls. Future reproductions need a new output destination and the same verified input archive; no archive transfer is authorized here.

To run backend verification from the repository root, with the existing isolated PostgreSQL service ready, choose a new output directory:

```powershell
backend/.venv/Scripts/python.exe backend/evaluation/verify_phase4_checkpoint.py --output backend/evaluation/results/my-new-traversal-verification
```

The existing envelope disables provider/application database settings, privately derives isolated credentials, blocks external sockets and actual held-out execution/scoring, and includes repository recovery tests. Read-only manifest access is allowed only in the existing authorized validation tests. This is not permission to use scored held-out outcomes for OKF development.

`git-checkpoint-verification.json` is added only after the committed implementation passes the complete permitted suite. Any later documentation-only commit must preserve those tested runtime and test bytes. Full native logs and exclusion inventories remain in the local Git checkpoint directory.
