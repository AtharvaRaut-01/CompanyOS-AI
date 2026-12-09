# Historical experiment sources and execution boundaries

Eight reviewed historical sources are preserved at their original repository-relative locations: deterministic/cached-semantic `benchmark.py` and `summarize.py`; Phase 4.2 `evaluate_concepts.py`; Phase 4.3A `evaluate_graph.py`; Phase 4.3B `evaluate_references.py`; Phase 4.3C `evaluate_semantic.py`. Their unchanged bytes are covered by the original phase hashes. This complements aggregate evidence rather than silently discarding the implementation of the experiments.

These are historical audit/reproduction sources, **not authorization to rerun experiments now**. They retain original artifact dependencies and versioned output locations. Native inputs/receipts may need restoration from the archive or mapped public copies. Use a separately authorized isolated checkout with fresh outputs; never overwrite frozen local results.

In particular, older baseline scripts load the combined canonical manifest before selecting development questions. Current authorization permits actual held-out deserialization only inside existing regression tests, so those baseline scripts must not be executed under this checkpoint's authorization. Reproduction needs a separately approved label-free/development projection or explicit access boundary. No such script was executed during Git organization.

The standalone synthetic concept/graph evaluators use their documented fixtures or corpus-only inventory. They remain experiments that require an explicit execution scope. No provider job, dedicated concept embedding, held-out retrieval/scoring or parameter tuning is authorized by publishing their source.

For the current approved regression, use `backend/evaluation/verify_phase4_checkpoint.py` as described in README. Raw logs, XML, host-specific receipts and oversized native retrieval runs remain local; manifests provide sizes/checksums and public counterpart mappings. A private versioned archive is proposed, not uploaded or provisioned. Existing tracked snapshots and held-out files are preserved unchanged; future genuinely blind datasets should be stored outside the public repository.

Phase 4 development remains paused. Dedicated embeddings require a new bounded execution authorization and their outstanding approval/credential/quota prerequisites. Nothing in this checkpoint resumes Phase 4.3C.1 or Phase 4.4.
