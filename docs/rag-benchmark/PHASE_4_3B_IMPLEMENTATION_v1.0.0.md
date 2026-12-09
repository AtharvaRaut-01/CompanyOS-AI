# Phase 4.3B - Explicit cross-document references v1.0.0

**PASS - 9 December 2026.** Deterministic detection/resolution, evidence-backed persistence and authorized internal inspection are implemented and verified. No production ingestion/retrieval integration, semantic edges or provider calls.

## Repository and preserved contracts

Branch `feature/phase-4-okf`, HEAD `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`. Preserved all existing uncommitted Phase 4 work. Read the Phase 4.2 and 4.3A reports/checkpoints and verified the sealed Phase 4.3A checksum inventory before editing. No branch, tag, commit or staging changes were made.

Phase 4.3A `okf_edges` requires identical build/version scopes for its two endpoint witnesses. Its publication guard also enforces increasing structural spans. Reusing that table for cross-document references or legitimate reference cycles would require weakening verified structural guarantees. Instead, this phase adds three tables and a reversible migration, leaving the extractor, serializer, structural graph models/builder/store and prior migration unchanged.

## Relationship semantics and architecture

`REFERENCES` is directed **source concept -> target concept**. It means original source content explicitly names or links the verified target. It implies no equivalence, precedence, causation, dependency beyond the quoted reference, or authorization inheritance. The existing `CONTAINS` relationship remains unchanged. Two-node and longer reference cycles are permitted; direct same-concept references are conservatively retained as unresolved rather than tautological self-edges. Same-document references to a different verified section are supported.

```mermaid
flowchart LR
    A[Current source snapshot] --> D[Deterministic detector]
    D --> R[Exact resolver and complete eligible catalog]
    R --> P[Admin-only atomic publication]
    R --> U[Private unresolved or redundant issues]
    P --> E[REFERENCES with independent endpoint witnesses]
    E --> I[Current source and target authorization/revalidation]
    I --> O[Internal one-hop results]
```

New pure code is `app/services/okf_references.py`; persistence and inspection are `app/services/okf_reference_store.py`. These are independently callable internal services, with no HTTP routes, worker hooks, network client or generation/embedding provider.

## Detection rules and limits

Detector/builder versions are both `1.0.0`. It retains exact Unicode codepoint offsets, exclusive end and original quote. It excludes fenced code, unclosed fences, inline code, escaped links and image links. Content is never executed, fetched or interpreted as a local file path.

Supported explicit forms:

- `See document id <UUID>` / `Refer to document id <UUID>`, optionally with a numeric section.
- Markdown links to the actual internal path `/api/documents/<UUID>`, optionally `/versions/<UUID>` and a numeric/heading fragment. Link text is not used as a title alias.
- `See`, `Refer to` or `Consult` followed by a quoted title, or an exact named Policy/Guide/Handbook/Procedure, optionally a numeric or quoted heading selector.
- `Refer to Section 3 of the Payroll Policy.` and `See Section 2.` (the latter explicitly scopes to the same document).

Bare known title mentions are classified as incidental, never turned into edges. External URLs, file/JavaScript schemes, relative traversal paths and unsupported cue syntax remain private unsupported records. No URL is opened. Numeric `version 1` references are preserved as historical, not guessed from UUID version identities. An explicit version UUID resolves only if it is the indexed active version; other versions are not loaded or rebound.

Names use NFKC, case folding and whitespace collapse, without fuzzy or semantic matching. Limits are 1,000 detected records per source and 256 catalog documents, in addition to existing source/concept limits. Overflow fails explicitly, without partial publication. Technical business aliases such as policy codes are not treated as document IDs unless the existing UUID contract supports them.

## Resolution algorithm and abstention

Document UUIDs and valid internal-link UUIDs take precedence over title lookup. Title references require exact normalized titles. The resolver then uses exact explicit section numbers, exact normalized headings or a simple heading fragment slug. It never silently chooses among duplicate titles/headings.

A document-level reference requires one existing Section concept whose normalized label matches the document title. It does not select the first arbitrary concept. A source reference requires a unique preceding Section concept; absent or repeated ambiguous source headings stay unresolved. Section numbers come from actual source heading syntax, not chunk ordinal or guessed layout. A reference span must be fully contained by a verified original chunk before publication.

Missing documents/sections, renamed titles without a valid current binding, ambiguous candidates, unsupported/historical forms, absent unique source concepts and insufficient chunk evidence produce private issues. No alias history or approximate name substitution is introduced. Renaming or replacing target content can therefore remove eligibility until the structural index and reference discovery are explicitly rebuilt.

One published relationship is kept per directed source/target concept pair, using its earliest resolved, fully supported occurrence. Additional occurrences are retained as private `redundant` support records. This prevents repeated mentions from inflating edge counts while preserving the original evidence for review.

## Storage, migration and provenance

| Table | Contract |
| --- | --- |
| `okf_reference_batches` | Source structural build, catalog hash, deterministic fingerprint, detector/builder versions, status and expected edge/issue counts. At most one published batch per source build. |
| `okf_references` | Independent source/target concepts, builds and versions; endpoint GraphSource witnesses; original reference chunk; exact span/hash; resolution method; literal `REFERENCES`; JSONB evidence. Unique pair per batch. |
| `okf_reference_issues` | Private reference span, classification/reason and original detector record, separate from all traversable relationships. No user-facing issue inspection endpoint. |

Both endpoint witness FKs bind `(witness, concept, build, version)` independently. A separate `(source_version, reference_chunk)` FK prevents cross-version chunk contamination. The source concept's heading witness and the actual reference-text chunk are distinct evidence roles. Evidence retains reference text/span, chunk bounds, source/target hashes and supplied structural locations; no page/heading/location is invented. Detector/builder attribution comes from the immutable batch.

Revision **`f43b02cd1901`**, parent **`f43a019dc901`**, contains literal frozen PostgreSQL DDL. It adds incoming/outgoing indexes and publication/mutation guards. It does not weaken or alter Phase 4.3A constraints. Downgrade removes only these reference tables/functions, preserving structural data.

Database publication checks complete expected counts, published endpoint graph builds, active nondeleted source/target versions, current classification/extracted-text hashes, actual reference chunk bounds/text and exact quoted span/hash. Published batches/rows are immutable until retirement; cascading source/evidence removal retires affected reference batches. Constraints prove scope/provenance/completeness, not the linguistic meaning of arbitrary direct SQL writes; the deterministic publisher and inspector provide that validation. Database writes are trusted internal operations, not a public interface.

## Publication, concurrency and lifecycle

`publish_references` requires the current persisted active, verified administrator. It requires the full eligible indexed catalog, preventing incomplete or permission-filtered candidate sets from falsely resolving duplicate names. A stale/incomplete catalog fails before publication. Indexed eligibility here means a published current structural build and active complete extracted version; embedding readiness is additionally required for inspection.

The service reuses current user/role/document/version/chunk checks. Multi-document locks are acquired in sorted document UUID order, avoiding opposite-direction discovery lock inversion. It validates existing graph concepts and witness mappings against current snapshots. Publication uses a savepoint within the caller's transaction and **never commits**. Counts, private issues, all relationships and retirement of the previous batch are atomic. Identical snapshots/catalog/configuration return the same batch ID. Concurrent same-source/opposite-source discovery and rollback during insertion are tested.

References remain bound to exact endpoint build/version IDs. Source/target replacement, deletion, stale extraction/chunks or retired structural builds make old relationships ineligible. No automatic rebind occurs. After a new target is indexed, an explicit administrator retry can publish a new batch and retire the old missing-target result. Retired evidence is retained; retention/garbage collection and automatic retry scheduling are deferred.

## Authorization and noninterference

`inspect_references` performs one internal adjacency lookup, incoming or outgoing. It returns only verified concept key/title/`REFERENCES` tuples. Before returning an edge it rechecks both endpoint snapshots, current active graph builds, exact endpoint witnesses/reference text, and the existing retrieval predicates: classification/role, deletion, active version, extraction/embedding status, model/dimensions and source chunk embedding eligibility. Disabled/unverified users fail. Unresolved reasons, denied targets, hidden relationship counts and private metadata are not returned.

Inspection validates the **published binding**, not today's global hidden catalog cardinality. Adding an unrelated private document, including a duplicate private title, must not by itself change visible results or reveal its existence. Complete-catalog ambiguity is considered during explicit administrator discovery/rebuild; it is not exposed as an inspection diagnostic. A rebuild may replace a previously published decision, but never silently rebinds the old edge.

The pure resolver assumes caller-supplied source data; it is not authentication. Persistent operations use actual CompanyOS authorization, including PRIVATE being restricted to administrators under current policy. Same-document and cross-document evidence never grants access. There are no production graph endpoints or recursive traversal paths. Any future multi-hop traversal must authorize every intermediate node and all edge evidence before expansion.

## Synthetic evaluation and definitions

Gold fixture: `tests/fixtures/okf_references_v1.json`. **23 standalone source cases and five synthetic target documents**, including HR_ONLY/PRIVATE, duplicate titles/headings, unresolved/unsupported/historical forms and two deliberately unsupported reference wordings. No benchmark manifest or held-out records were used. Gold was authored by the implementation agent and requires independent human adjudication.

Before scoring, `reference-evaluation-02/evaluation-protocol.json` pinned fixture and implementation hashes, denominators, timing and security procedures. No rules or gold labels were changed after quality scoring. `quality-details.json` records every detection/resolution and expected/published pair; full typed synthetic snapshots are preserved in `synthetic-sources.json`.

Detection is occurrence-based: `explicit`/`historical` predictions are compared with internal-reference intent in the gold set, including unsupported wording as misses. Incidental and external/malicious path cases are negatives. Resolution accuracy requires the correct resolved/abstention status and, where resolved, exact target document/concept; missed detections count as incorrect. Conditional accuracy is reported separately and includes expected abstentions. End-to-end relationships use unique source/target concept pairs, with exact target document and normalized label; repeated support is not another gold edge.

| Metric | Actual result |
| --- | --- |
| Detection TP / FP / FN | 17 / 0 / 2 |
| Detection precision / recall / F1 | 100% / 89.4737% / 94.4444% |
| Resolution correct across all gold occurrences | 17/19 = 89.4737% |
| Conditional recognized resolution accuracy | 17/17 = 100% |
| Relationship TP / FP / FN | 9 / 0 / 1 |
| End-to-end relationship precision / recall / F1 | 100% / 90% / 94.7368% |
| Published relationships / cross-document relationships | 9 / 8 (one is within-document) |
| Grounded published provenance | 9/9 = 100% |
| Ambiguous / unresolved issues | 2 / 4 |
| Other private issues | redundant 1, incidental 2, unsupported 3, historical 1 |
| Unauthorized inspection events | 0 across 69 attempts |
| Authorized visible results: employee / hr / admin | 1 / 8 / 9 |
| Concept nodes / unchanged CONTAINS edges | 32 / 2 |
| Weak components before / after REFERENCES, isolates included | 30 / 22 |
| Additional model API calls | 0 |

Failure analysis: `Follow Payroll Policy for approvals.` is a defensible explicit gold reference but outside the fixed cue grammar, so it causes one detection FN and the sole relationship FN. `See Payroll Policies.` also misses reference detection; no target exists under that plural name. These misses were retained rather than adding a score-driven rule or alias. No false-positive edge was observed on this small fixture; this is not a real-world accuracy or significance claim.

One unmeasured warmup plus three pure discovery repetitions per case yielded **69 measurements**: mean **0.285 ms**, p50 **0.282**, p95 **0.581**. Fresh reference publication for **23 committed batches**, including full-catalog validation and locking, measured mean **281.780 ms**, p50 **278.359**, p95 **323.000**. Idempotent repeats were checked separately without claiming their latency. Quantiles use linear interpolation at `(n-1)*q`. These are single-host synthetic measurements while regression ran, not baseline retrieval latency or a production throughput estimate. Full-catalog validation is intentionally conservative and currently expensive.

Representative administrator-visible synthetic graph (restricted nodes stay hidden from unauthorized inspection):

```mermaid
graph LR
    A[Case 1 Guide] -->|REFERENCES| P[Payroll Policy - HR_ONLY]
    B[Case 2 Guide] -->|REFERENCES| S[3 Approval - HR_ONLY]
    P -->|CONTAINS| S
    C[Case 18 Guide] -->|REFERENCES| V[Private Policy - PRIVATE]
```

Two-way `Operations Guide <-> Payroll Policy` references are separately verified by integration tests. No semantic equivalence is implied.

## Tests, migration verification and cleanup

Complete permitted regression: **774 passed, 86 subtests passed, zero failures/errors/skips/exclusions**, exit 0. This includes the existing 724 tests plus 50 reference cases. Pytest took **316.56 seconds** (envelope approximately 317.37). One known already-imported `anyio` assertion-rewrite warning occurred in the existing in-process harness. **155 backend Python files** compiled source-only; phase-owned helpers also compile. No tests were deselected or failures hidden.

Coverage includes grammar/offsets/normalization; identifiers and internal links; incidental/unsupported/code/malicious paths; duplicate and missing targets/headings; historical/current-version behavior; no arbitrary root/source mapping; same-document and cyclic references; idempotent/concurrent publication; endpoint/build/version/chunk FKs; duplicate protection; immutable/incomplete publication; insertion rollback; actual source/target version replacement; unresolved retry; deletion/reclassification/revocation; incoming restricted sources and outgoing restricted targets; and hidden-catalog additions. All existing structural, authorization, ingestion/retrieval, cache/snapshot and benchmark safeguard tests remain included.

The first focused run had **42 passed / 1 failed**: the general title regex shadowed the required `Refer to Section 3 of ...` form. Specific grammar was moved first, after which **47 focused tests passed**. Three additional precedence/restricted-source cases are covered by the final full suite. These logs are preserved. The first evaluation helper stopped on SQLAlchemy result materialization, after persistence/security checks; `.tuples().all()` fixed only the helper, and a new output/schema was used. Gold and runtime rules were unchanged. Its incomplete directory remains preserved.

The final seal initially flagged one whitespace-only line in the new verification helper. It was removed with before/after Python AST equality asserted; the helper recompiled and the seal was repeated. No runtime, fixture, metric or prior artifact changed during that correction.

Real Alembic verification used a newly created disposable database inside the isolated PostgreSQL container: **base -> f43b02cd1901 -> f43a019dc901 -> head -> base**. The reference-only downgrade retained structural tables and their chunk unique constraint. The disposable database was removed. Migration payloads and data-preserving downgrade/re-upgrade are also exercised in disposable test schemas. No application migration ran.

Read-only actual manifest validation occurred only inside existing authorized regression tests: **30 opens**, zero outside-test attempts. There were zero external connection, unauthorized DB, actual held-out retrieval or scoring attempts. New OKF tests cannot open the canonical manifest. Held-out content was not inspected, printed, extracted, graphed or used for implementation.

Preservation checked **1,327 original hashes**: **1,325 unchanged**, exactly two authorized additions to existing files. The overlapping tracked preflight inventory is **1,071 unchanged / 1,073**, with the same exceptions. Removing only the new import and three expected-table lines reconstructs the exact pre-phase bytes, proving no unrelated old lines were normalized. The previously changed Phase 4.3A `document.py` remains unchanged in this phase.

Original isolated PostgreSQL 18.7 / pgvector 0.8.7 logical state is preserved, fingerprint `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`. Only the original public schema and database inventory remain; zero disposable schemas/databases/owned benchmark containers remain. The test container was restored to its originally stopped state. Application database/containers are untouched. Host Git whitespace passes; no staging, deletions, commits, pushes or global configuration changes.

## Artifacts and file changes

Root: `backend/evaluation/results/phase43b-explicit-references-20261209-v1/`. Final `CHECKPOINT.json` / `SHA256SUMS.txt` seal this report, source and evidence. `verification.json` and `compatibility-receipt.json` record preservation and the two authorized existing-file differences. [Persistent recovery checkpoint](PHASE_4_3B_CHECKPOINT.md).

New source: `app/services/okf_references.py`, `app/services/okf_reference_store.py`, `app/models/okf_reference.py`, `alembic/versions/f43b02cd1901_explicit_references.py`; tests `test_okf_references.py`, `test_okf_reference_postgres.py`; gold fixture `tests/fixtures/okf_references_v1.json`. Existing additions: register reference models in `models/__init__.py`; extend the exact model-table inventory in `tests/test_models.py` by the three new tables. New documentation: this report/checkpoint. Phase-owned preflight, migration, regression, evaluation and verification helpers/logs/receipts live under the new result directory.

Execution uses `backend/.venv/Scripts/python.exe` with phase-owned `prepare.py`, `freeze_migration.py`, `run_tests.py --focused --output=focused-01`, `run_tests.py --focused --output=focused-02`, `run_tests.py --output=regression-final`, `migration_roundtrip.py`, `evaluate_references.py` (incomplete first attempt), `evaluate_references.py --output=reference-evaluation-02`, `verify.py`, `seal.py`. No credential is in a command. Logs/XML, exact pytest arguments and exit codes are saved. Outputs are not overwritten; reruns require fresh directories and renewed checks.

Frozen deterministic/semantic baselines and judgments remain unchanged: Simple RAG/AND recall@5 **93.33%**, OR **97%**, OR recall@1 **69%**, OR MRR@5 **88.67%**. No retrieval comparison was rerun or tuned. Frozen protocol SHA-256 remains `5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d`; canonical manifest byte SHA-256 remains `d583f0344bc3b15264d7fb3f304e9abb6ffaba0591cba76edc1fb09d0241773b`. Both semantic snapshots, including the 120-input development cache, prior reports/checkpoints, datasets and judgments match protected hashes. Integrity reads outside tests use raw bytes, never held-out deserialization.

## Limitations and Phase 4.3C boundary

Grammar is deliberately narrow; no approximate matching, alias registry, business-ID resolver, implicit relationship extraction, general Markdown parser or numeric historical-version resolver is supplied. Raw source links/titles are untrusted. Exact complete-chunk support is required, so cross-boundary or normalized/fuzzy chunk alignment remains unsupported. Source/target concepts inherit Phase 4.2 heading limitations; missing or repeated headings reduce connectivity.

The catalog is capped at 256 documents and validated/locked in full for admin publication. An unrelated stale index can block a new discovery until repaired. Large-corpus batching, lock contention, queue/retry scheduling and retired-batch retention need separate operational design. Inspection assumes trusted current snapshots from an internal caller and is not a public permission system or production traversal. SQLAlchemy `create_all` does not install PostgreSQL guards; deployments must use the migration after separate authorization. No deployment or production activation occurred here.

For Phase 4.3C, first define separately typed semantic candidates, evidence requirements, evaluation labels and authorization gates. Preserve explicit REFERENCES and structural CONTAINS as distinct deterministic baselines. Do not infer equivalence/causation from similarity or assign an undefined confidence scale. Any semantic provider call, embedding generation, schema extension or traversal integration requires its own bounded authorization and tests. Use new synthetic/development fixtures with independent review; **do not optimize against the already-scored held-out questions or outcomes**. No semantic discovery or Phase 4.4 traversal has begun.

Phase 4.3B is complete. Stop here; no automatic commits or pushes.
