# Phase 4 Git checkpoint

Date: 2026-12-09. Status: **PASS** for local history organization and verification. Phase 4 development remains paused. No push, merge, dedicated concept embedding job or new retrieval experiment was performed.

## Initial repository state

- Branch: `feature/phase-4-okf`.
- Original HEAD: `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`.
- Local `main`, cached `origin/main` and live remote `main` pointed to that same commit. Remote default: `main`. No remote Phase 4 feature branch or configured feature upstream existed.
- Three modified tracked files: `backend/app/models/__init__.py`, `backend/app/models/document.py`, `backend/tests/test_models.py`. Zero staged changes and zero tracked deletions.
- **13,161 untracked files**: 12,782 disposable pytest files; 345 native experiment artifacts; 34 implementation, fixture, test and report files. The native files included eight historical evaluator sources subsequently committed.
- No unrelated user changes were identified. No reset, stash, clean, history rewrite or deletion was used.

The initial inventory, complete path/size classifications, original reference identities and protected-file hash baseline are retained in `backend/evaluation/results/phase4-git-checkpoint-20261209-v1/`.

## Dependency-aware local commits

Tightly coupled extraction/serialization and schema/persistence changes were kept together with tests so intermediate source trees remained importable. Model registration and model-inventory assertions were staged at their corresponding migration milestone, without overwriting the final worktree.

| Commit | Message | Files | Included work |
| --- | --- | ---: | --- |
| `ed1299af085ece9a4a0642ac891da8ea684ed947` | `docs(evaluation): record deterministic RAG benchmark baseline` | 7 | Phase 4.1 report, compact metrics and evidence, public evidence policy, guarded checkpoint verification wrapper |
| `b2fef4607ed157bfa95997ca5e107e0777103283` | `docs(evaluation): record cached semantic retrieval baseline` | 9 | Phase 4.1.1 frozen report, cache/API accounting, paired metrics, timing protocol and evidence manifest |
| `ac6f96169aef9f94e13f9a39b339b961664c3203` | `feat(okf): implement deterministic extraction and OKF provenance` | 47 | Typed extraction and OKF serialization, unit tests and synthetic gold fixture, specification evidence, metrics, 33 synthetic OKF examples, report/checkpoint |
| `0209e07cf622eb1c2188bc8e127c7bdcdf28d868` | `feat(graph): add structural schema and atomic persistence` | 20 | Graph model/service/store, reversible migration, document relationships and model registration, unit/PostgreSQL tests, graph evidence and documentation |
| `59591067357692c76b9c8e5d9fdbcc4caa00f881` | `feat(graph): add evidence-backed cross-document references` | 17 | Explicit-reference model/discovery/store and migration, registration, tests/fixture, synthetic metrics and documentation |
| `d17915980a9b3dce73a2a7eef1ecaf76da0e8671` | `feat(graph): add pooled pgvector semantic candidate discovery` | 23 | Semantic vector/candidate model, pooling/discovery/store and migration, tests/fixture, synthetic sensitivity/security results, dedicated-embedding plan and documentation |
| `17727eb6f893f057b607ebb8cf582b77582898c4` | `chore(evaluation): preserve byte-exact evidence and replay tools` | 22 | Eight unchanged historical evaluator sources, global/archive manifests, reviewed commit file inventory, execution-boundary notes, final verification summary, narrow frozen-report byte-preservation attributes |
| Recovery tag target | `docs(okf): finalize verified Phase 4 Git checkpoint` | 3 | This report, completed seven-commit file inventory and final integrity summary |

Exact paths for the first seven commits are listed in [commit-files.json](evidence/phase4/commit-files.json). The final documentation commit changes only this file, `docs/rag-benchmark/evidence/phase4/commit-files.json` and `docs/rag-benchmark/evidence/phase4/checkpoint-verification.json`. The full per-commit staged diffs, SHA-256 checksums, security receipts and targeted-test results are retained locally.

The final commit SHA cannot be embedded in its own committed document. The annotated tag `phase-4.3c-pooled-complete` identifies that exact commit; `backend/evaluation/results/phase4-git-checkpoint-20261209-v1/final-receipt.json` records the resolved full commit SHA, tag object SHA and this document's SHA-256 after creation. Resolve independently with:

```powershell
git rev-parse 'phase-4.3c-pooled-complete^{commit}'
git show --stat phase-4.3c-pooled-complete
```

## Security and artifact publication policy

Every candidate and complete new commit-range blob was inspected for real local secret values, common API/token/private-key formats, environment files, database dumps, embedding databases, caches, logs, local absolute workspace/user paths and excessive size. Private environment and isolated Docker credential values were compared in memory without printing them. No secret matches, new held-out content, private company documents, database dumps, credentials or new embedding snapshots were found among the selected additions. New source fixtures, gold and representative outputs are synthetic. This inspection reduces risk; it is not a proof that arbitrary sensitive material could never exist.

No new blob exceeds 1 MiB. Compact public evidence is approximately 1.4 MB across the complete change range before this final documentation addition. The [global export manifest](evidence/phase4/manifest.json) maps **68 public evidence copies** to their original paths, sizes and SHA-256 values. Public copies normalize workspace prefixes and omit per-question/runtime-result arrays; they do not replace or modify frozen native originals. Synthetic gold remains pending independent human review.

Publication decisions are explicit:

| Retained locally, not added | Count | Reason and reproducibility treatment |
| --- | ---: | --- |
| Existing disposable pytest artifacts | 12,782 | Generated test trees and temporary caches; no experiment evidence was deleted |
| Native audit/input/command/host records | 289 | Host-specific paths and redundant/native accounting; exact path/size/hash inventory and public counterpart mappings retained |
| Native runtime outputs | 42 | Logs/XML and duplicate diagnostics; compact test/results summaries published, originals retained |
| Large native retrieval runs | 6 | Approximately 3-14 MB each, with context/vector duplication; exact hashes retained and aggregate metrics published |

The **337 uncommitted native files total 66,199,061 bytes**. All 345 native files are recorded in [native-archive-manifest.json](evidence/phase4/native-archive-manifest.json); eight are now committed historical Python sources. No original file was moved, deleted or rewritten. New checkpoint logs, staged source exports and operational receipts also remain local in the dedicated checkpoint directory.

Exact replay of native audit outputs needs this preserved local archive. A separate private, versioned artifact store with checksums is proposed; **no archive upload, remote storage provisioning or off-machine backup was performed**. Compact Git evidence is not a replacement for those native records. See [REPRODUCTION_NOTES.md](evidence/phase4/REPRODUCTION_NOTES.md) for the historical source scripts and their dependencies. In particular, older baseline scripts deserialize the combined manifest; publishing their unchanged source does not authorize running them under the present held-out restriction.

Local noise was hidden with append-only `.git/info/exclude` entries: scratch directories under the six exact existing Phase 4 run directories, exact native artifact paths and the new checkpoint directory. No global ignore/configuration settings or tracked `.gitignore` were changed. The original exclude prefix was preserved. These rules do not hide entire evaluation results or generic future evidence directories; already tracked evaluator sources remain tracked despite their local exclusion entries. The complete rule list is in the local `local-exclusions.json` receipt.

The pre-existing public history already contains evaluation manifests and frozen snapshots. They were not introduced by this checkpoint and remain unchanged. That historical dataset is not a confidential or untouched hold-out; future genuinely blind evaluation needs protected data storage outside the public repository. No history rewriting or canonical-content inspection was performed to address that separate limitation.

## Exact bytes and reproducibility

Git's existing automatic line-ending conversion initially stored two newly added frozen reports as LF while their verified on-disk originals were CRLF. An additive follow-up commit restores their exact original bytes, using **two explicit `-text` attributes** and CR-at-EOL-aware whitespace checks. It does not amend the earlier commits, normalize historical files or change global Git configuration.

| Frozen report | Original, final worktree and final Git blob SHA-256 |
| --- | --- |
| `PHASE_4_1_BASELINE_v1.0.0.md` | `b02daee7d156c964abddf7a32288667ae6ca8b501057e6c1ca98c8b9aa91040f` |
| `PHASE_4_1_1_SEMANTIC_BASELINE_v1.0.0.md` | `0953d69cc1a7125253e19194a6e89bc962750158410f64288a0f577badea6680` |

Only newly created public evidence exports were normalized to LF. Their public-copy checksums now match the actual Git blobs; original artifact checksums are unchanged. The eight historical evaluator sources retain exact original bytes. Byte-identical export entries were selectively refreshed in the index after normalization; no source changes resulted.

All **1,549 pre-recorded protected paths** were checked: **1,548 are byte-identical**, and `.gitattributes` has only the reviewed append-only addition above. There are zero unexpected protected changes. This includes the canonical manifest (raw hashing only outside tests), existing snapshots, Phase 3 benchmark artifacts/protocol and original Phase 4 source/report/evaluation files. No frozen implementation receipt or protocol fingerprint was silently replaced. The original ingestion, chat, retrieval, embedding and authorization implementations are unchanged from the starting commit; new graph modules remain separate from production execution.

## Verification actually executed

The staged source of each implementation milestone was exported from the index and checked independently. Targeted tests used that exported source, not future worktree implementations:

| Milestone | Passing tests | Exit code |
| --- | ---: | ---: |
| Phase 4.1 database URL validation | 4 | 0 |
| Phase 4.1.1 | Documentation/JSON inspection and staged compilation; no separate runtime tests | 0 |
| Phase 4.2 extraction/serialization and model inventory | 65 | 0 |
| Phase 4.3A graph and PostgreSQL/model inventory | 47 | 0 |
| Phase 4.3B explicit references and PostgreSQL/model inventory | 58 | 0 |
| Phase 4.3C pooled candidates and PostgreSQL/model inventory | 49 | 0 |

An initial staged-source launcher attempt stopped before test collection because its recovery-envelope path was outside the export. The verification helper was corrected before the first commit and rerun successfully; this was a verification-tool issue, not a hidden test exclusion or algorithm change.

Final full permitted regression command, run from the repository root:

```powershell
backend/.venv/Scripts/python.exe backend/evaluation/verify_phase4_checkpoint.py --output backend/evaluation/results/phase4-git-checkpoint-20261209-v1/full-regression
```

That output directory is now frozen; use a new directory for any separately authorized rerun.

- **815 tests passed, 86 subtests passed**; zero failures, errors, skips, deselections or exclusions. Exit code **0**; pytest duration **329.166 seconds**.
- Full `backend/tests` and authorized repository-recovery tests were included, with PostgreSQL integration enabled.
- Source-only compilation: **162 backend Python files**, plus **8 archived evaluator sources**; exit code **0**. The increase from the prior 161-file count is the new verification wrapper. Compilation did not import evaluators or produce bytecode caches.
- Regression guards: **0 external connection attempts, 0 unauthorized database attempts, 0 actual held-out retrieval attempts, 0 actual held-out scoring attempts**.
- Existing regression tests performed **30 authorized read-only manifest validations**; zero outside-test content-read attempts. No actual held-out content is included in new reports or agent inspection.
- Isolated PostgreSQL **18.7**, pgvector **0.8.7**, loopback port **55432**, database `companyos_test`. Application database and live provider environment settings were disabled. External sockets were blocked.
- Isolated database logical fingerprint before/after: `236c5e1deef070a848375bbb4a548c3869c357fd6fa402deffffd4b8195878d7`. Only the original `public` schema remained; zero temporary schemas and zero disposable benchmark containers remained. The original container was returned to its stopped state.
- **Zero provider API calls or spending**; no embeddings generated, held-out execution/scoring, graph experiments, migrations against the application database or production activation.

The full suite verified implementation commit `d17915980a9b3dce73a2a7eef1ecaf76da0e8671`. Subsequent commits publish archival sources, evidence, attributes and this checkpoint. `backend/app`, `backend/tests`, `backend/alembic` and the verification wrapper remain byte-identical to that tested state. No previous test result is being applied to changed runtime code.

Complete test output, XML, exit/accounting receipts, access audit, compilation list and cleanup results remain in the local checkpoint directory. The public [verification summary](evidence/phase4/checkpoint-verification.json) records their hashes and aggregate results.

## Final Git state and recovery

At completion, `feature/phase-4-okf` contains **eight new local commits**, with no merges or rewritten commits. `main` and live remote `main` remain at the original `87a5c90a1e3d9e6641b617d9e195eceaf768ab34`; the feature branch is eight commits ahead of that base. No corresponding remote feature branch/upstream exists, so an upstream ahead/behind count is undefined rather than described as synchronized.

Final verification requires and records: zero staged files, zero modified tracked files, zero visible untracked files, zero tracked deletions and zero conflicts; working/index/range whitespace checks pass; `git fsck --full --no-dangling` passes. Preserved local artifacts are ignored, not deleted. All pre-existing branches, tags and rollback references retain their identities. The only new reference is the annotated `phase-4.3c-pooled-complete` tag at the verified final documentation commit.

The local post-tag `final-receipt.json` records the final commit/tag identities, report hash, final file counts, source identity check, security inspection, reference comparison and final command exit codes. It supplements this committed document without creating a self-referential commit hash.

## Remaining boundaries and recommended push strategy

- Dedicated concept embeddings remain pending explicit bounded API authorization and their outstanding operational prerequisites. Pooled chunk vectors are not dedicated concept embeddings.
- Synthetic extraction/reference/semantic-candidate metrics remain limited fixtures with implementation-authored judgments. This checkpoint makes no claim of RAG or answer-quality improvement from graph traversal.
- No production graph traversal/ingestion integration was enabled. Production Simple RAG remains the default. Future development must not tune against already scored held-out questions/outcomes.
- Native archive durability and genuinely protected future evaluation data need a separate storage decision. No uploads were made.

After reviewing this checkpoint and obtaining separate push authorization, publish **only the feature branch and this tag**, then open a reviewed integration request. Recheck the remote state first; do not push `main`, all tags or force updates:

```powershell
git fetch origin
git push -u origin feature/phase-4-okf
git push origin phase-4.3c-pooled-complete
```

These commands are recommendations only and were not executed. Stop here; do not resume Phase 4.3C.1 or Phase 4.4 as part of this Git checkpoint.
