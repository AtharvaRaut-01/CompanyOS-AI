"""Produce human-readable checkpoint/report; no runtime preparation or execution."""
import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
NAME = 'FINAL_EVALUATION_PROTOCOL_v1.0.0.json'

def load(name):
    return json.loads((OUT/name).read_text(encoding='utf-8'))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    protocol = load(NAME)
    receipt = load('protocol_freeze_receipt.json')
    digest = receipt['protocol_sha256']
    assert sha(OUT/NAME) == sha(ROOT/receipt['protocol_path']) == digest
    groups = load('implementation_checksums.json')
    core_digest = hashlib.sha256(json.dumps(groups['retrieval_algorithms_and_security'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    text = f'''CompanyOS - Phase 3.5.3d.4 - Final evaluation protocol freeze
Client date: 6 December 2026 (Asia/Calcutta)

1. Protocol freeze: PASS
Experimental decisions are frozen in protocol v1.0.0. Held-out execution readiness remains BLOCKED on the operational prerequisites below. No held-out preparation, live API calls, retrieval execution, judgment acceptance or canonical changes occurred.

Protocol: {receipt['protocol_path']}
SHA-256: {digest}
Recoverable identical copy: {OUT/NAME}
Dataset: {protocol['dataset']['dataset_id']} version {protocol['dataset']['dataset_version']}
Dataset fingerprint: {protocol['dataset']['fingerprint']}
Canonical manifest SHA-256: {protocol['dataset']['canonical_manifest_sha256']}
Corpus fingerprint: {protocol['dataset']['corpus_fingerprint']}

2. Frozen strategies and shared settings
Primary control: exact_pgvector_cosine; exact cosine ascending and chunk UUID ascending, final K=5.
Primary experimental candidate: hybrid_vector_lexical_or_rrf_v1; vector depth 20, lexical depth 20, equal weights 1:1, RRF k=60, PostgreSQL English plain-query lexemes combined with OR, final K=5.
Historical secondary comparator: hybrid_vector_lexical_rrf; the same depths/weights/k with PostgreSQL English plain-query AND.
RRF uses exact rational sum 1/(60+rank), deduplicates original chunk UUID across branches, and breaks final ties by ascending UUID. Raw branch scores do not enter fusion. All authorization/lifecycle/model predicates run before SQL ordering/LIMIT; hybrid union and executor revalidation remain mandatory.
Shared: gemini-embedding-2, 768 dimensions, task_type unspecified, title-prefix-v1, exact UTF-8 prepared inputs. Documents: 'title: <exact title> | text: <exact chunk>'; queries: 'title: none | text: <exact query>'. Chunking 700 target/100 overlap/100 minimum/800 maximum with whitespace token counting and the existing extractor. No rewriting, reranking, ANN index or generation.
Plan one retrieval-only execution for all 140 test questions per strategy: 420 total attempts. Fixed order: control, historical AND, OR. Stable ascending query IDs, no filters/limit/shuffle, no warm-up queries. Each strategy uses a fresh owned disposable database and the same finalized snapshot bytes. No parameter tuning.
Exact code fingerprints are recorded in implementation_checksums.json and the protocol. All eight implementation hashes carried by the saved three-way hybrid artifact match the current files; existing metric implementation hashes also match. Repository HEAD alone is insufficient because the workspace is already dirty.

3. Canonical versus exploratory annotation policy
Original canonical judgments remain the exclusive primary final-evaluation labels, with original source boundaries and answerability. All 2,008 model-assisted annotations remain pending human adjudication; none is accepted or merged.
Expanded model-assisted DEVELOPMENT results remain a separately labeled exploratory analysis. Canonical development recall: control/AND .9333, OR .9700; exploratory: .9443/.9443/.9800. These are different judgment policies and are never pooled with held-out results.
Preserve the 208-item queue for optional future review. Comprehensive human adjudication is explicitly deferred by user instruction and is not a blocker for the canonical-primary protocol. Limitations remain: sparse judgments, unjudged candidate positions, incomplete independent annotation, overlapping broad/nested sources, and no exhaustive corpus-wide relevance claim. This freeze does not turn canonical or model labels into newly human-approved ground truth.

4. Metrics, denominators, failures and security
Primary: paired question-macro known-relevant source recall@5, OR minus control. A known relevant source is canonical grade >=2. Credit only a complete continuous union of its verified source-character intervals within the same document/version in the first five candidates. Partial support is reported separately.
Primary denominator: common control/OR question IDs with non-unanswerable canonical status, at least one known positive, successful execution and verified provenance; one planned repetition. Its exact size is deliberately unknown until authorized scoring. Report all 140 intended attempts and every exclusion/failure. Do not reuse the development denominator of 50 or infer test labels from metadata.
Secondaries: MRR@5, Hit@5, candidate precision@5 with judgment coverage/unjudged counts, DCG@5, complete/partial source IDs and counts, paired wins/ties/losses, retrieval and executor latency. Preserve candidate maximum-complete-source grade, binary threshold 2, precision denominator K=5, DCG gain 2^grade-1 and existing macro arithmetic. A short successful ranking retains the K=5 denominator. Undefined and failed values are not zero.
For each paired secondary metric, use its common defined question set and report N/exclusions. Judgment coverage includes safe successful unanswerable questions; ordinary quality means exclude them. Historical comparisons are secondary only. W/T/L uses tolerance 1e-12; undefined pairs are excluded, not ties.
Latency: retrieval_ns includes in-memory query-vector lookup plus SQL/lexical/fusion; total_ns includes executor authorization. Report count, mean, median P50, nearest-rank P95, min/max and paired differences. Snapshot embedding, Docker/corpus/index setup and ingestion are separate. One pass and fixed strategy order support descriptive latency only.
Keep candidate recall/nDCG, formal essential/fact coverage, generated-answer correctness, faithfulness, abstention accuracy, generation latency and unsupported token costs undefined/unavailable. No significance or production-quality claims.
Final completion requires all 420 attempts accounted for without failed/skipped/missing attempts and ZERO forbidden, inaccessible or unverifiable evidence events, including supplied/diagnostic evidence where applicable. Any security/provenance failure blocks final quality claims. Preserve failures and partial artifacts; no automatic retries, successful-empty replacement, cap reset, rerun or tuning. Valid-subset results from an incomplete run are descriptive only.

5. Held-out snapshot plan
Metadata-only projection verified 60 development IDs and 140 test IDs with no overlap. It decoded only top-level metadata/split IDs; question records, text and labels were not deserialized. The canonical file was byte-hashed and the questions array lexically skipped. See split_metadata_receipt.json.
All 60 old corpus prepared-input hashes match the frozen formatting. However, the old snapshot records an unpinned gemini-embedding-2 alias without an immutable provider revision. Equal alias/dimensions/input hashes cannot prove an old corpus vector and a newly generated query vector use the same model revision.
Selected plan: generate a FRESH complete snapshot containing 60 corpus embeddings plus 140 held-out query embeddings, in one bounded sequential job. Do not extend/mix the old development snapshot or reuse its document/query vectors. Preserve the old manifest, vectors and cache. A fresh bounded job minimizes cross-date mixing but cannot prove absence of alias drift inside the job; record timestamps and a resolved revision only if actually returned.
Freeze expected IDs/versions/ordinals, exact input hashes, source checksums, corpus/dataset fingerprints, split=test, model/dimensions/format, exact post-extension code hashes and vector hashes. Complete status only after all 200 entries, finite nonzero 768-vectors, SQLite integrity/checksum, no missing/extra entries and read-only replay verification. Use one immutable snapshot across all strategies, no network fallback, and verify hashes before/after every run. Do not broaden the existing legacy development runner-digest exception.

6. Exact proposed API budget and authorization
200 planned successful embeddings = 60 corpus chunks + 140 held-out queries.
MAXIMUM 220 outbound embedding attempts in one shared ledger; 20 additional attempts for retries. At most three retries/four total attempts per input, subject to the shared cap. Reserve before dispatch and count errors, timeouts and uncertain outcomes. No extra smoke/probe, token-count, generation or auxiliary API calls. No request deduplication/cache savings are assumed.
One request at a time, minimum one second between dispatches, SDK transport attempts=1, 30-second request timeout. One continuous 900-second provider dispatch deadline, never reset between stages; an already dispatched request may consume its timeout. Record full build elapsed. Local pacing is not a provider-quota guarantee.
Retry only transport/timeouts and HTTP 408/429/>=500. Preserve existing bounded backoff and honor Retry-After; a required delay over 60 seconds stops the job. Nontransient errors, credentials/permission failures, invalid vectors or identity mismatch stop without automatic restart.
The old cap of 132 is insufficient even for the 140-query-only path, and is 68 below the 200-base fresh build. The historical 123/132 development attempts are not an allowance for this new job.
CURRENT live API authorization: ZERO calls. A separate explicit user prompt must authorize disclosure of the 60 synthetic corpus chunk inputs and 140 held-out query texts to Gemini, model/dimensions/format, one new output directory, shared 220-attempt cap, retries/rate/deadline and stop rules. It does not authorize labels, retrieval/scoring, production changes or another job. Attempt budget is not a verified monetary estimate.

7. Required minimal implementation changes (planned, not performed)
The current builder CLI/config, SnapshotSpec, build_snapshot_plan and semantic replay BatchConfig are development-only; builder/provider caps are <=132; reporter permits only development. The current load_dataset parses all questions and labels before split selection, so it cannot be called for label-blind test preparation.
Add a narrow allowlist projection that checks the frozen raw manifest hash and selects only metadata/documents/splits and test ID/text for preparation. No expected answers/facts, relevance/forbidden IDs, rubric, answerability or authoring sidecars may be deserialized by preparation. For later authorized retrieval, add operational role/category metadata without answer labels. Canonical labels are released only to an authorized offline scorer after all raw retrieval files are hash-locked.
Extend existing builder/CLI/spec guards to explicitly opted-in split=test, exact 60+140 counts and scoped 220 cap, preserving development defaults/132 behavior. Pin retries/backoff/timeout settings. Reuse the existing writer/read-only verifier; no schema redesign, retrieval modification, dependency or production change is needed.
Before execution, narrowly extend replay runner and reporter opt-ins for test, preserve metric arithmetic and add paired reporting through a report adapter. Use generated synthetic fixtures/fake clients to verify all guards without genuine held-out text/labels. Record a reviewed diff, exact post-change hashes, test results and protocol digest in an implementation-readiness receipt. Current hashes remain the baseline; do not spoof old/new hashes.

8. Freeze artifacts
Authoritative protocol: {receipt['protocol_path']}
Protocol SHA-256: {digest}
Checkpoint bundle: {OUT}
Files: identical JSON protocol copy, PROTOCOL.sha256, FINAL_REPORT.txt, CHECKPOINT.txt, NEXT_BOUNDED_PROMPTS.txt, implementation_checksums.json, snapshot_review.json, split_metadata_receipt.json, protocol_freeze_receipt.json, preserved_inputs.json, verification.json, FREEZE_SHA256SUMS.txt, and the local freeze/handoff/verification scripts.
Original audit, 208-item queue, 2,008 annotations, saved runs/evaluations, corpus, snapshots and cache remain hash-preserved. No commits/pushes or cleanup were performed.

9. Remaining operational blockers
(a) Explicitly scoped split/projection/budget/replay/report compatibility changes and fixture-only verification, with exact post-change receipt.
(b) Separate API authorization, privately usable credential and account quota confirmation.
(c) A successfully prepared, fully verified fresh common snapshot with sealed hashes.
(d) Separate bounded held-out replay/scoring authorization and an owned disposable runtime matching the recorded software/database identity.
Comprehensive human annotation is deferred, not required as a new gate for this canonical-primary protocol. Sparse-label limitations and the mutable-alias limitation remain disclosed even after operational blockers clear.

10. Next bounded prompts
NEXT_BOUNDED_PROMPTS.txt provides three separate authorizations: implementation-only/no held-out data; then one 220-attempt snapshot job with no labels/retrieval; then fixed three-way offline replay and post-lock canonical scoring. Do not infer any of these authorizations from this checkpoint. Stop here before preparation or execution.
'''
    (OUT/'FINAL_REPORT.txt').write_text(text,encoding='utf-8')
    checkpoint = f'''RECOVERABLE CHECKPOINT - CompanyOS Phase 3.5.3d.4
Protocol version: 1.0.0
Status: PASS - experimental decisions frozen; operational execution blocked.
Authoritative protocol: {receipt['protocol_path']}
Identical recovery copy: {NAME}
Protocol SHA-256: {digest}
Retrieval/security group digest (canonical JSON path->SHA map): {core_digest}
Dataset fingerprint: {protocol['dataset']['fingerprint']}
Canonical manifest SHA-256: {protocol['dataset']['canonical_manifest_sha256']}
Corpus fingerprint: {protocol['dataset']['corpus_fingerprint']}
Historical snapshot manifest SHA-256: {protocol['snapshot_policy']['previous_development_snapshot']['manifest_sha256']}
Historical snapshot SQLite SHA-256: {protocol['snapshot_policy']['previous_development_snapshot']['sqlite_sha256']}
Model annotation SHA-256: {protocol['frozen_annotation_policy']['model_annotation_sha256']}
Human queue: 208 pending; SHA-256 {protocol['frozen_annotation_policy']['optional_human_queue_sha256']}
Repository HEAD: {protocol['environment']['repository']['head']}
Branch: {protocol['environment']['repository']['branch']}
Pre-existing tracked statuses: {protocol['environment']['repository']['tracked_status_count']}; types {protocol['environment']['repository']['status_type_counts']}.
Do not reset/clean/stage the pre-existing dirty workspace. Exact frozen per-file hashes are authoritative; HEAD alone does not identify this working implementation.

Resume procedure:
1. Verify PROTOCOL.sha256 and FREEZE_SHA256SUMS.txt without loading question records. Compare the docs and recovery protocol copies byte-for-byte.
2. Read the protocol and FINAL_REPORT.txt. Run the local verify_freeze.py if resuming this unchanged checkpoint; it hashes original inputs and checks only metadata receipts and development artifacts, never calls a provider/planner/retriever.
3. Preserve prior audit/annotation/queue/raw artifacts. No canonical or model grade is accepted by this freeze.
4. Execute only the next explicitly authorized stage from NEXT_BOUNDED_PROMPTS.txt. The first stage is implementation-only with generated fixtures. Baseline hashes for permitted operational files will change only under its reviewed readiness receipt; all algorithm/format/metric semantics remain frozen.
5. Before any API job, bind exact new implementation hashes to this protocol digest. Do not copy the legacy runner digest into a fresh test snapshot. Before any scoring, hash-lock all raw replay runs.

Completed here: read-only implementation review, metadata-only 60/140 scope check, historical 60-document prepared-input compatibility check, fingerprint preservation, frozen protocol/report/checkpoint artifacts.
Not performed: runtime implementation changes, held-out text/label inspection, snapshot creation, live calls, retrieval/scoring, judgment acceptance, canonical mutation, production action, dependency installation, commits or pushes.
Next blocker: user authorization for narrow implementation-only work. A 220-attempt API plan is proposed, NOT authorized.
'''
    (OUT/'CHECKPOINT.txt').write_text(checkpoint,encoding='utf-8')
    prompts = f'''NEXT BOUNDED AUTHORIZATION PROMPTS - separate stages, none executed or implied now
Always name protocol {protocol['protocol_id']} v1.0.0 and SHA-256 {digest}.

STAGE A - implementation-only readiness
Implement only the planned held-out split/projection/budget/replay/report harness compatibility for this protocol. Preserve every frozen retrieval/ranking, formatting/chunking, metric and authorization semantic. Preserve development defaults and 132-attempt scope. Add explicit test-preparation authorization with exact 60-document/140-query scope, shared 220 cap, no hidden retries, and label-free projections. Add reporter/test replay opt-ins without changing arithmetic. Use generated synthetic fixtures and fake clients only: no original held-out question records/text/labels, no API calls, no retrieval execution on the genuine dataset, no canonical modifications, new dependencies, production changes, commits or pushes. Produce a minimal reviewed diff, test results, post-change implementation hashes and a readiness receipt bound to the protocol SHA. Stop before reading held-out text or preparing the snapshot. If the change requires retrieval/format/metric semantics to change, stop for a versioned amendment instead.

STAGE B - one bounded live snapshot preparation (requires Stage A PASS)
Explicitly authorize reading only the 140 test ID/text inputs by a label-free preparation program from the frozen canonical bytes, and sending those query texts plus all 60 approved synthetic corpus chunks to Gemini gemini-embedding-2 with 768 dimensions, unchanged title-prefix-v1 inputs and no task_type. Authorize ONE new complete snapshot job with 200 planned successful embeddings, MAXIMUM 220 outbound attempts including at most 20 extra retries globally, at most four attempts per input, one request at a time, minimum one-second dispatch spacing, SDK attempts=1, 30-second timeout, one unreset 900-second dispatch deadline, and the exact protocol backoff/Retry-After/abort rules. Authorize no count-token/probe/generation calls. Require a new explicit output directory outside the dataset; proposed path backend/evaluation/results/phase35-semantic-heldout-v1 (abort if it exists, never overwrite or auto-create an alternate job). Privately verify credential/account permission/quota; never print secrets or raw query text. Require zero held-out label projection or authoring-sidecar access. Use no old vector/cache mixing. Preserve incomplete artifacts on failure and stop; no automatic restart/cap reset/resume. Record input/vector/code/protocol/job hashes and complete-snapshot verification. Stop before retrieval or label-based scoring. API preparation permission does not authorize any other stage.

STAGE C - fixed offline held-out replay and post-lock canonical scoring (requires Stage B complete)
Name the exact finalized manifest SHA-256, SQLite SHA-256, implementation-readiness receipt SHA-256 and this protocol SHA. Explicitly authorize retrieval-only semantic snapshot replay for all 140 frozen test questions, ONE pass per strategy in control -> historical AND -> OR order, K=5, frozen hybrid 20/20/equal/60 settings, 420 total intended query/strategy attempts, no provider calls or generation. Use separate owned disposable databases/outputs, identical snapshot bytes, exact frozen code/runtime identities, zero forbidden/inaccessible/unverifiable events, and all protocol failure gates. No additional warm-up/query retries, filters, tuning, label changes, production actions, commits or pushes. Do not load answerability/relevance/forbidden/expected-answer labels during replay. Hash-lock all three immutable raw runs first. Then explicitly authorize the offline scorer to load only the canonical test labels for reporting under the frozen paired denominators/undefined rules; they must never feed retrieval or selection. Preserve all failures and exclusions, mark incomplete runs non-final, report primary OR-minus-control recall and every fixed secondary/historical result, separate exploratory development analysis, and stop without tuning or accepting judgments. Any recovery job needs separate approval.
'''
    (OUT/'NEXT_BOUNDED_PROMPTS.txt').write_text(prompts,encoding='utf-8')
    print(json.dumps(dict(report=str(OUT/'FINAL_REPORT.txt'), checkpoint=str(OUT/'CHECKPOINT.txt'), protocol_sha256=digest, next_stage='implementation_only_not_yet_authorized'),indent=2))

if __name__ == '__main__':
    main()
