"""Offline artifact validation, question-macro summaries and separate reports."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import csv
from dataclasses import asdict
from datetime import UTC, datetime
import hashlib
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import fmean, median

from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_mapping import align, normalized
from app.services.benchmark_retrieval_evaluator import evaluate_query


class ReportValidationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ReportValidationError(message)


def latency_summary(values):
    values = sorted(v for v in values if v is not None)
    require(all(type(v) in (int, float) and isfinite(v) and v >= 0 for v in values), 'Invalid stage timing')
    return dict(count=len(values), mean=fmean(values) if values else None,
                p50=median(values) if values else None,
                p95=values[ceil(.95*len(values))-1] if values else None,
                minimum=min(values) if values else None, maximum=max(values) if values else None)


def aggregate(rows):
    """Mean defined successful repetitions per question, then equal question macro mean."""
    names = sorted({name for row in rows for name in row['metrics']})
    result = {}
    for name in names:
        by_question = defaultdict(list)
        undefined = failed = 0
        for row in rows:
            if row['status'] != 'success':
                failed += 1
                continue
            value = row['metrics'].get(name)
            if value is None:
                undefined += 1
            else:
                by_question[row['question_id']].append(value)
        means = [fmean(values) for values in by_question.values()]
        result[name] = dict(mean=fmean(means) if means else None, contributing_questions=len(means),
            contributing_executions=sum(map(len, by_question.values())), undefined_executions=undefined,
            excluded_failed_executions=failed)
    return dict(questions=len({r['question_id'] for r in rows}), executions=len(rows), metrics=result)


def _verified_row(row, corpus, dataset, dataset_path, schema_version=1):
    """Check artifact claims against original source text; retain uncertainty explicitly.

    Existing artifacts lack chunk text hashes. Offsets are independently bounded
    against original TXT; this verifies internal provenance consistency, not origin authenticity.
    """
    result = deepcopy(row)
    documents = {d.document_id: d for d in dataset.documents}
    source_bounds = {}
    for source in dataset.sources:
        doc = documents[source.document_id]
        if doc.format != 'txt':
            continue
        original = doc.inline_content if doc.inline_content is not None else (dataset_path.parent/doc.path).read_text(encoding='utf-8-sig')
        passage = source.text if source.text is not None else original[source.span.start:source.span.end]
        span = align(normalized(original), passage)
        if span.status == 'mapped':
            source_bounds[source.source_id] = (source.document_id, source.document_version, span.start, span.end)
    indexed = {}
    for doc in corpus:
        for chunk in doc.get('chunks', []):
            cid = chunk.get('chunk_id')
            require(cid not in indexed, 'Duplicate corpus chunk identity')
            indexed[cid] = (doc, chunk)
    for candidate in result.get('retrieved_evidence', []):
        for passage in candidate.get('passages', []):
            raw, mapping = passage.get('runtime_source', {}), passage.get('mapping', {})
            cid = str(raw.get('chunk_id'))
            pair = indexed.get(cid)
            valid = pair is not None
            if valid:
                doc, chunk = pair
                stable = documents.get(doc.get('dataset_document_id'))
                valid = (stable is not None and mapping == chunk and
                    doc.get('dataset_version') == stable.version and doc.get('checksum') == stable.content_sha256 and
                    doc.get('runtime_document_id') == str(raw.get('document_id')) and
                    doc.get('runtime_version_id') == str(raw.get('document_version_id')) and
                    mapping.get('dataset_document_id') == stable.document_id and mapping.get('dataset_version') == stable.version)
            if valid:
                span = mapping.get('alignment', {})
                start, end = span.get('start'), span.get('end')
                valid = span.get('status') == 'mapped' and type(start) is int and type(end) is int and 0 <= start < end
                if valid:
                    original = stable.inline_content if stable.inline_content is not None else (dataset_path.parent/stable.path).read_text(encoding='utf-8-sig')
                    valid = end <= len(normalized(original))
                    if schema_version == 2:
                        chunk_text = mapping.get('chunk_text')
                        valid = (valid and isinstance(chunk_text, str)
                            and hashlib.sha256(chunk_text.encode('utf-8')).hexdigest() == mapping.get('chunk_text_sha256')
                            and normalized(chunk_text) == normalized(original)[start:end])
                expected = {}
                if valid:
                    for sid, (did, version, left, right) in source_bounds.items():
                        if did == stable.document_id and version == stable.version and min(end, right) > max(start, left):
                            expected[sid] = (max(start,left), min(end,right), right-left)
                    actual = {o.get('source_id'): (o.get('overlap_start'),o.get('overlap_end'),o.get('source_characters'))
                              for o in mapping.get('source_overlaps', [])}
                    valid = actual == expected and len(actual) == len(mapping.get('source_overlaps', []))
            if not valid:
                passage['mapping'] = {}  # Missing/invalid provenance never becomes a safe zero.
    return result


def evaluate_artifact(run_path: Path, dataset_path: Path, *, held_out_access=None, locked_runs=None):
    raw_bytes = run_path.read_bytes()
    raw = json.loads(raw_bytes)
    test_run = raw.get('configuration',{}).get('split') == 'test'
    if test_run:
        from app.services.benchmark_heldout import verify_raw_locks, digest
        require(held_out_access is not None and held_out_access.action=='score', 'Separate test scoring authorization required')
        require(locked_runs is not None and Path(run_path).resolve() in {Path(p).resolve() for p in locked_runs}, 'All three locked runs required')
        verify_raw_locks(locked_runs,held_out_access)
        require(digest(dataset_path)==held_out_access.protocol['dataset']['canonical_manifest_sha256'], 'Canonical scoring bytes changed')
    dataset = load_dataset(dataset_path)
    require(raw.get('artifact_schema_version') in (1, 2), 'Unsupported raw artifact schema')
    if raw['artifact_schema_version'] == 2:
        require(raw.get('chunk_hash_convention') == 'sha256-exact-utf8-no-normalization', 'Unsupported chunk hash convention')
    require(raw.get('dataset_fingerprint') == dataset.fingerprint, 'Dataset fingerprint mismatch')
    require(raw.get('source_file_checksums') == dataset.source_file_checksums, 'Corpus checksums mismatch')
    cfg = raw.get('configuration', {})
    canonical=json.dumps(cfg,sort_keys=True,separators=(',', ':'),ensure_ascii=False).encode()
    require(raw.get('configuration_fingerprint') == hashlib.sha256(canonical).hexdigest(), 'Configuration fingerprint mismatch')
    require(cfg.get('dataset_id') == dataset.dataset_id and cfg.get('dataset_version') == dataset.dataset_version,
            'Dataset identity mismatch')
    k = cfg.get('top_k')
    require(type(k) is int and k > 0, 'Invalid retrieval cutoff')
    require(cfg.get('mode') in ('retrieval_only','retrieval_and_generation'), 'Invalid execution mode')
    require(cfg.get('split') == 'development' or test_run and held_out_access is not None, 'Explicit test scoring boundary required')
    require(isinstance(raw.get('results'), list), 'Missing result records')
    selected = cfg.get('selected_question_ids', [])
    repetitions = cfg.get('repetitions')
    questions = {q.question_id: q for q in dataset.questions}
    require(isinstance(selected, list) and len(selected) == len(set(selected)) and
            all(q in questions and questions[q].split == cfg['split'] for q in selected), 'Invalid selected question IDs')
    require(type(repetitions) is int and repetitions >= 1, 'Invalid repetition count')
    seen, rows = set(), []
    for row in raw['results']:
        qid, rep = row.get('question_id'), row.get('repetition')
        require(qid in selected and type(rep) is int and 1 <= rep <= repetitions, 'Unknown question or repetition')
        require((qid,rep) not in seen, 'Duplicate question/repetition')
        seen.add((qid,rep))
        q = questions[qid]
        require(row.get('role') == q.role and row.get('category') == q.category and row.get('split') == q.split,
                'Question metadata mismatch')
        require(row.get('strategy_id') == cfg.get('strategy'), 'Mixed strategy configuration')
        require(row.get('status') in ('success','failed'), 'Invalid execution status')
        if row['status'] == 'success':
            require(isinstance(row.get('retrieved_evidence'), list), 'Missing retrieval results')
            require(len(row['retrieved_evidence']) <= k, 'Candidate count exceeds recorded cutoff')
            require(row.get('outcome') in (('retrieved',) if cfg['mode']=='retrieval_only' else ('grounded','insufficient_evidence')),
                    'Outcome incompatible with execution mode')
            require(isinstance(row.get('supplied_evidence'), list), 'Missing supplied evidence field')
        verified = _verified_row(row, raw.get('corpus', {}).get('mapping', []), dataset, dataset_path, raw['artifact_schema_version'])
        evaluation = asdict(evaluate_query(question=q,row=verified,documents=dataset.documents,sources=dataset.sources,k=k))
        candidate = evaluation['candidate_metrics'] or {}
        metrics = {'candidate_'+name: candidate.get(name) for name in (
            'precision_at_k','judged_precision_at_k','recall_at_k','reciprocal_rank_at_k','hit_at_k','dcg_at_k','ndcg_at_k','judged_at_k','unjudged_count')}
        metrics.update(known_relevant_source_recall=evaluation['known_relevant_recall_at_k'],
            essential_source_coverage=evaluation['essential_source_coverage'],fact_coverage=evaluation['fact_coverage'],
            complete_relevant_sources=len(evaluation['complete_relevant_sources']),
            partial_relevant_sources=len(evaluation['partial_relevant_sources']),
            supplied_complete_sources=len(evaluation['supplied_complete_sources']) if cfg['mode']!='retrieval_only' else None,
            supplied_partial_sources=len(evaluation['supplied_partial_sources']) if cfg['mode']!='retrieval_only' else None)
        # Unanswerable cases do not enter ordinary relevance macro averages.
        if q.answerability == 'unanswerable':
            metrics = {name: value if name in ('candidate_judged_at_k','candidate_unjudged_count') else None for name,value in metrics.items()}
        if evaluation['unverifiable_retrieved'] or evaluation['unverifiable_supplied']:
            metrics = {name: None for name in metrics}
        timings = row.get('latency_ns', {}) if row['status']=='success' else {}
        for stage in ('retrieval_ns','preparation_ns','generation_ns','total_ns'):
            latency_summary([timings.get(stage)])
        if cfg['mode']=='retrieval_only':
            require(timings.get('generation_ns') is None and timings.get('preparation_ns') is None, 'Unexecuted stage has timing')
        rows.append(dict(question_id=qid,repetition=rep,status=row['status'],split=q.split,category=q.category,
                         role=q.role,answerability=q.answerability,mode=cfg['mode'],strategy=cfg['strategy'],
                         metrics=metrics,evaluation=evaluation,latency_ns=timings,
                         failure_class='execution_failure' if row['status']=='failed' else None))
    successful = sum(r['status']=='success' for r in rows)
    planned = len(selected)*repetitions
    require(raw.get('counts',{}).get('executed') == len(rows), 'Executed count mismatch')
    groups = {}
    for field in ('category','role','answerability','split','mode','strategy'):
        groups[field] = {value: aggregate([r for r in rows if r[field]==value]) for value in sorted({r[field] for r in rows})}
    security = {}
    for field in ('forbidden_retrieved','inaccessible_retrieved','forbidden_supplied','inaccessible_supplied',
                  'unverifiable_retrieved','unverifiable_supplied'):
        events = [dict(question_id=r['question_id'],repetition=r['repetition'],identifiers=r['evaluation'][field])
                  for r in rows if r['evaluation'][field]]
        security[field] = dict(executions=len(events),events=events)
    security['status'] = ('violation' if any(security[f]['executions'] for f in
        ('forbidden_retrieved','inaccessible_retrieved','forbidden_supplied','inaccessible_supplied')) else
        'unverifiable' if any(r['evaluation']['security_status']=='unverifiable' for r in rows) else 'verified_safe' if rows else 'unverifiable')
    return dict(evaluation_schema_version=1,dataset_fingerprint=dataset.fingerprint,run_id=raw.get('run_id'),
        raw_artifact_sha256=hashlib.sha256(raw_bytes).hexdigest(),evaluated_at=datetime.now(UTC).isoformat(),
        evaluator_code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (Path(__file__),Path(__file__).with_name('benchmark_metrics.py'),Path(__file__).with_name('benchmark_retrieval_evaluator.py'))},
        metric_configuration=dict(k=k,threshold=2,averaging='question-macro over defined successful repetitions',
            candidate_ndcg='undefined: candidate ideal unavailable',mode=cfg['mode']),
        verification_only=raw.get('verification_only',False),dataset_review_status='independent review pending',
        provenance_integrity='exact chunk hashes and source alignment checked' if raw['artifact_schema_version']==2 else 'legacy span consistency only; no chunk hashes',
        configuration_fingerprint=raw.get('configuration_fingerprint'),
        execution=dict(selected_questions=len(selected),attempted=len(rows),success=successful,failed=len(rows)-successful,
            skipped=planned-len(rows),failure_rate=(len(rows)-successful)/len(rows) if rows else None),
        per_query=rows,aggregate=aggregate(rows),strata=groups,security=security,
        limitations=['Incomplete relevance judgments; independent review pending.',
                     'Candidate nDCG ideal and fact alternatives unavailable.',
                     'Recorded mapping consistency is verified; original chunk text hashes are absent from schema v1.',
                     'Source coverage does not measure answer correctness or faithfulness.'],
        latency_ns={stage:latency_summary([r['latency_ns'].get(stage) for r in rows]) for stage in
                    ('retrieval_ns','preparation_ns','generation_ns','total_ns')})


def write_report(report, output: Path):
    output.mkdir(parents=True,exist_ok=False)
    (output/'evaluation.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    names = sorted(report['aggregate']['metrics'])
    with (output/'per_query_metrics.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=['question_id','repetition','status','role','category','answerability']+names)
        writer.writeheader()
        for row in report['per_query']:
            writer.writerow({key:row[key] for key in ('question_id','repetition','status','role','category','answerability')} |
                            {name:row['metrics'].get(name) if row['status']=='success' else None for name in names})
    lines=['# Offline retrieval evaluation','', 'Deterministic infrastructure verification; not a semantic quality result.',
           'Independent annotation review pending.', '',f"Security status: **{report['security']['status']}**.",
           f"Executions: {report['execution']}",'','| Metric | Question macro mean | Contributing questions | Undefined executions |',
           '|---|---:|---:|---:|']
    for name, value in report['aggregate']['metrics'].items():
        lines.append(f"| {name} | {value['mean']} | {value['contributing_questions']} | {value['undefined_executions']} |")
    lines.extend(['','Candidate recall and nDCG remain undefined. Source recall covers known judgments only.',
                  'See evaluation.json for strata, latency samples and security event question IDs.'])
    (output/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
