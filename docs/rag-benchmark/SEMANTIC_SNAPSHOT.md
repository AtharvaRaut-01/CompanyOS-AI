# Offline semantic embedding snapshot storage and replay

> Phase 3 closure, 6 December 2026: the development-only descriptions below
> record the original storage/replay checkpoint. Explicit test preparation,
> label-free replay and post-lock scoring safeguards were subsequently added
> under the frozen protocol and its separate readiness receipt. Final held-out
> preparation used a fresh 60-corpus + 140-query snapshot; all three strategies
> reused those identical vectors. See the [final comparison](FINAL_COMPARATIVE_BENCHMARK_REPORT.md)
> and [Phase 3 completion](PHASE_3_COMPLETION.md). These historical examples do
> not authorize any further held-out execution, scoring or live calls.

`backend/app/services/benchmark_embedding_snapshot.py` defines a versioned
**development-only** storage contract and read-only replay provider.
`benchmark_snapshot_builder.py` and `evaluation/build_semantic_snapshot.py`
add an explicitly authorized builder. No live snapshot has been created and
production chat is unchanged.

## Public interfaces

- `DocumentSnapshotInput.from_text(document_id, version, ordinal, text, title,
  model)` and `QuerySnapshotInput.from_text(question_id, text, model)` bind stable
  identities to the exact prepared-input SHA-256 used by the existing cache.
- `SnapshotSpec` records dataset and corpus SHA-256 fingerprints, the model,
  complete expected document/query input sets, code fingerprints and the
  `development` split. IDs use the existing dataset-style lowercase syntax.
- `SnapshotWriter(new_directory, spec=spec)` accepts `add_document(...)` and
  `add_query(...)` with validated 768-dimensional vectors. `finalize()` succeeds
  only when every planned identity is present. An unfinished directory retains
  `status=incomplete` and cannot be replayed. The writer refuses an existing
  directory and never touches the historical document cache.
- `SnapshotReplayProvider(directory, spec=spec)` validates the full snapshot
  before serving any vector. It implements `count_tokens(value)` and
  `embed_texts(texts, *, document_title)` for the existing ingestion and
  retrieval interfaces. `stage` starts as `document` and must be set to `query`
  for retrieval. Returned vectors are copies. There is no live or SHAKE256
  fallback.

## File format and validation

`manifest.json` records schema version 1, `complete` status, the dataset and
corpus fingerprints, development split, provider/model, 768 dimensions,
`title-prefix-v1` input format, null task type, implementation SHA-256 values,
planned document/query identities and input hashes, actual entries and their
vector checksums, and whole `vectors.sqlite3` SHA-256. It holds neither raw
query text nor credentials. The SQLite `embeddings` table uses the existing
`EmbeddingCache` canonical config/key/vector/checksum serialization. Document
and query entries have distinct `stage` values and cache keys.

Replay requires exact spec equality, expected entry counts and identities,
correct file and per-vector checksums, SQLite integrity and no extra rows.
Every vector must be finite, nonzero and exactly 768-dimensional. An invalid
snapshot raises `SnapshotError` before any evidence can be returned. Hashes
detect accidental change under a trusted path; they are not signatures against
an adversary who can replace the entire snapshot and its manifest.

The current `embed_texts` interface carries text and title, but no document or
question ID. `build_snapshot_plan` in `benchmark_runner.py` constructs
`SnapshotSpec` from the selected development questions and the complete,
exactly extracted/chunked corpus before a disposable database is started.
It checks file checksums, stable document/version/chunk and question IDs,
prepared-input hashes, corpus/dataset fingerprints, model, dimensions,
implementation hashes, complete entries and SQLite/individual vector integrity.
That binds stable IDs to prepared-input hashes before replay. Runtime lookup is
then keyed by `(stage, prepared_input_sha256)`; an incompatible title/text or
wrong stage cannot match. If two IDs share the same prepared input, they may
share one vector only when its value is identical. The provider cannot infer
which of those stable IDs caused a runtime call; that association belongs to
preflight and the existing benchmark question/corpus mapping.

## Offline benchmark replay (Phase 3.5.3b.2)

The CLI requires explicit `--provider semantic-snapshot-v1`,
`--embedding-snapshot` and `--snapshot-model`. The default remains
`shake256-offline-v1`. Replay is restricted to development retrieval-only mode;
live opt-in, budgets, smoke subsets, request pacing, generation and held-out
selection are rejected. A previously finalized snapshot is required. There is
no automatic builder, live provider fallback or SHAKE256 fallback.

Example commands, after an independently approved snapshot has been built:

```powershell
python backend/evaluation/run_benchmark.py --dataset <synthetic-manifest> --expected-fingerprint <sha256> --output <new-vector-run> --provider semantic-snapshot-v1 --embedding-snapshot <snapshot-directory> --snapshot-model <model-id> --strategy exact_pgvector_cosine --top-k 5
python backend/evaluation/run_benchmark.py --dataset <synthetic-manifest> --expected-fingerprint <sha256> --output <new-hybrid-run> --provider semantic-snapshot-v1 --embedding-snapshot <snapshot-directory> --snapshot-model <model-id> --strategy hybrid_vector_lexical_rrf --top-k 5
```

Each run uses the existing corpus ingestion and retrieval paths, switching the
provider from document to query stage before evaluation. The two strategies can
reuse the same read-only snapshot. Snapshot file hashes are checked before
container creation, before successful artifact completion and after disposable
database removal. A mismatch marks the run incomplete. Each artifact records
the snapshot schema/model/dimensions, file hashes, dataset and corpus hashes,
selected-question-set fingerprint, entry counts, implementation fingerprints,
zero external embedding requests and no request pacing. The existing result
schema and metrics remain unchanged. Retrieval latency includes in-memory
query replay and SQL, so it cannot be read as live embedding latency.

The runner still accepts only synthetic corpus artifacts. Hashes detect
accidental changes under a trusted local path; they do not authenticate an
adversary who controls both snapshot files. Concurrent changes to input files
between preflight and ingestion fail ingestion checksum or replay lookup, while
existing benchmark execution and authorization checks continue to apply.

## Development snapshot builder (Phase 3.5.3b.3a)

The builder uses `build_snapshot_plan` for the complete file-backed text corpus
and **development questions only**. It rejects a dataset fingerprint mismatch,
incompatible application embedding model, unexpected document/query counts,
and a plan beyond the outbound attempt budget before constructing a provider.
The frozen development scope plans 60 document embeddings and 60 query
embeddings: 120 base calls and 12 retry slots under the maximum of 132 attempts.
Neither inputs nor duplicate hashes are silently skipped. It does not access
the historical document cache. The existing `BudgetedGeminiEmbeddingService`
does the actual calls, title-prefix formatting, 768D validation, retry pacing,
and attempt accounting. `SnapshotWriter` checks each stable identity and vector;
the builder finalizes only after all entries are validated and a replay provider
verifies the snapshot. The build report records planned counts, attempted,
successful, failed, retried and prevented outbound calls, validated entry counts,
and final file hashes. `successful` means the provider returned a response;
validated entry counts separately show vectors accepted by the writer.

The CLI requires an explicit `--split development`, expected fingerprint,
model, new output directory, and exactly one of `--dry-run` or `--execute-live`.
The dry run needs no API key, performs no embedding call and creates no output
directory. It emits only safe counts and fingerprints. Live execution reads
`GEMINI_API_KEY` from the environment; the key must not be passed as an argument.
Errors print a generic message. A failed or interrupted build leaves an
`incomplete` manifest and a redacted `build-report.json`; replay refuses it.
The provider's `maximum_requests` cap includes retries and prevents further
dispatch. A graceful interruption during a reserved outbound attempt is
recorded as an unresolved attempt, separate from provider-confirmed failures.

Future authorized commands, **not executed in this phase**:

```powershell
python backend/evaluation/build_semantic_snapshot.py --dataset <development-manifest> --expected-fingerprint <sha256> --output <new-snapshot-directory> --split development --model gemini-embedding-2 --expected-document-embeddings 60 --expected-query-embeddings 60 --maximum-requests 132 --dry-run
python backend/evaluation/build_semantic_snapshot.py --dataset <development-manifest> --expected-fingerprint <sha256> --output <new-snapshot-directory> --split development --model gemini-embedding-2 --expected-document-embeddings 60 --expected-query-embeddings 60 --maximum-requests 132 --execute-live
```

The live command requires separate authorization and a configured environment
credential. The snapshot remains development-only; no held-out query embedding
is planned. The new output path is refused if it exists or lies inside the
dataset. A process crash or power loss near finalization still requires an
operator to inspect the build report and hashes before using the snapshot;
only a verified `complete` report should be accepted operationally.
