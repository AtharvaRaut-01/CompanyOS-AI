# Phase 3.5.1 verification checkpoint

Branch: `feature/rag-benchmark-platform`
HEAD: `3299e83efbf784a63721ab645462890ec370d0cf`

Implemented explicit offline `--strategy hybrid_vector_lexical_rrf`; default remains
`exact_pgvector_cosine`. Hybrid-only depth and k arguments are validated and recorded
with effective depths, equal weights and retrieval/executor module checksums. The
vector configuration shape remains unchanged. Production chat files were not edited.

Final verification:

- `.phase351-report/focused-final.log`: 163 passed, 0 failed, 0 skipped; exit 0.
- `.phase351-report/chat.log`: 47 passed, 4 subtests passed, 0 failed, 0 skipped; exit 0.
- `.phase351-report/compile-final.log`: 129 Python files compiled; exit 0.
- `.phase351-report/git-final.exit`: status, binary diff and diff --check all exit 0;
  no stderr or whitespace findings, using authorized host context.
- `.phase351-report/database-final.log`: `companyos_test`, pgvector 0.8.7,
  zero residual test schemas, 13 public baseline tables.
- `.phase351-report/disposable-containers-final.log`: zero running disposable
  benchmark containers.
- `.phase351-report/source-whitespace.log`: new and edited source/doc files clean.

The first sandbox test attempts could not access pytest temp directories. Host
context resolved that infrastructure failure. The first synthetic smoke assertion
incorrectly compared random runtime document/version IDs across disposable runs;
the test now compares stable dataset, source and chunk identities. No retrieval
runtime defect was found. The full backend suite was intentionally not run in
this checkpoint. No development or held-out comparative experiment was run.
