# Phase 4.3A - PostgreSQL knowledge graph infrastructure v1.0.0

**PASS - 9 December 2026.** Implementation, synthetic evaluation, complete regression and final integrity verification passed. No production ingestion, chat or retrieval integration is enabled.

## Scope and recovered state

Branch: `feature/phase-4-okf`; starting HEAD: `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Existing untracked Phase 4.1/4.1.1/4.2 implementations, reports and evidence were preserved. The prior Phase 4.2 checksum manifest and original preservation inventory were checked before editing. Sandbox Git initially reported historical temporary-directory access warnings; definitive checks use the authorized host and the existing process-scoped `core.safecrlf=false` recovery context, without global configuration changes.

Read [deterministic baseline](PHASE_4_1_BASELINE_v1.0.0.md), [semantic baseline](PHASE_4_1_1_SEMANTIC_BASELINE_v1.0.0.md), [Phase 4.2 implementation](PHASE_4_2_IMPLEMENTATION_v1.0.0.md), its checkpoint and sealed receipt. The existing OKF v0.3 extractor/serializer are reused unchanged. No benchmark questions were used as graph inputs.

The graph is a derived, rebuildable relational index. Original document versions and chunks remain authoritative. There are no new dependencies, graph extensions or database services. Production vector retrieval remains the default.

## Entity-relationship model

```mermaid
erDiagram
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : chunks
    DOCUMENT_VERSIONS ||--o{ OKF_GRAPH_BUILDS : builds
    OKF_GRAPH_BUILDS ||--o{ OKF_CONCEPTS : nodes
    OKF_CONCEPTS ||--|{ OKF_CONCEPT_SOURCES : witnesses
    DOCUMENT_CHUNKS ||--o{ OKF_CONCEPT_SOURCES : original_source
    OKF_CONCEPT_SOURCES ||--o{ OKF_EDGES : source_witness
    OKF_CONCEPT_SOURCES ||--o{ OKF_EDGES : target_witness
```

The node-to-source minimum of one applies to published builds; staging/failed builds may be incomplete. An edge's two witness foreign keys also bind its source/target concepts, build and document version. All current structural edges remain inside one version/build. No redundant inverse edges are stored.

Edge status `accepted` denotes mechanically validated structure within this builder; it does not mean human approval, semantic truth or accepted relevance judgments.

| Table | Main data and integrity |
| --- | --- |
| `okf_graph_builds` | UUID, document version, deterministic fingerprint, source text hash, visibility snapshot, extractor/builder versions, status, expected counts, safe failure code, creation time. Unique `(version,fingerprint)` and partial unique published version. |
| `okf_concepts` | Build-scoped UUID, exact Phase 4.2 concept key, title/type, build/version. Unique `(build,concept_key)` and composite scope FK. Hierarchy is represented by edges rather than a redundant parent column. |
| `okf_concept_sources` | Concept/build/version/chunk, exclusive-end Unicode span, quote hash, JSONB line/location/chunk-bound metadata. Multiple mentions/chunks supported; no copied source body. |
| `okf_edges` | UUID, source/target concept, relationship type, construction method/status, builder version, build/version, two endpoint source witnesses, JSONB structural evidence. Unique directed typed pair per build; self-loop check. |

`document_chunks` gains the composite unique key `(document_version_id,id)`, enabling a real FK that rejects even an existing chunk from another version. Composite node/source/build unique keys support same-scope FKs; these are integrity keys even where their leading UUID is already globally unique.

## Deterministic structural construction

`app/services/okf_graph.py` calls the existing concept extractor and accepts only explicit Markdown `#` through `######` heading levels as hierarchy evidence. `CONTAINS` means **parent section -> immediate child section**, requiring a one-level increase, ordered source spans and verified heading mentions. It does not mean factual entailment, chunk containment or semantic similarity.

Numbered headings without a reliable level, skipped hierarchy levels and duplicate section labels do not produce guessed parent edges. Phase 4.2 merges repeated same-label sections into one concept; all edges touching such ambiguous concepts are omitted and the hierarchy stack is reset. Acronyms, identifiers and defined terms are persisted as disconnected nodes in this phase. Code-fenced headings are already excluded by the extractor.

No `NEXT_SECTION`, inverse, cross-document, explicit-reference or similarity relationships are built. The pure validator rejects unsupported types, missing endpoints, duplicates, self-loops and containment cycles with iterative DFS. Persistence independently reconstructs the expected graph and rejects supplied graph tampering.

Build fingerprints cover source identity/content/visibility/title, verified chunk/location anchors, extractor output, edges and builder version. Graph row UUIDs derive from the build fingerprint and original concept key; Phase 4.2 keys remain intact. Repeated identical snapshots/configurations produce identical graphs; changing the document/version or evidence changes scope. Synthetic source UUIDs are recorded in evaluation evidence rather than assumed identical between independently generated fixtures.

Example (all content synthetic):

```mermaid
graph TD
    A[Policy] -->|CONTAINS| B[Annual Leave]
    B -->|CONTAINS| C[Approval]
    A -->|CONTAINS| D[Unpaid Leave]
    E[API - isolated concept]
```

## Persistence, transactions and lifecycle

`app/services/okf_graph_store.py` exposes explicit internal `persist_graph`, `record_failed_build` and `inspect_adjacency` functions. None commits, installs a worker hook or opens a public endpoint. The caller owns the outer SQLAlchemy transaction. Persistence uses a nested transaction/savepoint, preserving the caller's transaction on graph failure.

Current persisted user/role are refreshed and locked; disabled/unverified users fail. The service takes document, version and chunk row locks, following existing lifecycle authority. Same-document writers serialize, including concurrent identical builds. A current published fingerprint returns the same build ID. A failed/retired identical build can be rebuilt. New rows are inserted as staging; after flush, the previous publication is retired and the replacement published in one transaction. READ COMMITTED readers see the previous committed state or the new committed state, never partial staging rows. Concurrent-build and uncommitted-publication tests exercise this behavior.

Failure rolls back all candidate rows. An optional separate call can record a safe `failed` build receipt after rollback; arbitrary exception text is not stored. Publication does not accept staging/failed/incomplete builds as eligible. Old retired rows are retained for inspection; retention/garbage collection is not implemented.

The PostgreSQL migration installs guards beyond ORM checks:

- Only staging/failed builds can be initially inserted. Publication checks expected node/edge counts, a source mapping for every node, current active nondeleted source/version/classification and exact extracted-text hash.
- Every mapping is checked against its real chunk bounds/text and source quote hash. Composite FKs enforce version/build/endpoint consistency.
- Current publication accepts only accepted structural `CONTAINS` edges between Section nodes. Witness spans must strictly increase; participating sections must have a single distinct mention span, and child level must be parent level + 1. This ordered-span invariant prevents cycles without implementing recursive graph retrieval.
- Published rows are immutable until retirement. Mutation guards lock the owning build, serializing data writes against publication. A source chunk's cascading deletion retires affected published builds before removing its derived mappings/edges. Direct mutation of published graph rows is rejected.

Soft deletion, reclassification, inactive versions and changed extraction/chunks are also checked dynamically at inspection. Such lifecycle changes need not synchronously delete all stored history to hide it. A raw `status='published'` filter alone is therefore **not** an authorization or retrieval-eligibility query. Callers must use current document/version/provenance checks.

## Migration and indexes

Revision `f43a019dc901`, parent `a241bb9306e1`, contains frozen literal PostgreSQL DDL. It does not import mutable runtime model definitions. Downgrade removes graph tables/functions and the added chunk unique key. No migration was applied to the application database.

Migration tests cover the new revision with synthetic data in disposable schemas. A separate real Alembic chain test used a newly created disposable `companyos_benchmark` database inside the isolated local test container: **base -> head -> prior revision -> head -> base**, with graph table/constraint checks. That database was removed afterward. Original documents/chunks survive the graph-only downgrade.

Indexes cover outgoing `(build,source,type)`, incoming `(build,target,type)`, concepts by version and source mappings by chunk. Unique keys cover build/version/fingerprint and concept lookup within a build. The outgoing type-leading filter index differs from the edge uniqueness key `(build,source,target,type)`; it supports type-filtered adjacency when multiple types exist. Current single-type plans can prefer the uniqueness index. No standalone type-only index was added because current queries scope by build and endpoint.

Natural `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` plans on the final synthetic fixture used an index-only scan of `uq_okf_edge` for outgoing lookup and `ix_okf_edges_incoming` for incoming lookup, with indexed node joins. Planner settings were not forced. See `graph-evaluation-final/query-plans.json` and `indexes.json`; these small-fixture plans are not a large-corpus performance guarantee.

## Authorization and future traversal boundary

Internal inspection reuses `readable_document_predicate` and `_retrieval_conditions`, including current role, classification, deletion, active version, complete extraction/embedding, configured embedding model/dimensions and non-null chunk vectors. It checks the supplied current snapshot, exact chunk texts, all required source mappings and the matching published graph fingerprint before returning titles. User/role/document/version/chunk locks keep the authorized read consistent for the caller-owned transaction. Graph data never independently grants document access.

All current endpoint/evidence references share the same authorized document version. No restricted intermediate-node traversal exists because recursive/iterative expansion is not implemented. Phase 4.4 must authorize source, target and every relationship witness **before each expansion**; it must never traverse restricted intermediates. No graph titles, existence hints, metadata or evidence are exposed through production chat or HTTP routes here.

Proposed future interface: authorized seed concepts + current user + bounded traversal configuration -> revalidated original chunks with per-edge evidence. Preliminary limits are seeds **5**, default depth **1**, experimental depth **2**, neighbours/node **10**, expanded concepts **30**, final original chunks **5**. These are unoptimized proposals, not executable traversal defaults. Future execution must enforce expansion limits during traversal, not merely trim final output.

The schema records future `explicit`/`semantic` construction methods and flexible evidence, but the current builder/publication policy rejects them. Cross-document relationships and multi-source evidence authorization require a separately reviewed extension; the current same-version endpoint constraints must not be bypassed. No confidence score with an undefined meaning is stored.

## Synthetic construction and storage measurements

Final evaluation: **12 standalone synthetic documents**, including ten explicit hierarchies plus duplicate-heading and missing-level controls. There are no benchmark/held-out inputs. Each document has one verified full-document synthetic chunk and fixture vectors; no embeddings are generated. Full snapshots with source IDs/spans and representative relationships are retained in `synthetic-sources.json` and `representative-graphs.json`.

| Measure | Final observed result |
| --- | ---: |
| Documents processed | 12 |
| Concepts generated / persisted | 425 / 425 |
| Concept-source mappings | 616 |
| Edges / CONTAINS edges | 400 / 400 |
| Isolated nodes | 15 |
| Weakly connected components (including isolates) | 25 |
| Average incoming / outgoing degree | 0.941176 / 0.941176 |
| Maximum incoming / outgoing / total degree | 1 / 20 / 20 |
| Duplicate / invalid edges | 0 / 0 |
| Expected source mappings persisted | 616/616 (100%) |

| Timing (milliseconds) | Samples | Mean | p50 | p95 |
| --- | ---: | ---: | ---: | ---: |
| Pure construction | 120 | 1.376 | 1.539 | 2.313 |
| Fresh persistence, including outer commit | 12 | 42.987 | 43.873 | 57.759 |
| Idempotent persistence, including outer commit | 60 | 16.027 | 15.602 | 19.941 |
| Internal adjacency, including authorization/provenance checks | 100 | 20.581 | 20.181 | 23.169 |

Method: one unmeasured construction warmup/document then ten timed repetitions; one fresh committed build/document and five idempotent transactions/document; one warmup and five measured incoming/outgoing checks for each of ten unambiguous roots. Timing uses `perf_counter`; quantiles use linear interpolation at `(n-1)*q`. Measurements were taken on one local host while the isolated regression ran, so contention and limited sample sizes constrain interpretation. Internal adjacency timings are not comparable to a bare SQL plan execution time or baseline retrieval latency.

The four graph relations, including their indexes/TOAST, grew from **155,648 to 1,286,144 bytes**, a **1,130,496-byte** increment. The supporting chunk composite unique index was 8,192 bytes empty / 16,384 bytes populated. Graph storage figures exclude authoritative document/chunk/vector storage, PostgreSQL catalogs, WAL and function storage; they are not a production capacity forecast.

No graph-assisted retrieval, ranking or answer-quality improvement is claimed. Earlier measurement directories remain preserved; `graph-evaluation-final/` is authoritative and pins the final implementation hashes, including the disabled-user guard.

## Verification and corrected failures

Final complete regression: **724 passed, 86 subtests passed, zero failures/errors/skips/exclusions**, exit 0. This includes all 685 prior tests and 39 new graph cases. Pytest took 300.82 seconds (guarded envelope 301.62 seconds). The only warning was the existing in-process harness's already-imported `anyio` assertion-rewrite warning. **149 backend Python files** passed source-only compilation, with no imports or bytecode writes; phase-owned helpers also compile. No failed test was hidden, skipped or deselected.

Protected inventory: **1,257 of 1,260 original file hashes unchanged**, with exactly the three authorized schema/test changes listed below. The overlapping tracked preflight inventory is 1,070 unchanged / 1,073, with the same three exceptions. All old benchmark/dataset/judgment/snapshot/checkpoint files and the Phase 4.2 implementation match their original hashes. Compatibility receipts record those source changes without editing the frozen protocol.

The isolated PostgreSQL 18.7 / pgvector 0.8.7 database's logical fingerprint remains `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`. Its original public schema and database inventory are preserved. No temporary schema, disposable test database or owned benchmark container remains; the original isolated container is stopped again. Application DB/containers remain untouched. Host Git whitespace checks pass, with no staged changes, tracked deletions, commits or pushes.

The first final-verification attempt reached successful live DB cleanup and compilation, then flagged CR characters on six newly added lines in historically byte-preserved CRLF files. Only those six additions were changed to LF, preserving all pre-existing lines and global settings. Before/after Python AST equality was asserted; no executable behavior changed after the passing suite. The resumed verification confirmed the stopped container and completed Git checks. See `whitespace-correction.json`. Historical tracked temporary artifacts were not normalized.

Earlier results are retained honestly:

1. First focused attempt: 13 passed, 1 failed, 20 fixture errors. SQLAlchemy `checkfirst` found `public` tables on the search path and skipped disposable-schema creation. This added only the new chunk constraint to `public` in **isolated companyos_test**. The exact constraint was removed, the original DB fingerprint verified, and fixture creation made explicitly schema-qualified. No application DB was touched.
2. Corrected focused run: 34 passed, exit 0. Later deep tests and disabled-account coverage are included in the final full suite.
3. Initial full run: 722 passed, 1 failed, 86 subtests passed. The exact expected model-table inventory lacked the four new tables. The test was updated explicitly; nothing was deselected or skipped.
4. First measurement helper stopped on a Core-mapped class's missing `__tablename__`; it was corrected to `__table__.name` and rerun into a new output directory. Its disposable schema was cleaned in `finally`. Runtime graph behavior was unaffected.

Tests exercise deterministic/nested/duplicate/missing headings, isolated candidates, invalid/self-loop/cyclic/unsupported edges; persistence/FKs/uniqueness; actual other-version chunk rejection; endpoint/build/version scoping; immutable and incomplete publication; concurrent/idempotent builds; rollback during edge insertion; failed-build recovery/replacement; MVCC visibility; migration roundtrip; deletion/reclassification/inactive versions; stale text/chunks; disabled/unverified users; restricted roles; and absence of route/worker integration. All existing production authorization/security tests remain in the permitted suite.

Read-only actual manifest validation is allowed only inside existing regression tests. The reused envelope removes its previous out-of-test held-out hash deserialization and guards manifest opens, external connections and actual held-out retrieval/scoring. New OKF tests cannot open the canonical manifest. Final audit: **30 manifest opens inside existing authorized tests**, zero out-of-test opens, zero external connections/unauthorized database attempts and zero actual held-out retrieval/scoring attempts. No held-out content is logged or used for implementation. Outside tests, actual dataset bytes are read only for SHA-256 integrity checks.

## Preservation, files and reproducibility

Artifact root: `backend/evaluation/results/phase43a-graph-infrastructure-20261209-v1/`. Final receipts: `verification.json`, `compatibility-receipt.json`, `CHECKPOINT.json` and `SHA256SUMS.txt`. Logs, XML, fixture-repair evidence, migration-chain evidence, final graph metrics/plans and earlier failed attempts remain local and recoverable. Persistent recovery instructions: [PHASE_4_3A_CHECKPOINT.md](PHASE_4_3A_CHECKPOINT.md).

New application files: `app/models/okf_graph.py`, `app/services/okf_graph.py`, `app/services/okf_graph_store.py`; migration `alembic/versions/f43a019dc901_okf_graph_infrastructure.py`; tests `test_okf_graph.py`, `test_okf_graph_postgres.py`. Existing changes are restricted to model registration, the chunk composite unique key, and the exact model-table expectation in `tests/test_models.py`. Original/new hashes for those three paths are recorded separately; no frozen protocol implementation fingerprints are silently replaced. New documentation is this report and its checkpoint; phase-owned helpers/evidence are under the new result directory.

Frozen baselines remain Simple RAG/AND recall@5 **93.33%**, OR **97%**, OR recall@1 **69%**, OR MRR@5 **88.67%**, with zero observed unauthorized events. No retrieval baseline was rerun or tuned. The 120-input real-semantic cache, datasets/judgments, old reports, snapshot bytes and prior checkpoint evidence remain protected. No embeddings, provider calls, application migrations, commits or pushes occur in this phase.

Relevant unchanged identities (verify from the final receipt, without deserializing held-out content):

- Frozen protocol SHA-256: `5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d`.
- Canonical manifest byte SHA-256: `d583f0344bc3b15264d7fb3f304e9abb6ffaba0591cba76edc1fb09d0241773b`.
- Development snapshot manifest / SQLite: `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448` / `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`.
- Held-out snapshot manifest / SQLite (hash-only verification): `54e8bfa3dd8a017a3e08701df409758bd0785f6569437b0a169f069c32f53c74` / `38c5bca46fa0c3b19d8cb1644510098cfefc5ca0cf0d14104ab6722e45f4a08c`.

Root-relative execution entry points use `backend/.venv/Scripts/python.exe` followed by the phase-owned `prepare.py`, `run_tests.py --output=regression-final`, `migration_roundtrip.py`, `evaluate_graph.py --output=graph-evaluation-final`, `verify.py`, and `seal.py`. No credential is present in commands. Helpers refuse existing output paths where appropriate; reproducible reruns require fresh versioned directories and renewed verification, not deletion or overwrite of evidence.

## Limitations and Phase 4.3B plan

This is internal structural storage, not graph retrieval or a production export service. Only explicit Markdown hierarchy is used; DOCX style-only and numbered heading levels need a separately verified adapter before edges can be supported. Duplicate headings deliberately lose connectivity. Non-section concepts remain isolated. Exact chunk anchors are required for publication; fuzzy alignment is not implemented.

Database constraints prove referential/scope/completeness properties, not semantic truth or human approval. Application roles must not receive arbitrary direct graph-table write access. Production migration deployment, transaction budgets, lock contention, retention of retired builds and large-corpus throughput require separate operational review. PostgreSQL publication/immutability triggers are installed by Alembic; `Base.metadata.create_all` alone is insufficient for these guarantees. No RLS or separate graph permission system was added.

Phase 4.3B should begin with reviewed relationship/evidence contracts and synthetic cases, preserve the current same-version structural model, and explicitly design any additional cross-document evidence scope before extending constraints. Ingestion wiring, recursive traversal and production activation require separate authorization. Future traversal must revalidate all original-source evidence and never pass through restricted intermediates. Reuse frozen retrieval baselines for later comparison; the already-scored held-out set must not guide OKF development or parameter optimization.

Stop after Phase 4.3A. No cross-document discovery, semantic edges or production graph-assisted retrieval has started.
