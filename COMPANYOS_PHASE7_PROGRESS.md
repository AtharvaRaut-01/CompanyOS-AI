# CompanyOS AI - Phase 7 Progress

## Phase 7.1 - RAG audit and baseline

**Status:** Complete. Source audit, offline fixture reproduction, PostgreSQL/pgvector integration tests, deterministic retrieval evaluation, and exact-cosine performance benchmark are documented in `COMPANYOS_PHASE7_BASELINE.md`.

### Verified repository state

- Branch: `feature/phase-7-rag-optimization`
- Starting commit remains `9a266591beff84c339e1d0df4fcc245a1182c27d`.
- Existing unrelated untracked files preserved: Phase 3 reports, Phase 4 PDF, and `recovery-backup/`.

### Isolated database

- Container: `companyos-phase71-pgtest-20261127-c627dcc3`
- Image: `pgvector/pgvector:pg18-trixie`; PostgreSQL 18.7, pgvector 0.8.7.
- Database: `companyos_test`, bound only to loopback port 55432, with its own volume `companyos-phase71-pgtest-data-20261127-c627dcc3`.
- This database was used only for synthetic tests and benchmarks. It is separate from the running CompanyOS containers and their volumes.

### Results

- PostgreSQL retrieval/evaluation/ingestion tests: **12 passed**.
- Original fixture: 18 answerable of 24; actual pgvector Recall@1/3/5 **0.806 / 0.889 / 1.000**, MRR@5 **0.917**, service P50/P95 **2.118 / 3.926 ms**.
- Challenge fixture: 24 answerable of 36; actual pgvector Recall@1/3/5 **0.625 / 0.792 / 0.875**, MRR@5 **0.835**, service P50/P95 **2.188 / 4.729 ms**.
- Test-only RRF matched exact top-five overall (Recall@5 0.875, MRR@5 0.835). The tested 0.85 cosine threshold reduced negative cases with candidates from 12 to 8 of 12 but lowered Recall@5 to 0.750 and MRR@5 to 0.771.
- Exact cosine benchmark: 100, 1,000, 10,000 and 50,000 chunks; employee, HR, admin; five warm-ups and 30 measured iterations for every slice. All 12 slices returned **zero unauthorized chunks**.
- At 50,000 chunks, application service P50/P95: employee **90.725/96.220 ms**, HR **178.690/186.901 ms**, admin **269.024/278.583 ms**. SQL round-trip and server execution timings plus all plans are in the results artifact.

### Files created or updated

- `COMPANYOS_PHASE7_BASELINE.md` - complete audit, actual retrieval metrics, plans, performance results, security review, findings and recommendations.
- `COMPANYOS_PHASE7_PROGRESS.md` - this completion record.
- `backend/evaluation/benchmark_retrieval.py` - reproducible benchmark runner using deterministic embeddings and isolated schemas.
- `backend/evaluation/results/phase7_retrieval_20261126T184113Z.json` - 12 raw observations with execution plans.

No production RAG behavior, application database, live container or existing volume was modified. No live Gemini API or real company documents were used. The only remaining evaluation limit is real-provider semantic/grounded-answer quality, which was explicitly outside this safe deterministic baseline.

**Phase 7.2 has not started.**
