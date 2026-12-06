"""Freeze the compatibility receipt and future commands; execute none of them."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[3]
sys.path.insert(0,str(ROOT/'backend'))
from app.services.benchmark_heldout import implementation_hashes, digest, authorize

def main():
    verification=json.loads((OUT/'verification.json').read_text())
    tests=json.loads((OUT/'focused-tests.json').read_text())
    assert verification['status']=='PASS' and tests['exit_code']==0
    protocol_sha=verification['protocol_sha256']
    relative=OUT.relative_to(ROOT).as_posix()
    receipt_path=OUT/'readiness_receipt.json'
    common=(f"--protocol '.\\docs\\rag-benchmark\\FINAL_EVALUATION_PROTOCOL_v1.0.0.json' --expected-protocol-sha256 '{protocol_sha}' "
        f"--readiness-receipt '.\\{str(receipt_path.relative_to(ROOT))}' --expected-readiness-sha256 $readinessSha256")
    python="& '.\\backend\\.venv\\Scripts\\python.exe'"
    dataset="--dataset '.\\backend\\evaluation\\datasets\\enterprise_v1\\evaluation_manifest.json'"
    fingerprint="--expected-fingerprint '99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a'"
    preparation=(f"{python} '.\\backend\\evaluation\\build_semantic_snapshot.py' {dataset} {fingerprint} {common} "
        "--split test --authorize-test-preparation --model gemini-embedding-2 --expected-document-embeddings 60 "
        "--expected-query-embeddings 140 --maximum-requests 220 --request-interval-seconds 1 "
        "--output '.\\backend\\evaluation\\results\\phase35-semantic-heldout-v1'")
    commands={'dry_run':preparation+' --dry-run','live_generation':preparation+' --execute-live'}
    for strategy,short in [('exact_pgvector_cosine','vector'),('hybrid_vector_lexical_rrf','and'),('hybrid_vector_lexical_or_rrf_v1','or')]:
        command=(f"{python} '.\\backend\\evaluation\\run_benchmark.py' {dataset} {fingerprint} {common} "
            f"--split test --allow-held-out --authorize-test-replay --provider semantic-snapshot-v1 --strategy {strategy} "
            "--embedding-snapshot '.\\backend\\evaluation\\results\\phase35-semantic-heldout-v1' --snapshot-model gemini-embedding-2 "
            "--expected-snapshot-manifest-sha256 $approvedSnapshotManifestSha256 --expected-snapshot-sqlite-sha256 $approvedSnapshotSqliteSha256 "
            f"--mode retrieval_only --top-k 5 --repetitions 1 --output '.\\backend\\evaluation\\results\\phase35-final-{short}-v1'")
        if short!='vector':command+=' --hybrid-vector-depth 20 --hybrid-lexical-depth 20 --hybrid-rrf-k 60'
        commands['replay_'+short]=command
    commands['scoring']=(f"{python} '.\\backend\\evaluation\\evaluate_benchmark.py' {dataset} {common} --authorize-test-scoring "
        "--locked-run '.\\backend\\evaluation\\results\\phase35-final-vector-v1\\run.json' "
        "--locked-run '.\\backend\\evaluation\\results\\phase35-final-and-v1\\run.json' "
        "--locked-run '.\\backend\\evaluation\\results\\phase35-final-or-v1\\run.json' "
        "--output '.\\backend\\evaluation\\results\\phase35-final-scoring-v1'")
    receipt=dict(status='PASS',phase='3.5.3e.1',client_date='2026-12-06',client_timezone='Asia/Calcutta',
        protocol_path='docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json',protocol_sha256=protocol_sha,
        implementation_hashes=implementation_hashes(),changed_files=verification['changed_files'],
        approved_compatibility_changes=[
            'Allowlisted streaming projection skips label VALUES before deserialization; preparation ID/text/split, replay adds only role/category and source mapping context.',
            'Explicit test-preparation/replay/scoring flags plus trusted frozen protocol, dataset byte/semantic hashes, exact 30-document/60-chunk/140-query scope, readiness receipt and fresh outputs.',
            'Scoped 220-attempt provider, four attempts per input, shared 20 retry reservations, 200 single-input operations, serial access, one-second pacing, pinned retries and continuous dispatch deadline.',
            'Test-only snapshot spec adapter reuses original validation and writer/replay integrity; original development SnapshotSpec and exact legacy runner-digest exception remain unchanged.',
            'Replay projects no answer labels, pins the common snapshot and preparation binding; complete/clean raw runs receive exclusive hash-lock sidecars.',
            'Scoring requires separate authorization and all three mutually compatible raw locks before canonical label loading; paired reporting reuses existing evaluator/arithmetic unchanged.',
        ],
        evidence=dict(focused_tests=dict(exit_code=0,passed=100,deselected=3,seconds=tests['elapsed_seconds'],log='focused-tests.log',details='focused-tests.json',junit='focused-tests.xml',
            excluded='Real canonical-manifest development preflight, real-manifest preparation-failure test, and database execution integration test; generated synthetic fixture coverage used instead.'),
            compilation=verification['compilation'],git_checks=dict(status='PASS',details='verification.json',tracked_diff_check_exit=0,staged_changes_check_exit=0,
                no_index='Expected no-index content-difference exit 1 is recorded; no whitespace diagnostics. Existing LF-to-CRLF Git warnings remain informational.'),
            database_cleanup=verification['database_cleanup'],network_or_database_connection_attempts=tests['network_attempts'],real_canonical_manifest_open_attempts_in_tests=tests['real_manifest_open_attempts'],
            unchanged_preserved_inputs=verification['unchanged_preserved_input_count'],authorized_modified_preserved_inputs=verification['authorized_frozen_file_changes'],
            frozen_semantic_files_unchanged=verification['immutable_implementation_files_verified'],aggregate_ast_unchanged=True,legacy_snapshot_exception_ast_unchanged=True),
        current_authorization=dict(live_api_calls=0,real_held_out_question_inspection=False,real_held_out_label_inspection=False,
            real_snapshot_generation=False,real_held_out_retrieval=False,real_held_out_scoring=False,canonical_writes=False,judgment_acceptance=False),
        future_request_plan=dict(document_embeddings=60,query_embeddings=140,planned_successes=200,maximum_attempts=220,shared_extra_retries=20,
            per_input_attempts=4,concurrency=1,minimum_dispatch_spacing_seconds=1,sdk_attempts=1,timeout_ms=30000,continuous_dispatch_deadline_seconds=900),
        future_commands=commands,command_variables=dict(readinessSha256='Bind to the SHA-256 of this receipt recorded in READINESS.sha256 and the handoff; no self-referential field.',
            approvedSnapshotManifestSha256='Unknown until separately authorized generation. Explicitly approve the sealed completed snapshot manifest digest before replay.',
            approvedSnapshotSqliteSha256='Unknown until separately authorized generation. Explicitly approve the sealed SQLite digest before replay.'),
        remaining_requirements=[
            'Separate explicit authorization to read only the actual 140 test ID/text inputs for a dry run/preparation; none were inspected in this implementation checkpoint.',
            'Separate live authorization for one fresh 60+140 job, maximum 220 outbound attempts with the frozen retry/rate/deadline policy; usable private credential/account permission/quota and a fresh output path.',
            'A complete verified snapshot and explicitly approved manifest/SQLite pins shared by all three strategies; mutable model-alias limitations remain unchanged.',
            'Separate three-strategy offline replay authorization, an available owned disposable runtime, and no production connection. No real database execution was tested in this checkpoint.',
            'Separate canonical held-out scoring authorization after all three raw artifacts are finalized and locked. No tuning, canonical/judgment changes, retries of failed runs or automatic restarts.',
        ],
        readiness='Synthetic compatibility implementation and focused verification passed. Ready for separately authorized snapshot preparation; zero current permission to execute it.',
        limitations=['No actual held-out data, live service, production path or real database execution exercised.',
            'Receipt/flags/hashes are explicit procedural authorization and integrity controls, not an OS access-control or signed authenticity system.',
            'All primary judgments remain original canonical; model-assisted development labels and the optional human queue remain unaccepted.',
            'The mutable embedding alias and one-pass descriptive latency limits are unchanged.'],
        created_at_utc=datetime.now(timezone.utc).isoformat())
    receipt_path.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    receipt_sha=digest(receipt_path)
    (OUT/'READINESS.sha256').write_text(f'{receipt_sha}  readiness_receipt.json\n',encoding='utf-8')
    # Verify the actual production trust pin accepts the new receipt without
    # reading any dataset or constructing a provider/retrieval/scoring service.
    for action in ('prepare','replay','score'):
        authorize(protocol_path=ROOT/receipt['protocol_path'],expected_protocol_sha256=protocol_sha,
            readiness_receipt=receipt_path,expected_readiness_sha256=receipt_sha,explicit=True,action=action)
    prelude=("FUTURE POWERSHELL COMMANDS - from repository root. NOT executed by this checkpoint.\n"
        "Each stage requires separate user authorization. A dry-run still projects real test text and is NOT authorized now.\n"
        "Output paths must be absent; never overwrite or choose an automatic alternate/restart.\n"
        f"$readinessSha256 = '{receipt_sha}'\n"
        "$approvedSnapshotManifestSha256 and $approvedSnapshotSqliteSha256 must be assigned the exact sealed values from separate future approval, after complete generation. They cannot be known at this checkpoint.\n"
        "Only live generation needs a privately supplied GEMINI_API_KEY; never place it on the command line.\n\n")
    (OUT/'FUTURE_COMMANDS.txt').write_text(prelude+'\n\n'.join(name+'\n'+command for name,command in commands.items())+'\n',encoding='utf-8')
    report=f'''CompanyOS Phase 3.5.3e.1 - Held-out evaluation readiness
PASS - synthetic compatibility implementation and verification only.
Frozen protocol retained unchanged: {protocol_sha}
Readiness receipt: {receipt_path}
Readiness SHA-256: {receipt_sha}

Files changed: seven existing compatibility files plus three new files (two services and one synthetic test module). Full list and old/new hashes: verification.json. Reviewable diff: compatibility_diff.patch. Existing pre-task working changes are preserved.
Label-free projection: trusted frozen protocol and readiness hashes, pinned dataset byte/semantic fingerprints, exact approved corpus/query identities/counts. JSON label values are lexically skipped rather than loaded and removed. Preparation returns ID/text/split only; replay adds role/category/source context. No relevance, expected-answer, answerability, forbidden-source label, rubric or evaluation outcome attribute enters the retrieval question view. No actual held-out record was opened/deserialized.
Scoped budgeting: 60 corpus +140 query inputs, 200 planned successes, 220 attempted calls maximum, 20 extra retries globally, at most four attempts per input, single-input serial operations, >=1 second spacing, SDK transport attempts=1, 30-second timeout and one continuous 900-second dispatch deadline. No resetting deadlines/caps, cache mixing, auxiliary APIs or automatic restarts. Retry-After >60 seconds aborts immediately in the held-out scope; development budget remains <=132.
Replay/scoring: explicit stage-specific authorization; same pinned verified snapshot for all three strategies; no test label loader during replay. Successful complete clean runs get exclusive raw hash locks. Missing/changed/incomplete/failed or differently bound runs are rejected before labels. Scoring requires all three matching locks and separate approval; original evaluator and aggregate arithmetic are preserved.
Tests: 100 passed, 3 intentionally deselected, exit 0; generated fixtures/client doubles/clocks only, plus repository-root CLI --help verification. Guards reported zero network/database connection attempts and zero actual manifest open attempts. Exact exclusions and all results are recorded. Initial scoped Retry-After test exposed an edge case; fixed and the complete focused suite passed. Earlier sandbox pytest fixture directories were inaccessible; authorized host tests used fresh directories.
Compilation: {verification['compilation']['files']} Python source files compiled in memory, exit 0.
Git: authorized host tracked/untracked whitespace checks PASS, staged changes check exit 0. No-index exit 1 means file content differs from NUL and is not a whitespace failure; only existing CRLF warnings remain. No staging, commits or pushes.
Integrity: {verification['unchanged_preserved_input_count']} original inputs unchanged; only the seven explicitly authorized operational baseline files changed. Sixteen immutable retrieval/security/metric/formatting files remain exact; legacy snapshot exception and macro aggregate ASTs remain unchanged. Frozen protocol, all existing benchmark artifacts/snapshots/cache, annotations and canonical files are preserved.
Database cleanup: not applicable; no database/container started or connected. Synthetic runner stops before its mocked database boundary; zero socket connections were attempted. No dependency/migration or production change.

Remaining blockers: explicit permission for real test-text projection and a bounded live preparation job; private credential/account quota and fresh output path; then a complete snapshot with approved hashes; then separately authorized offline replay in an owned runtime and post-lock canonical scoring. No further implementation blocker found by the synthetic tests. Real database execution and live provider behavior were deliberately not exercised.
Readiness: ready for separately authorized snapshot generation under the frozen 220-attempt plan. This receipt grants no live/test-data/replay/scoring permission. Do not treat synthetic score results as held-out results or accept model-assisted judgments.
Exact future command forms are in FUTURE_COMMANDS.txt and this receipt. Snapshot hash variables must be bound from future explicit approval after generation; no fabricated future digest is supplied.
STOP: synthetic implementation and verification complete. No actual held-out preparation, retrieval/scoring, API calls, canonical mutation, judgment acceptance or production execution performed.
'''
    (OUT/'FINAL_REPORT.txt').write_text(report,encoding='utf-8')
    (OUT/'CHECKPOINT.txt').write_text(f'''RECOVERABLE READINESS CHECKPOINT
Phase: 3.5.3e.1
Status: PASS - synthetic implementation ready; real execution remains unauthorized.
Frozen protocol: docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json
Protocol SHA-256: {protocol_sha}
Readiness receipt: {relative}/readiness_receipt.json
Readiness SHA-256: {receipt_sha}
Review compatibility_diff.patch, verification.json and focused-tests.json. Check READINESS.sha256 and ARTIFACT_SHA256SUMS.txt; compare receipt implementation_hashes with current files before any future stage. Do not run the old freeze verifier expecting every operational file to retain its old hash: authorized changes are recorded separately here; no frozen fingerprint was replaced.
Original development SnapshotSpec and the precise legacy development digest exception remain unchanged. Test support uses a scoped spec adapter with exact identities, not a broadened legacy waiver.
Do not reset or clean the pre-existing dirty workspace, and do not rerun test helpers using an existing pytest basetemp. All stored test datasets/vectors/score artifacts in this directory are generated fixtures, not actual held-out evidence.
Next step: obtain explicit permission for the bounded actual test-text dry-run/preparation stage described in FUTURE_COMMANDS.txt. API authorization is still zero. A new snapshot job has 200 planned successful inputs and at most 220 attempted calls; no automatic restart/resume or cap reset.
No actual held-out text/labels were inspected. No real snapshot, API, database, retrieval or scoring was executed; no judgments/canonical data were changed; no dependencies/migrations, production changes, commits or pushes.
''',encoding='utf-8')
    files=sorted(p for p in OUT.iterdir() if p.is_file() and p.name!='ARTIFACT_SHA256SUMS.txt')
    (OUT/'ARTIFACT_SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in files),encoding='utf-8')
    print(json.dumps(dict(status='PASS',readiness_receipt=str(receipt_path),sha256=receipt_sha,focused_tests=100,compilation_files=verification['compilation']['files'],actual_api_calls=0),indent=2))

if __name__=='__main__':main()
