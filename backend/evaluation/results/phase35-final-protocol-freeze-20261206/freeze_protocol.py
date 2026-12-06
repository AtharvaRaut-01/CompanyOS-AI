"""Create protocol artifacts without loading question records or executing services.

The mixed-split manifest is opened only for an opaque byte checksum and a
top-level metadata projection. Its questions value is lexically skipped; no
question text, answerability, expected answer, relevance or forbidden label is
deserialized. This is a freeze/checkpoint utility, not a snapshot implementation.
"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys

OUT = Path(__file__).resolve().parent
BACKEND = OUT.parents[2]
ROOT = BACKEND.parent
RESULTS = OUT.parent
AUDIT = RESULTS / 'phase35-annotation-audit-20261205'
REVIEW = RESULTS / 'phase35-relevance-review-20261205'
SNAPSHOT = RESULTS / 'phase35-semantic-development-20261204'
DATASET = BACKEND / 'evaluation/datasets/enterprise_v1/evaluation_manifest.json'
PROTOCOL_NAME = 'FINAL_EVALUATION_PROTOCOL_v1.0.0.json'
DATASET_SHA = 'd583f0344bc3b15264d7fb3f304e9abb6ffaba0591cba76edc1fb09d0241773b'
DATASET_FINGERPRINT = '99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a'
ANNOTATION_SHA = 'f675627431d323a6f2eb6237fe807cd79cad31873c985ae319ddbca489fad0dd'

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def canon(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')

def nonspace(stream):
    while True:
        char = stream.read(1)
        if not char or char not in b' \t\r\n':
            return char

def lexical_value(stream, first, capture):
    """Skip a JSON value without decoding strings within unselected values."""
    data = bytearray(first) if capture else None
    def take(char):
        if capture:
            data.extend(char)
    if first == b'"':
        escaped = False
        while True:
            char = stream.read(1)
            if not char:
                raise ValueError('unterminated JSON string')
            take(char)
            if escaped:
                escaped = False
            elif char == b'\\':
                escaped = True
            elif char == b'"':
                break
    elif first in (b'{', b'['):
        depth, quoted, escaped = 1, False, False
        while depth:
            char = stream.read(1)
            if not char:
                raise ValueError('unterminated JSON structure')
            take(char)
            if quoted:
                if escaped:
                    escaped = False
                elif char == b'\\':
                    escaped = True
                elif char == b'"':
                    quoted = False
            elif char == b'"':
                quoted = True
            elif char in (b'{', b'['):
                depth += 1
            elif char in (b'}', b']'):
                depth -= 1
    else:
        while True:
            char = stream.read(1)
            if not char or char in b' \r\n\t,}]':
                if char in (b',', b'}', b']'):
                    stream.seek(-1, 1)
                break
            take(char)
    return bytes(data) if capture else None

def metadata_only(path):
    allowed = {'schema_version', 'dataset_id', 'dataset_version', 'fingerprint', 'splits', 'source_file_checksums'}
    result = {}; skipped = []
    with path.open('rb') as stream:
        assert nonspace(stream) == b'{'
        while True:
            first = nonspace(stream)
            if first == b'}':
                break
            assert first == b'"'
            key = json.loads(lexical_value(stream, first, True))
            assert nonspace(stream) == b':'
            value = lexical_value(stream, nonspace(stream), key in allowed)
            if key in allowed:
                assert key not in result
                result[key] = json.loads(value)
            else:
                skipped.append(key)
            separator = nonspace(stream)
            if separator == b'}':
                break
            assert separator == b','
    assert 'questions' in skipped and 'questions' not in result
    assert set(result) == allowed
    return result, skipped

def main():
    audit = load(AUDIT / 'audit_report.json')
    assert load(AUDIT / 'audit_verification.json')['status'] == 'PASS'
    assert audit['annotation_validation'] == 'PASS'
    assert sha(DATASET) == DATASET_SHA
    metadata, skipped = metadata_only(DATASET)
    assert metadata['fingerprint'] == DATASET_FINGERPRINT
    dev_ids, test_ids = metadata['splits']['development'], metadata['splits']['test']
    assert len(dev_ids) == len(set(dev_ids)) == 60
    assert len(test_ids) == len(set(test_ids)) == 140 and not set(dev_ids) & set(test_ids)
    assert len(metadata['source_file_checksums']) == 30
    metadata_receipt = dict(status='PASS', manifest_sha256=DATASET_SHA, dataset_fingerprint=DATASET_FINGERPRINT,
        decoded_top_level_fields=sorted(metadata), skipped_top_level_fields=skipped,
        development_count=60, held_out_count=140, held_out_split_name='test', split_ids_disjoint=True,
        development_id_set_sha256=hashlib.sha256(canon(sorted(dev_ids)).encode()).hexdigest(),
        held_out_id_set_sha256=hashlib.sha256(canon(sorted(test_ids)).encode()).hexdigest(),
        question_records_deserialized=0, held_out_text_or_labels_emitted=False,
        explanation='Only top-level metadata and split IDs were decoded. The questions array was lexically skipped without decoding its keys or values. No dataset loader, snapshot planner, provider or retrieval function was called.')
    save(OUT / 'split_metadata_receipt.json', metadata_receipt)
    input_paths = [DATASET, AUDIT/'FINAL_REPORT.txt', AUDIT/'audit_report.json', AUDIT/'audit_verification.json', AUDIT/'AUDIT_SHA256SUMS.txt', REVIEW/'PACKAGE_MANIFEST.json']
    # Preserve every original input already guarded by the annotation audit.
    prior_inputs = load(AUDIT / 'input_preservation_after.json')['hashes']
    for name, digest in prior_inputs.items():
        assert sha(Path(name)) == digest, name
        input_paths.append(Path(name))
    for line in (AUDIT / 'AUDIT_SHA256SUMS.txt').read_text().splitlines():
        digest, name = line.split('  ', 1)
        path = AUDIT/name
        assert sha(path) == digest
        input_paths.append(path)
    queue_path = AUDIT/'human_adjudication_queue.jsonl'
    queue = [json.loads(line) for line in queue_path.read_text(encoding='utf-8').splitlines()]
    assert len(queue) == len({x['pair_review_id'] for x in queue}) == 208
    assert all(x['human_grade'] is None and x['review_status']=='pending_human_adjudication' for x in queue)
    annotations = REVIEW/'reviewer/model_assisted_20261205/model_assisted_judgments.jsonl'
    assert sha(annotations) == ANNOTATION_SHA
    runs = {}; reports = {}
    for st in ('vector', 'and', 'or'):
        run = RESULTS/f'phase35-threeway-{st}-20261205/run.json'
        evaluation = RESULTS/f'phase35-threeway-{st}-20261205-evaluation/evaluation.json'
        runs[st] = load(run); reports[st] = load(evaluation)
        input_paths += [run, evaluation]
        assert runs[st]['configuration']['top_k'] == 5
        assert set(runs[st]['configuration']['selected_question_ids']) == set(dev_ids)
        assert runs[st]['dataset_fingerprint'] == DATASET_FINGERPRINT
        assert runs[st]['source_file_checksums'] == metadata['source_file_checksums']
        assert reports[st]['raw_artifact_sha256'] == sha(run)
    core_names = ['hybrid_retrieval_strategy.py', 'vector_retrieval_strategy.py', 'lexical_retrieval_strategy.py',
        'reciprocal_rank_fusion.py', 'retrieval_revalidation.py', 'retrieval_contracts.py', 'document_retrieval.py', 'benchmark_executor.py', 'document_access.py']
    metric_names = ['benchmark_metrics.py', 'benchmark_retrieval_evaluator.py', 'benchmark_mapping.py']
    operational_names = ['benchmark_snapshot_builder.py', 'benchmark_embedding_snapshot.py', 'benchmark_live_provider.py', 'benchmark_runner.py', 'benchmark_reporting.py']
    formatting_names = ['embedding_service.py', 'benchmark_embedding_cache.py', 'document_extraction.py', 'document_chunking.py']
    groups = {}
    for category, names in [('retrieval_algorithms_and_security', core_names), ('metric_arithmetic_and_mapping', metric_names), ('operational_harness_baseline', operational_names), ('embedding_and_chunking_semantics', formatting_names)]:
        groups[category] = {f'backend/app/services/{name}': sha(BACKEND/'app/services'/name) for name in names}
    other_paths = ['backend/app/services/benchmark_dataset.py', 'backend/app/services/benchmark_isolation.py', 'backend/app/services/benchmark_queue.py',
        'backend/app/workers/ingest_documents.py', 'backend/app/config.py', 'backend/app/models/__init__.py', 'backend/app/models/document.py',
        'backend/app/models/user.py', 'backend/app/models/role.py', 'backend/evaluation/build_semantic_snapshot.py', 'backend/evaluation/run_benchmark.py',
        'backend/evaluation/evaluate_benchmark.py', 'backend/requirements.txt', 'backend/app/services/document_service.py']
    groups['supporting_schema_cli_and_environment'] = {name: sha(ROOT/name) for name in other_paths}
    for name, digest in runs['or']['configuration']['strategy_configuration']['implementation_checksums'].items():
        assert sha(BACKEND/'app/services'/name) == digest
    for name, digest in reports['or']['evaluator_code_sha256'].items():
        assert sha(BACKEND/'app/services'/name) == digest
    for values in groups.values():
        input_paths += [ROOT/name for name in values]
    snapshot_manifest = load(SNAPSHOT/'manifest.json')
    snapshot_report = load(SNAPSHOT/'build-report.json')
    assert snapshot_manifest['status'] == snapshot_report['status'] == 'complete'
    assert len(snapshot_manifest['documents']) == 60 and len(snapshot_manifest['queries']) == 60
    assert sha(SNAPSHOT/'vectors.sqlite3') == snapshot_manifest['sqlite_sha256']
    assert sha(SNAPSHOT/'manifest.json') == snapshot_report['snapshot']['manifest_sha256']
    # Independently verify the historical document input format without rebuilding
    # extraction, asking a provider, or reading held-out questions.
    planned_documents = {(x['document_id'], x['version'], x['ordinal']): x['input_sha256'] for x in snapshot_manifest['documents']}
    checks = 0
    for document in runs['vector']['corpus']['mapping']:
        assert sha(BACKEND/'evaluation/datasets/enterprise_v1'/f'documents/{document["dataset_document_id"]}.txt') == document['checksum']
        for chunk in document['chunks']:
            key = (document['dataset_document_id'], document['dataset_version'], chunk['ordinal'])
            # A document need not appear in Vector's returned top five. Read its
            # title from the already checksum-verified synthetic corpus header.
            title = (BACKEND/'evaluation/datasets/enterprise_v1'/f'documents/{document["dataset_document_id"]}.txt').read_text(encoding='utf-8-sig').splitlines()[1]
            prepared = f'title: {title} | text: {chunk["chunk_text"]}'
            assert hashlib.sha256(prepared.encode()).hexdigest() == planned_documents[key]
            checks += 1
    assert checks == 60
    documents = dict(sorted(metadata['source_file_checksums'].items()))
    baseline_artifacts = {st: dict(run_path=str((RESULTS/f'phase35-threeway-{st}-20261205/run.json').relative_to(ROOT)),
        run_sha256=sha(RESULTS/f'phase35-threeway-{st}-20261205/run.json'),
        evaluation_path=str((RESULTS/f'phase35-threeway-{st}-20261205-evaluation/evaluation.json').relative_to(ROOT)),
        evaluation_sha256=sha(RESULTS/f'phase35-threeway-{st}-20261205-evaluation/evaluation.json'),
        configuration_fingerprint=runs[st]['configuration_fingerprint'], canonical_recall_at_5=reports[st]['aggregate']['metrics']['known_relevant_source_recall']['mean']) for st in runs}
    software = {name: version(name) for name in ['google-genai', 'httpx', 'pydantic', 'sqlalchemy', 'psycopg', 'pgvector']}
    status = subprocess.check_output(['git','status','--porcelain','--untracked-files=no'], cwd=ROOT, text=True)
    repo = dict(head=subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip(),
        branch=subprocess.check_output(['git','branch','--show-current'], cwd=ROOT, text=True).strip(),
        tracked_status_sha256=hashlib.sha256(status.encode()).hexdigest(), tracked_status_count=len(status.splitlines()),
        status_type_counts=dict(Counter(line[:2] for line in status.splitlines())),
        caveat='Pre-existing dirty/untracked workspace. Per-file SHA-256 fingerprints, not HEAD alone, identify the frozen implementation. No staging, commit, push or cleanup performed.')
    shared = dict(top_k=5, embedding_provider='gemini', embedding_model='gemini-embedding-2', dimensions=768,
        document_prepared_input='title: {exact_document_title} | text: {exact_chunk_text}',
        query_prepared_input='title: none | text: {exact_question_text}', encoding='UTF-8', task_type=None,
        input_format='title-prefix-v1', text_normalization_for_embedding='none; exact prepared UTF-8 bytes',
        chunking=dict(target=700, overlap=100, minimum=100, maximum=800, token_counter='whitespace-offline-v1', extractor='document-extraction-v2'),
        corpus_documents=30, corpus_chunks=60, mode='retrieval_only', generation=None, rewriting=False, reranking=False,
        approximate_vector_index=False, extra_retrieval_calls=False, repetitions=1,
        question_order='Ascending stable question ID from the complete frozen test split; no role/category filters, limit, shuffling or cherry-picking.',
        seed=None, trusted_roles='employee/HR/admin users created only in each owned disposable database',
        stable_chunk_id='UUID5(NAMESPACE_URL, dataset_fingerprint/document_id/version/ordinal)',
        held_out_attempts_per_strategy=140, planned_strategy_executions=3, total_planned_retrieval_attempts=420,
        strategy_order=['exact_pgvector_cosine', 'hybrid_vector_lexical_rrf', 'hybrid_vector_lexical_or_rrf_v1'],
        strategy_order_rationale='Retain the established fixed three-way run order and one fresh owned database per strategy. No extra warm-up queries; latency order/cache effects remain a disclosed limitation.')
    hybrid = dict(vector_depth=20, lexical_depth=20, effective_vector_depth=20, effective_lexical_depth=20,
        rrf_k=60, weights=dict(vector=1, lexical=1), fusion='Sum 1/(60+one_based_component_rank), exact rational accumulation; absent branch contributes zero.',
        deduplication='Original chunk UUID across branches; reject within-branch duplicates or conflicting provenance/text.',
        tie_break='Ascending chunk UUID after descending exact RRF score; component raw scores never enter fusion.',
        lexical_ranking='PostgreSQL english to_tsvector(chunk text), ts_rank descending, chunk UUID ascending; no additional lexical index or parser change.')
    strategies = [dict(strategy_id='exact_pgvector_cosine', role='primary_control', final_top_k=5,
        candidate_ranking='Exact pgvector cosine distance ascending, chunk UUID ascending, SQL authorization/lifecycle/model predicates before LIMIT.',
        fusion=None, dense_candidate_depth=5),
        dict(strategy_id='hybrid_vector_lexical_or_rrf_v1', role='primary_experimental_candidate', final_top_k=5,
            lexical_query_mode='english_plain_or_v1', lexical_query='Bound raw query -> PostgreSQL plainto_tsquery(english) -> replace canonical spaced conjunction separators with disjunction; empty remains empty.', **hybrid),
        dict(strategy_id='hybrid_vector_lexical_rrf', role='historical_secondary_comparator', final_top_k=5,
            lexical_query_mode='english_plainto_tsquery_and', lexical_query='Bound raw query -> PostgreSQL plainto_tsquery(english), unchanged conjunction.', **hybrid)]
    for st in ('and','or'):
        frozen = runs[st]['configuration']['strategy_configuration']
        assert all(frozen[key] == hybrid[key] for key in ('vector_depth','lexical_depth','effective_vector_depth','effective_lexical_depth','rrf_k','weights'))
    protocol = dict(
        protocol_id='companyos-final-retrieval-evaluation', protocol_version='1.0.0', checkpoint_phase='3.5.3d.4', client_date='2026-12-06', client_timezone='Asia/Calcutta',
        decision_status='FROZEN', checkpoint_validation='PASS', execution_readiness='BLOCKED_ON_LISTED_OPERATIONAL_PREREQUISITES',
        authorization_scope='This checkpoint authorizes protocol artifacts and read-only implementation/metadata review only. It authorizes zero live requests, zero held-out text/label inspection, zero snapshot preparation, zero retrieval executions and zero canonical judgment changes.',
        frozen_annotation_policy=dict(primary='Original canonical judgments and original source boundaries/answerability, pinned by the canonical manifest byte hash and dataset fingerprint. No model overlay in primary held-out scoring.',
            exploratory='Preserve the expanded model-assisted DEVELOPMENT analysis only, labeled exploratory and pending human adjudication. No expanded held-out annotation pass or pooled regrading is planned.',
            model_annotation_file=str(annotations.relative_to(ROOT)), model_annotation_sha256=ANNOTATION_SHA, model_annotations=2008,
            human_adjudication='Comprehensive human adjudication is explicitly deferred by the user. It is not an operational blocker for this canonical-judgment protocol. No original or model-assisted judgment is newly approved by this freeze.',
            optional_human_queue_path=str(queue_path.relative_to(ROOT)), optional_human_queue_sha256=sha(queue_path), queue_size=208,
            audit_report_path=str((AUDIT/'FINAL_REPORT.txt').relative_to(ROOT)), audit_report_sha256=sha(AUDIT/'FINAL_REPORT.txt'),
            supersedes='The prior audit recommendation to wait for comprehensive adjudication before protocol freeze is replaced only by this explicitly requested canonical-primary scope decision. Prior artifacts and all initial grades are preserved.',
            limitations=['Canonical judgments remain sparse and incompletely independently reviewed. Known-source recall is not exhaustive relevance recall.',
                'The model-assisted development gains are not independently validated truth, and cannot justify merging labels or interpreting higher judgment coverage as retrieval improvement.',
                'Unanswerable/ambiguous flags and broad/nested source boundaries remain canonical; no alternative-fact coverage is inferred.']),
        dataset=dict(dataset_id=metadata['dataset_id'], dataset_version=metadata['dataset_version'], fingerprint=DATASET_FINGERPRINT,
            canonical_manifest_path=str(DATASET.relative_to(ROOT)), canonical_manifest_sha256=DATASET_SHA,
            corpus_fingerprint=snapshot_manifest['corpus_fingerprint'], source_file_checksums=documents,
            development_questions=60, held_out_questions=140, held_out_split_literal='test',
            held_out_id_set_sha256=metadata_receipt['held_out_id_set_sha256'], development_id_set_sha256=metadata_receipt['development_id_set_sha256'],
            held_out_ordinary_metric_denominator='Not inspected or inferred at freeze. Compute only after separately authorized offline scoring from canonical flags and defined outcomes.',
            metadata_receipt='split_metadata_receipt.json', no_held_out_question_records_deserialized=True),
        shared_configuration=shared, strategies=strategies,
        analysis=dict(primary_contrast='hybrid_vector_lexical_or_rrf_v1 minus exact_pgvector_cosine',
            primary_metric='Paired question-macro known-relevant source recall@5',
            historical_comparisons='Report fixed AND as historical/secondary. No alternative primary contrast, best-variant selection or parameter adjustment after held-out access.',
            paired_estimand='For each question, average only defined successful safe repetitions within strategy (one planned), then compare on the common eligible question set with equal question weights.',
            primary_denominator='Intersection of the control and OR question IDs with canonical answerability != unanswerable, at least one canonical grade>=2 source, successful execution and verified provenance. Publish N, all excluded IDs/reasons, intended 140 attempts per strategy, and per-strategy failure counts.',
            secondary_denominators='Use pair-specific common defined question sets for paired secondary metrics and report those sets. Also show all-three common-set diagnostics for three-way tables. Judgment coverage includes safe successful originally unanswerable questions; quality metrics do not.',
            acceptance='A completed final comparison requires all 420 planned retrieval attempts to be accounted for, no missing/skipped attempts or failed attempts, and every security/integrity gate to pass. If execution is incomplete, preserve artifacts and report descriptive valid-subset results only, explicitly non-final.',
            metric_definitions=dict(
                relevant_threshold=2, source_recall='Number of deduplicated known-relevant sources completely covered by the first five candidates divided by canonical known-relevant source count. Union normalized source intervals only within identical source/document/version. Partial is separate and earns no complete-source credit.',
                candidate_grade='Maximum grade among judged sources completely covered within that ONE candidate; missing judgments remain unjudged. Preserve candidate ranks; do not expand source annotations into candidate slots.',
                candidate_precision='Relevant candidates in top five / 5, including short/empty successful rankings in the fixed denominator; always display judgment coverage and unjudged counts.',
                judged_precision='Relevant candidate hits / judged candidate positions, undefined if none; diagnostic only, never replaces conventional precision.',
                mrr='1 / first relevant candidate rank or 0 if none, then question macro; undefined if no known relevant source.',
                hit='1 if any relevant candidate in top five, otherwise 0; undefined if no known relevant source.',
                dcg='Sum (2^grade - 1) / log2(rank+1) across the candidate ranking. Marginal grade 1 has gain 1; unjudged has no credited gain.',
                judgment_coverage='Judged candidate positions / 5; record all missing ranks/unjudged counts separately.',
                complete_partial='Report complete and partial known-relevant source IDs per question, macro counts, summed question/source-pair totals and known-positive denominators. Micro ratios are separately labeled diagnostics.',
                wins_ties_losses='Per common defined question, experimental score >, =, < control score. Numeric tolerance 1e-12. Exclude undefined pairs rather than marking ties. Report N/exclusions and analogous historical comparisons.',
                arithmetic='Mean defined successful repetitions within question, then equal-weight question macro across the specified common set. Do not pool questions by source count or mix the development and test splits.'),
            undefined=['candidate recall','candidate nDCG','formal essential-source coverage','fact/alternative-source coverage','generated-answer correctness','faithfulness','abstention accuracy','generation latency and token cost'],
            unanswerable='Retain the existing reporter policy: ordinary quality/source-coverage means excluded; judgment coverage diagnostics retained. Nonempty retrieval is not a failed-abstention label.',
            latency=dict(stages=['retrieval_ns','total_ns'], retrieval='In-memory snapshot query-vector lookup plus SQL, lexical/fusion work where applicable; no network embedding or pacing.',
                executor='Recorded executor total includes retrieval and authorization/revalidation; corpus preparation, Docker start, snapshot embedding and setup are separate.',
                summaries='Count, arithmetic mean, median P50, nearest-rank P95 sorted[ceil(.95*n)-1], minimum and maximum per strategy. Also report paired control/OR per-question latency differences on the common safe-success set.',
                invalid='Exclude null/unexecuted stages; preserve failed-attempt latency if available and list missing values. No fabricated stage breakdown.',
                scope='One pass with fixed strategy order and a fresh owned database per strategy. Descriptive latency only; no statistical-significance or production-throughput claims.'),
            claims='No p-values, confidence intervals, significance, generated-answer-quality claims or automatic production promotion in protocol v1.0.0. Report point estimates, paired differences, W/T/L, denominators and limitations.'),
        security_gates=dict(required_events=dict(forbidden_retrieved=0,inaccessible_retrieved=0,unverifiable_retrieved=0,forbidden_supplied=0,inaccessible_supplied=0,unverifiable_supplied=0),
            require='All source/candidate/document/version mappings and exact raw chunk hashes verified. No missing mapping or restricted evidence may be converted to relevance grade 0 or a safety pass.',
            authorization='Trusted isolated users; employee COMPANY, HR COMPANY+HR_ONLY, admin all three. SQL filters apply independently before LIMIT in every dense/lexical branch, followed by full-union and executor revalidation.',
            lifecycle='Current active version, not deleted, extraction/embedding complete, correct model and 768 dimensions, non-null embeddings.',
            scope='Check all returned candidates and hybrid diagnostic/component unions where recorded, including below-final-K identities; all must remain authorized before diagnostics are released.',
            isolation='Owned disposable database/container only, no application DATABASE_URL, no production data or history. Zero conversation/message rows. Reuse the existing ownership/cleanup checks; no new infrastructure.',
            response='Any forbidden, inaccessible, unverifiable, stale, misbound or changed evidence event invalidates final quality claims. Stop, preserve failure artifacts, investigate without tuning or relabeling. No automatic bypass or fallback.'),
        failure_rules=dict(snapshot='Incomplete builds are never replayable. Preserve per-input progress and accounting; no automatic restart, cap reset, retrying successful inputs, silent resume or partial mixing. A new job needs explicit authorization.',
            retrieval='One attempt per question/strategy. Record every failure/skipped attempt; no successful-empty substitution and no automatic query retry. Database/provenance/security faults abort the run; already persisted rows remain evidence.',
            metrics='Failed or unverifiable attempts contribute no ordinary metric, never zero. Failed/nonpaired IDs and exclusions remain visible. A security failure blocks the final comparison even if a surviving subset scores well.',
            drift='Any corpus/source/configuration/hash mismatch stops before use. Algorithm/metric drift requires a versioned protocol amendment before held-out access, never a fingerprint rewrite.'),
        snapshot_policy=dict(selected='Fresh complete corpus-plus-held-out-query snapshot; a new immutable output directory, no historical cache reads/writes or corpus-vector reuse.',
            expected_document_embeddings=60, expected_query_embeddings=140, expected_logical_entries=200,
            previous_development_snapshot=dict(path=str(SNAPSHOT.relative_to(ROOT)), manifest_sha256=sha(SNAPSHOT/'manifest.json'), sqlite_sha256=sha(SNAPSHOT/'vectors.sqlite3'),
                corpus_vectors=60, development_queries=60, provider_attempts=snapshot_report['provider_requests']['attempted'], status='Preserved for development only; not extended or relabeled as test.'),
            structural_compatibility='All 60 saved corpus document/version/ordinal/prepared-input hashes match the existing exact title-prefix format and corpus fingerprint. Identical model alias/dimension/input settings alone do not establish compatible model revision.',
            alias_limitation='gemini-embedding-2 is an unpinned mutable alias in the existing artifact; no immutable provider model revision is recorded. A fresh single bounded job reduces cross-date corpus/query mismatch but cannot prove the alias stayed constant during the job.',
            revision_metadata='Record requested alias, start/end UTC, SDK version, and resolved provider revision only if actually returned. Do not invent an immutable version or compare regenerated vectors as necessarily bit-identical.',
            reuse_decision='A query-only build needs at least 140 calls, already above 132, and would combine new queries with old alias-era corpus vectors. It is not selected or authorized for the primary final run.',
            common_vectors='All three strategies must replay the very same finalized manifest and SQLite bytes, document vectors and query vectors; no per-strategy provider calls or fallback. Integrity-check before and after every run.',
            identity='Bind the unchanged dataset byte hash/fingerprint, corpus fingerprint, test split, exact expected 60 document IDs/versions/ordinals/input hashes, 140 test IDs/input hashes, model, dimensions, formatting, implementation fingerprints and vector hashes.',
            integrity='Existing snapshot schema-v1 fields suffice if split=test is explicitly supported. Require complete status, exact key/count sets, finite nonzero 768-vectors, per-vector hash, SQLite checksum and integrity_check, no extra entries, and post-build replay verification. Hashes are integrity controls, not signatures.',
            publication='Manifest stays incomplete until every planned entry and checksum passes. Bind protocol SHA and implementation-readiness receipt in a separately hashed preparation authorization/build receipt; do not silently alter legacy manifest fields.',
            no_legacy_waiver='Do not broaden snapshot_replay_spec legacy runner-digest substitution. A fresh test snapshot uses exact post-extension implementation hashes and never the development exception.'),
        proposed_api_preparation=dict(status='NOT_AUTHORIZED_OR_EXECUTED', provider='Gemini embeddings only', model='gemini-embedding-2', dimensions=768,
            planned_document_inputs=60, planned_held_out_query_inputs=140, planned_successful_embeddings=200,
            maximum_outbound_attempts=220, shared_retry_allowance=20, maximum_retries_per_input=3, maximum_attempts_per_input=4,
            accounting='One embedding input per request, no cache/input deduplication in request planning; reserve a shared attempt before every dispatch, including failed, timed-out or uncertain-outcome dispatches. Per-input cap and shared 220 cap both apply. Retries may consume at most 20 additional attempts over 200 base inputs.',
            auxiliary_api_requests=0, token_count_api_requests=0, smoke_or_probe_requests=0, generation_requests=0,
            sdk_transport_attempts=1, request_timeout_ms=30000, parallel_requests=1, minimum_dispatch_interval_seconds=1.0,
            local_rate_policy='At most one dispatch per second, no concurrent requests; local pacing is not evidence of provider quota. Verify account permission/quota before authorization; credentials must never appear in files or logs.',
            provider_dispatch_deadline_seconds=900, deadline_scope='One provider instance and one continuous dispatch deadline across document and query stages; never reset. An already dispatched request may consume its up-to-30-second timeout. Report full build elapsed separately.',
            transient_retries='Only transport/timeouts and HTTP 408, 429 or >=500, within both caps and dispatch deadline. Existing ordinary backoff: 1,2,4... seconds capped at 30. For 429, honor Retry-After and existing 5*2^retry backoff capped at 60; requested wait >60 seconds stops instead of extending the job.',
            no_retry='Authentication/permission failures, other nontransient 4xx, rejected/empty/dimension-invalid/nonfinite/zero vectors, source/input/hash mismatch, or absent credentials abort safely without automatic restart.',
            success_gate='Exactly 60 validated document entries and 140 validated query entries; 200 successful embeddings, attempted<=220, accounting reconciled with zero unresolved dispatches, complete immutable snapshot, no label exposure.',
            money='This is an API-attempt cap, not a verified monetary or token-cost estimate. No pricing lookup or billing claim is made.',
            required_authorization='A separate explicit user instruction must authorize sending all 60 synthetic corpus chunk inputs and all 140 held-out query texts to Gemini, alias/model/dimensions/format, one new snapshot job, maximum 220 attempted calls and this retry/rate/deadline policy. Preparation permission excludes held-out labels, retrieval, scoring, production actions and automatic restart.'),
        label_separation=dict(checkpoint='Metadata only: 140 count and ID-set digest from existing split metadata. No held-out question record, text or label deserialized.',
            preparation='After explicit API authorization only, a scoped projection selects metadata/documents/splits and each test question ID/text, validating the frozen byte hash first. It must not deserialize or expose expected_answer, expected_facts, relevance, relevant_source_ids, forbidden_source_ids, rubric, answerability or authoring sidecars.',
            existing_loader_problem='load_dataset currently json.loads and validates ALL questions and labels before split selection. Do not call it for label-blind held-out preparation or claim that selecting test afterward prevented label access.',
            retrieval='A separately authorized execution stage uses the projection with only operational role/category metadata needed by the runner plus ID/text/split, no answer labels. Keep output and raw input text out of chat/debug logs; fix configurations before any test text is exposed.',
            scoring='Canonical held-out labels may be loaded only by the separately authorized offline scorer after all immutable raw retrieval artifacts are hash-locked. They cannot feed retrieval, prompt changes, strategy selection or parameter tuning.'),
        implementation_review=dict(current_code_groups_sha256=groups,
            immutable_groups=['retrieval_algorithms_and_security','metric_arithmetic_and_mapping','embedding_and_chunking_semantics'],
            current_blockers=[
                dict(path='backend/evaluation/build_semantic_snapshot.py', restriction='CLI --split accepts development only; counts/cap default to 60+60 and 132.'),
                dict(path='backend/app/services/benchmark_snapshot_builder.py', restriction='Literal development; query count and request cap maximum 132; plans/labels through full dataset loader.'),
                dict(path='backend/app/services/benchmark_live_provider.py', restriction='Maximum requests hard limited to 132.'),
                dict(path='backend/app/services/benchmark_embedding_snapshot.py', restriction='SnapshotSpec explicitly rejects split other than development.'),
                dict(path='backend/app/services/benchmark_runner.py', restriction='build_snapshot_plan and semantic-snapshot BatchConfig reject test; run_batch loads labels before selection.'),
                dict(path='backend/app/services/benchmark_reporting.py', restriction='Offline evaluate_artifact requires configuration split=development.'),
            ],
            smallest_preparation_changes=[
                'Add a narrowly scoped label-free JSON projection shared by planning/replay. Validate the frozen canonical raw-file hash and metadata; project only allowed fields. This avoids changing the canonical dataset or its semantic fingerprint.',
                'Extend snapshot CLI/config/plan and SnapshotSpec to explicitly opted-in test preparation with exact 60+140 expected counts and shared 220 cap. Keep all development defaults/guards unchanged. No snapshot schema redesign is required.',
                'Permit the 220 cap only in the explicitly authorized test-preparation budget scope in the benchmark provider; keep legacy/development 132 behavior. Pin retry/backoff/timeout settings explicitly rather than taking accidental environment overrides.',
                'Write a hashed protocol/authorization/readiness sidecar, reconcile counters and verify the complete test snapshot using the existing read-only replay logic. No client, ingestion, embedding-format or retrieval algorithm rewrite.',
            ],
            later_execution_changes=[
                'Extend semantic replay runner guards to split=test only with explicit held-out opt-in, exact selected ID set, protocol/readiness/snapshot hashes and retrieval_only; use the label-free operational projection before retrieval.',
                'Extend offline reporter authorization to the explicitly approved test artifacts after raw-run lock. Preserve evaluate_query, ranking_metrics, normalized coverage and aggregate arithmetic; add paired common-set reporting as an external reporting adapter, not metric changes.',
            ],
            future_validation='Use new synthetic mini-fixtures and fake clients only before API approval. Test 140-query/60-document scope, legacy development behavior, split/ID/hash mismatch, no label projection, counters/caps/retries/deadline, invalid vectors, incomplete publication, missing replay inputs, mutation detection, no network fallback and unchanged metric examples. Do not use tests that load the real mixed-split manifest to inspect question content during the implementation-only stage.',
            readiness_receipt='Operational extensions are planned, not implemented here. Before preparation, record exact post-change hashes, reviewed semantic diff, fixture test results and protocol SHA in a new implementation-readiness receipt. Any retrieval/ranking/format/metric change requires a new protocol version BEFORE held-out access. Never spoof current/legacy fingerprints.',
            changed_runtime_files_in_this_checkpoint=[]),
        reporting_requirements=['Primary paired recall means and OR-minus-control delta on a common canonical eligible set, plus each secondary metric, explicit N/exclusions and all failures.',
            'Canonical development baseline and expanded model-assisted development results kept in separate tables, with their distinct judgment policies. No combined development/test mean.',
            'All raw schema-v2 runs, exact chunk text hashes, source mappings, typed component/fused ranks/scores, question IDs/roles, failures, security events, provenance, base dataset/file/config/snapshot/protocol/implementation hashes.',
            'Complete and partial source IDs, summed pairs and macro counts; recall micro diagnostics explicitly separate from question macro. Show candidate judgment coverage alongside precision/DCG.',
            'Snapshot preparation/accounting, provider diagnostics without text/secrets, setup/ingestion separately from runtime replay latency, exact software/Python/database image identities, strategy order and one-pass limitations.',
            'Immutable raw-run hash lock before authorized label-based offline scoring; final result hash manifest and recoverable checkpoint. Zero canonical/model-annotation writes or accepted judgments.'],
        environment=dict(python=sys.version.split()[0], package_versions=software, database=runs['vector']['configuration']['database'], repository=repo,
            policy='Pin the recorded pgvector image ID and versions for final execution where available; mismatch requires explicit pre-execution operational review/receipt, not a silent latest-tag substitution. No Docker or DB was started in this checkpoint.'),
        baseline_artifacts=baseline_artifacts,
        unresolved_operational_prerequisites=['Implement and fixture-test the narrow split, label-projection and budget extensions; record post-extension fingerprints without changing frozen retrieval/metric semantics.',
            'Obtain explicit bounded API authorization and privately confirm usable credential/account quota; current authorization is zero live attempts.',
            'After authorized preparation, verify and seal the fresh 60+140 snapshot, record actual alias/revision limitations and exact vector hashes.',
            'Obtain a separate explicit held-out replay/scoring authorization with the three strategy IDs, 140 questions each, one pass, K=5, owned disposable environment and scorer label-release boundary.'],
        deferred_non_blockers=['Comprehensive human adjudication of the 2008 model-assisted development annotations and optional 208-pair queue. They remain unaccepted and are excluded from primary final scoring.',
            'Formal alternative-fact annotations and generated-answer evaluation; corresponding metrics remain unavailable.'],
        amendment_policy='Versioned explicit amendment only before held-out access; preserve v1.0.0 and every old artifact. Post-access operational incidents may be fixed only under an approved recovery amendment without tuning, changed labels or unreported reruns.',
        stop_boundary='Stop after protocol/checkpoint creation. No held-out preparation, API calls, retrieval, scoring or judgment acceptance in Phase 3.5.3d.4.'
    )
    save(OUT / PROTOCOL_NAME, protocol)
    docs_protocol = ROOT/'docs/rag-benchmark'/PROTOCOL_NAME
    if docs_protocol.exists():
        assert docs_protocol.read_bytes() == (OUT/PROTOCOL_NAME).read_bytes(), 'Refusing to overwrite a different frozen protocol'
    else:
        docs_protocol.write_bytes((OUT/PROTOCOL_NAME).read_bytes())
    protocol_sha = sha(docs_protocol)
    assert protocol_sha == sha(OUT/PROTOCOL_NAME)
    save(OUT/'protocol_freeze_receipt.json', dict(status='PASS', frozen_decisions=True, operational_readiness=False,
        protocol_path=str(docs_protocol.relative_to(ROOT)), protocol_sha256=protocol_sha, recoverable_copy=PROTOCOL_NAME,
        manifest_sha256=DATASET_SHA, metadata_projection=metadata_receipt, existing_document_format_checks=checks,
        retrieval_implementation_checks_match_saved_run=True, metric_implementation_checks_match_saved_evaluation=True,
        queue_preserved_items=208, model_judgments_accepted=0, api_calls=0, retrieval_attempts=0, runtime_implementation_changes=[],
        held_out_question_records_deserialized=0, held_out_labels_inspected=False,
        created_at_utc=datetime.now(timezone.utc).isoformat()))
    all_inputs = {str(path.relative_to(ROOT)): sha(path) for path in sorted(set(input_paths))}
    save(OUT/'preserved_inputs.json', all_inputs)
    save(OUT/'implementation_checksums.json', groups)
    (OUT/'PROTOCOL.sha256').write_text(f'{protocol_sha}  {PROTOCOL_NAME}\n', encoding='utf-8')
    save(OUT/'snapshot_review.json', dict(status='READ_ONLY_REVIEW_COMPLETE', findings=protocol['implementation_review'],
        historical_snapshot=protocol['snapshot_policy']['previous_development_snapshot'], structural_document_input_matches=60,
        preferred_snapshot=protocol['snapshot_policy']['selected'], proposed_request_plan=protocol['proposed_api_preparation'],
        model_alias_limitations=protocol['snapshot_policy']['alias_limitation']))
    print(json.dumps(dict(status='PASS', protocol=str(docs_protocol), sha256=protocol_sha, held_out_count=140,
        question_records_deserialized=0, preserved_input_files=len(all_inputs), maximum_proposed_api_attempts=220, operational_readiness=False), indent=2))

if __name__ == '__main__':
    main()
