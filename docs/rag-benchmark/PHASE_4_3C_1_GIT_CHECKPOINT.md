# Phase 4.3C.1 local Git checkpoint

11 December 2026. Local commit creation is authorized; pushing, merging and Phase 4.4 development are not authorized by this checkpoint.

The starting branch is `feature/phase-4-okf`, HEAD `9942981d8e8be8f0e4566b114916a8b2eb2c9a06`. The prior recovery tag `phase-4.3c-pooled-complete` remains unchanged. Origin was fetched before staging and matched the starting HEAD. Main is not modified.

The phase experiment is complete: 168 valid dedicated vectors, 168 requests, no failures or retries, and 17 authorized attempts unused. This unused budget is not permission to run more requests. The historical final receipt SHA-256 is `785f105778238a00a72d73852ae1a2d1962ff1c530fd341695843dcf52ed918f`; its 135 sealed artifact hashes verified before staging. Of 1,636 protected paths, 1,635 remain identical, and the sole approved original source change is `backend/app/services/okf_semantic_store.py`.

Public scope: dedicated input/vector types, persistent cache and request accounting, quota safeguards, semantic-store integration, unit/PostgreSQL tests, reproducible evaluation helpers, original implementation/recovery documents, and reviewed compact result exports under `evidence/phase4/4.3C.1/`. Exact path-specific Git attributes preserve verified bytes without normalizing historical artifacts. Public manifests identify transformations and source hashes.

Private/local scope: raw embedding databases/vectors, prepared inputs, operational ledgers/receipts, host/database/container metadata, logs/XML/pytest scratch, superseded readiness proposals and redundant copies. All remain on disk. The local exclusion inventory, complete regression output and preservation records are retained under `backend/evaluation/results/phase43c1-git-checkpoint-20261211-v1/`. Local Git excludes identify native files individually; the evaluation directory is not globally ignored. No existing tracked file is untracked or removed.

Decision remains unchanged: pooled vectors are the experimental control; both semantic representations remain experimental and disabled by default. Dedicated vector specificity improved but overall candidate Precision@5/Recall@5/MRR did not. The small synthetic fixture, unreviewed gold and mutable embedding alias limit generalization. Production ingestion and retrieval remain unchanged.

Checkpoint verification is pending at the implementation commit: run the complete permitted isolated PostgreSQL suite, including repository recovery tests, compile backend Python sources, compare committed runtime/test bytes, inspect all new commit blobs for secrets/sensitive artifacts, verify protected/native hashes, restore the isolated database/container state, and check Git whitespace/integrity. A documentation-only follow-up commit will record actual results and the verified implementation commit. Create the annotated local tag `phase-4.3c-dedicated-complete` only after verification passes; never overwrite an existing tag.

Stop before pushing or implementing Phase 4.4. Read-only manifest access remains confined to the existing authorized regression tests; no held-out retrieval, scoring, development or tuning is permitted.
