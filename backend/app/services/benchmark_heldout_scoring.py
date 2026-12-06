"""Post-lock reporting adapter; existing metric/evaluator arithmetic is reused."""
import json
from pathlib import Path
from app.services.benchmark_heldout import verify_raw_locks, digest
from app.services.benchmark_reporting import evaluate_artifact, write_report, aggregate, latency_summary

METRICS=('known_relevant_source_recall','candidate_reciprocal_rank_at_k','candidate_hit_at_k',
    'candidate_precision_at_k','candidate_judged_at_k','candidate_dcg_at_k','complete_relevant_sources','partial_relevant_sources')

def score_locked_runs(paths, dataset, output, access):
    verify_raw_locks(paths,access)  # Before dataset loader / any labels.
    output=Path(output)
    if output.exists(): raise ValueError('new_scoring_output_required')
    reports=[evaluate_artifact(Path(p),Path(dataset),held_out_access=access,locked_runs=paths) for p in paths]
    by_strategy={r['per_query'][0]['strategy']:r for r in reports}
    control='exact_pgvector_cosine'; experimental='hybrid_vector_lexical_or_rrf_v1'
    paired={}
    all_rows={s:{r['question_id']:r for r in report['per_query']} for s,report in by_strategy.items()}
    for a,b in [(experimental,control),('hybrid_vector_lexical_rrf',control),(experimental,'hybrid_vector_lexical_rrf')]:
        comparison={}
        for metric in METRICS:
            eligible=sorted(q for q in all_rows[a] if all_rows[a][q]['metrics'][metric] is not None and all_rows[b][q]['metrics'][metric] is not None)
            left=aggregate([all_rows[a][q] for q in eligible])['metrics'].get(metric,{})
            right=aggregate([all_rows[b][q] for q in eligible])['metrics'].get(metric,{})
            differences=[all_rows[a][q]['metrics'][metric]-all_rows[b][q]['metrics'][metric] for q in eligible]
            comparison[metric]=dict(question_ids=eligible,n=len(eligible),excluded_question_ids=sorted(set(all_rows[a])-set(eligible)),
                experimental_mean=left.get('mean'),control_mean=right.get('mean'),
                mean_difference=(sum(differences)/len(differences)) if differences else None,
                wins=sum(d>1e-12 for d in differences),ties=sum(abs(d)<=1e-12 for d in differences),losses=sum(d < -1e-12 for d in differences))
        comparison['experimental_latency_on_paired_set_ns']={stage:latency_summary([
            # Latency_summary accepts only nonnegative values, so preserve signed
            # paired differences separately instead of changing its definition.
            all_rows[a][q]['latency_ns'][stage] for q in all_rows[a]
            if all_rows[a][q]['latency_ns'].get(stage) is not None and all_rows[b][q]['latency_ns'].get(stage) is not None])
            for stage in ('retrieval_ns','total_ns')}
        comparison['latency_differences_ns']={stage:[dict(question_id=q,difference=all_rows[a][q]['latency_ns'][stage]-all_rows[b][q]['latency_ns'][stage])
            for q in sorted(all_rows[a]) if all_rows[a][q]['latency_ns'].get(stage) is not None and all_rows[b][q]['latency_ns'].get(stage) is not None] for stage in ('retrieval_ns','total_ns')}
        paired[a+'_minus_'+b]=comparison
    safe=all(r['security']['status']=='verified_safe' and r['execution']['failed']==0 and r['execution']['skipped']==0 for r in reports)
    summary=dict(status='PASS' if safe else 'FAIL_SECURITY_OR_COMPLETION_GATE',protocol_binding=access.binding,
        raw_sha256={str(p):digest(p) for p in paths},judgments='Original canonical only; no model overlay or judgment acceptance.',
        paired=paired,all_three_defined_sets={m:sorted(q for q in all_rows[control] if all(all_rows[s][q]['metrics'][m] is not None for s in all_rows)) for m in METRICS},
        claims='Descriptive one-pass retrieval-only results; no generated-answer quality or statistical significance.')
    output.mkdir(parents=True,exist_ok=False)
    for s,report in by_strategy.items(): write_report(report,output/s)
    (output/'paired_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    return summary
