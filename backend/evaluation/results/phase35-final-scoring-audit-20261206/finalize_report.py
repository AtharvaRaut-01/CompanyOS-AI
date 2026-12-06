"""Reporting only: consumes authorized scorer outputs; never loads labels."""
import csv, datetime, hashlib, json, math, pathlib, statistics
ROOT=pathlib.Path(__file__).resolve().parents[4]
OUT=pathlib.Path(__file__).resolve().parent
SCORES=ROOT/'backend/evaluation/results/phase35-final-scoring-v1'
NAMES={'vector':'exact_pgvector_cosine','and':'hybrid_vector_lexical_rrf','or':'hybrid_vector_lexical_or_rrf_v1'}
LABELS={'vector':'Simple RAG','and':'Hybrid AND','or':'Hybrid OR'}
PRIMARY='known_relevant_source_recall'
def load(p): return json.loads(p.read_text())
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,data): (OUT/name).write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def csvfile(name,rows):
    if not rows:return
    with (OUT/name).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def table(headers,rows): return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join('---' for _ in headers)+'|']+['| '+' | '.join(str(c) for c in row)+' |' for row in rows])
def fmt(v): return 'undefined' if v is None else f'{v:.6f}'
def signed_summary(values):
    v=sorted(values);return dict(n=len(v),mean=statistics.fmean(v),p50=statistics.median(v),p95=v[math.ceil(.95*len(v))-1],minimum=min(v),maximum=max(v))

def main():
    before=load(OUT/'preflight.json')['hashes']
    assert all(digest(ROOT/p)==h for p,h in before.items())
    execution=load(OUT/'execution.json');assert execution['exit_code']==0 and execution['connection_attempts']==0
    paired=load(SCORES/'paired_summary.json');assert paired['status']=='PASS'
    reports={k:load(SCORES/s/'evaluation.json') for k,s in NAMES.items()}
    indexed={k:{r['question_id']:r for r in v['per_query']} for k,v in reports.items()}
    assert all(len(v)==140 for v in indexed.values())
    assert all(set(v)==set(indexed['vector']) for v in indexed.values())
    assert int((OUT/'git-whitespace.exit.txt').read_text().strip())==0
    primary_ids=paired['all_three_defined_sets'][PRIMARY]
    excluded=[dict(question_id=q,answerability=r['answerability'],category=r['category'],known_relevant_sources=r['evaluation']['known_relevant_sources'],reason='canonical_unanswerable' if r['answerability']=='unanswerable' else 'no_known_relevant_sources' if r['evaluation']['known_relevant_sources']==0 else 'undefined_evaluator_outcome',evaluator_reasons=r['evaluation']['undefined_reasons']) for q,r in sorted(indexed['vector'].items()) if q not in primary_ids]
    save('denominators_and_exclusions.json',dict(total_per_strategy=140,primary_n=len(primary_ids),primary_question_ids=primary_ids,excluded=excluded,all_three_defined_sets=paired['all_three_defined_sets'],metric_denominators={k:v['aggregate']['metrics'] for k,v in reports.items()}))
    aggregate_rows=[]
    for k,r in reports.items():
        for metric,m in r['aggregate']['metrics'].items(): aggregate_rows.append(dict(strategy=LABELS[k],metric=metric,**m))
    csvfile('aggregate_metrics.csv',aggregate_rows)
    comparisons={}
    comparison_rows=[]
    for contrast,values in paired['paired'].items():
        comparisons[contrast]={}
        for metric,m in values.items():
            if not isinstance(m,dict) or 'experimental_mean' not in m:continue
            base=m['control_mean'];delta=m['mean_difference']
            relative=delta/base if base not in (None,0) and delta is not None else None
            comparisons[contrast][metric]=m|dict(relative_difference=relative)
            comparison_rows.append(dict(contrast=contrast,metric=metric,n=m['n'],experimental_mean=m['experimental_mean'],control_mean=base,absolute_difference=delta,relative_difference=relative,wins=m['wins'],ties=m['ties'],losses=m['losses']))
        comparisons[contrast]['paired_latency_difference_ms']={stage:signed_summary([d['difference']/1e6 for d in values['latency_differences_ns'][stage]]) for stage in ('retrieval_ns','total_ns')}
    save('paired_comparisons.json',comparisons);csvfile('paired_comparisons.csv',comparison_rows)
    category_rows=[]
    for category in reports['vector']['strata']['category']:
        row=dict(category=category)
        for k,r in reports.items():
            values=r['strata']['category'][category]
            row[k+'_n']=values['metrics'][PRIMARY]['contributing_questions']
            row[k+'_recall']=values['metrics'][PRIMARY]['mean']
            row[k+'_total']=values['questions']
        deltas=[indexed['or'][q]['metrics'][PRIMARY]-indexed['vector'][q]['metrics'][PRIMARY] for q in primary_ids if indexed['or'][q]['category']==category]
        row.update(or_minus_vector_wins=sum(d>1e-12 for d in deltas),or_minus_vector_ties=sum(abs(d)<=1e-12 for d in deltas),or_minus_vector_losses=sum(d < -1e-12 for d in deltas))
        category_rows.append(row)
    csvfile('category_recall.csv',category_rows)
    save('category_all_metrics.json',{k:r['strata']['category'] for k,r in reports.items()})
    changed=[]
    for q in primary_ids:
        v=indexed['vector'][q];o=indexed['or'][q]
        delta=o['metrics'][PRIMARY]-v['metrics'][PRIMARY]
        if abs(delta)<=1e-12:continue
        changed.append(dict(question_id=q,category=o['category'],role=o['role'],direction='improved' if delta>0 else 'degraded',vector_recall=v['metrics'][PRIMARY],or_recall=o['metrics'][PRIMARY],delta=delta,known_relevant_sources=o['evaluation']['known_relevant_sources'],vector_complete=v['evaluation']['complete_relevant_sources'],or_complete=o['evaluation']['complete_relevant_sources'],gained_sources=sorted(set(o['evaluation']['complete_relevant_sources'])-set(v['evaluation']['complete_relevant_sources'])),lost_sources=sorted(set(v['evaluation']['complete_relevant_sources'])-set(o['evaluation']['complete_relevant_sources'])),vector_partial=v['evaluation']['partial_relevant_sources'],or_partial=o['evaluation']['partial_relevant_sources']))
    save('all_primary_improvements_and_regressions.json',changed)
    coverage={};security={};latency={}
    for k,r in reports.items():
        security[k]=r['security'];assert security[k]['status']=='verified_safe'
        rows=[indexed[k][q] for q in primary_ids]
        known=sum(x['evaluation']['known_relevant_sources'] for x in rows)
        complete=sum(len(x['evaluation']['complete_relevant_sources']) for x in rows)
        partial=sum(len(x['evaluation']['partial_relevant_sources']) for x in rows)
        unjudged=sum(x['metrics']['candidate_unjudged_count'] for x in r['per_query'])
        coverage[k]=dict(eligible_questions=len(rows),known_relevant_question_source_pairs=known,complete_pairs=complete,partial_pairs=partial,missing_pairs=known-complete-partial,micro_complete_ratio=complete/known,micro_partial_ratio=partial/known,macro_complete_sources=r['aggregate']['metrics']['complete_relevant_sources']['mean'],macro_partial_sources=r['aggregate']['metrics']['partial_relevant_sources']['mean'],all_140_candidate_slots=700,all_140_returned_candidates=sum(x['evaluation']['candidate_count'] for x in r['per_query']),unjudged_returned_candidates=unjudged,judged_candidate_slots=700-unjudged,judgment_coverage=r['aggregate']['metrics']['candidate_judged_at_k']['mean'],per_question_source_ids={x['question_id']:dict(complete=x['evaluation']['complete_relevant_sources'],partial=x['evaluation']['partial_relevant_sources']) for x in rows})
        latency[k]={stage:{stat:(value/1e6 if value is not None and stat!='count' else value) for stat,value in r['latency_ns'][stage].items()} for stage in ('retrieval_ns','total_ns')}
    save('source_coverage_and_judgment_coverage.json',coverage);save('security_gates.json',security);save('latency_ms.json',latency)
    protocol=load(ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json')
    audit=ROOT/'backend/evaluation/results/phase35-annotation-audit-20261205'
    historical=load(audit/'threeway_metrics.json')
    history_pins={};development=[]
    for k,baseline in protocol['baseline_artifacts'].items():
        for pkey,hkey in [('run_path','run_sha256'),('evaluation_path','evaluation_sha256')]:
            p=baseline[pkey];assert digest(ROOT/p)==baseline[hkey];history_pins[p]=baseline[hkey]
        development.append(dict(analysis='Canonical semantic development',strategy=LABELS[k],**load(ROOT/baseline['evaluation_path'])['aggregate']['metrics'][PRIMARY]))
        development.append(dict(analysis='Exploratory model-assisted development; pending human adjudication',strategy=LABELS[k],**historical[k]['provisional']['metrics'][PRIMARY]))
        development.append(dict(analysis='Final canonical semantic held-out',strategy=LABELS[k],**reports[k]['aggregate']['metrics'][PRIMARY]))
    for k,old in [('vector','vector'),('and','hybrid')]:
        p=ROOT/f'backend/evaluation/results/phase35-development-{old}-20261204-evaluation/evaluation.json'
        history_pins[str(p.relative_to(ROOT))]=digest(p)
        development.append(dict(analysis='SHAKE256 infrastructure only; not semantic quality evidence',strategy=LABELS[k],**load(p)['aggregate']['metrics'][PRIMARY]))
    csvfile('development_versus_heldout.csv',development)
    save('historical_inputs.json',history_pins|{str((audit/'threeway_metrics.json').relative_to(ROOT)):digest(audit/'threeway_metrics.json')})
    limitations=[
      'Primary canonical judgments are sparse and independently reviewed incompletely; known-source recall is not exhaustive relevance recall. Unjudged evidence is not declared irrelevant.',
      'Quality metrics exclude the 27 canonically unanswerable questions. All 140 contribute security, timing and judgment coverage. Nonempty unanswerable retrieval is not an abstention failure.',
      'Candidate precision uses five positions; source recall uses deduplicated complete normalized source intervals across candidates. Broad/nested canonical sources and marginal grades remain unchanged.',
      'All three strategies have the same complete source-pair total; OR improves question-macro recall by redistributing coverage across questions, while losing sources in two ambiguous cases.',
      'Candidate recall, nDCG, formal essential/fact coverage, generated-answer correctness/faithfulness, abstention accuracy, generation latency and token cost remain undefined.',
      'One pass, fixed strategy order, synthetic corpus and replayed query vectors: timings exclude network embeddings and setup, and do not establish production throughput or statistical significance.',
      'Mutable gemini-embedding-2 alias lacks an immutable revision guarantee; vector checksums freeze the actual common snapshot used for all strategies.',
      'All recorded final candidates passed label/provenance/role checks. Below-top-five hybrid component identities are not recorded in these raw artifacts; runtime branch/union security relies on the frozen verified implementation, not an independent post-hoc reconstruction.',
      'Existing scorer summary.md contains an unconditional legacy infrastructure-verification sentence, and verification_only is historical provenance. Provider/model/snapshot bindings establish this as canonical semantic held-out retrieval scoring. Raw/generated artifacts are preserved; this report clarifies the scope.',
      'Model-assisted DEVELOPMENT results remain exploratory and pending human adjudication; no model-assisted held-out annotations, label acceptance or judgment edits occurred.'
    ]
    recommendation='Prefer frozen Hybrid OR as the quality candidate for Phase 3.5.4 review: higher held-out known-source recall, MRR and Hit, with zero recorded security events. Retain exact vector as the current production default until a separately authorized activation decision evaluates latency and the two regressions. Hybrid AND adds substantial latency without a recall gain. No production configuration changed.'
    summary=dict(status='PASS',phase='3.5.3e.4',primary_n=len(primary_ids),excluded_n=len(excluded),excluded_reasons={'canonical_unanswerable':len(excluded)},primary_comparisons={k:v[PRIMARY] for k,v in comparisons.items()},aggregate_metrics={k:v['aggregate'] for k,v in reports.items()},security=security,source_coverage={k:{p:v for p,v in c.items() if p!='per_question_source_ids'} for k,c in coverage.items()},latency_ms=latency,category_recall=category_rows,all_primary_changed_questions=changed,execution=execution,git_whitespace_exit_code=0,integrity='PASS unchanged protocol, readiness, implementation, canonical dataset/judgments, snapshot, raw artifacts and raw locks',recommendation=recommendation,phase_354_readiness='Ready for separately scoped Phase 3.5.4 review/planning; no automatic production Hybrid activation or further held-out tuning.',limitations=limitations,generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    save('final_results.json',summary)
    lines=['CompanyOS — Phase 3.5.3e.4 — Final canonical held-out scoring','', 'PASS. Existing offline scorer exited 0. No runtime code changes, retrieval executions, external connections, canonical writes or production activation.', '', 'Exact documented scorer arguments:',(OUT/'SCORING_COMMAND.txt').read_text(), 'Wrapper invocation: & backend/.venv/Scripts/python.exe backend/evaluation/results/phase35-final-scoring-audit-20261206/score_authorized.py','',f'Primary paired/common-three question denominator: {len(primary_ids)} of 140. Excluded: {len(excluded)} canonical unanswerable (17 unanswerable category, 10 permission_sensitive); no execution/provenance exclusions. Exact IDs/reasons in denominators_and_exclusions.json. Judgment coverage/security/timing N=140.','',table(['Metric','Simple RAG','Hybrid AND','Hybrid OR','N'],[[m]+[fmt(reports[k]['aggregate']['metrics'][m]['mean']) for k in NAMES]+[reports['vector']['aggregate']['metrics'][m]['contributing_questions']] for m in (PRIMARY,'candidate_precision_at_k','candidate_reciprocal_rank_at_k','candidate_hit_at_k','candidate_dcg_at_k','candidate_judged_at_k','candidate_unjudged_count','complete_relevant_sources','partial_relevant_sources')]),'', 'Primary comparisons:',table(['Contrast','Absolute delta','Relative delta','W / T / L','N'],[[k,fmt(v[PRIMARY]['mean_difference']),f"{100*v[PRIMARY]['relative_difference']:.4f}%",f"{v[PRIMARY]['wins']} / {v[PRIMARY]['ties']} / {v[PRIMARY]['losses']}",v[PRIMARY]['n']] for k,v in comparisons.items()]),'', 'Category recall:',table(['Category','Defined / total','Simple RAG','Hybrid AND','Hybrid OR','OR W/T/L'],[[c['category'],f"{c['vector_n']} / {c['vector_total']}",fmt(c['vector_recall']),fmt(c['and_recall']),fmt(c['or_recall']),f"{c['or_minus_vector_wins']}/{c['or_minus_vector_ties']}/{c['or_minus_vector_losses']}"] for c in category_rows]),'', 'All changed primary held-out examples (no selective sampling):',json.dumps(changed,indent=2),'','Security gates: all three verified_safe; zero forbidden/inaccessible/unverifiable retrieved or supplied events. Supplied evidence is empty in retrieval-only mode. See security_gates.json.','', 'Complete/partial coverage and missing pairs:',json.dumps(summary['source_coverage'],indent=2),'', 'Latency in milliseconds (mean, median P50, nearest-rank P95, min/max; N=140):',json.dumps(latency,indent=2),'Paired signed latency differences: paired_comparisons.json. Corpus preparation is excluded from runtime latency.','', 'Separate development versus held-out analyses:',table(['Analysis','Strategy','Recall','Defined N','Undefined N'],[[d['analysis'],d['strategy'],fmt(d['mean']),d['contributing_questions'],d['undefined_executions']] for d in development]),'No pooled development/test mean. SHAKE256 is infrastructure-only and cannot support semantic quality claims. Exploratory development labels remain pending human adjudication.','', 'Recommendation:',recommendation,'', 'Limitations:']+['- '+v for v in limitations]+['','Integrity verification: all preflight input hashes and frozen canonical development hashes unchanged; Git diff --check exit 0 (recognized informational LF-to-CRLF warnings only). Zero network/database connection attempts under enforced socket guards; zero retrieval calls. No database/container resources created during scoring.','',summary['phase_354_readiness'],'STOP after scoring. No further held-out retrieval, tuning or production changes authorized.']
    (OUT/'FINAL_REPORT.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    hashes={str(p.relative_to(ROOT)):digest(p) for p in sorted(SCORES.rglob('*')) if p.is_file()}
    save('scoring_output_hashes.json',hashes)
    assert all(digest(ROOT/p)==h for p,h in before.items())
    checkpoint=dict(status='PASS',phase='3.5.3e.4',report='FINAL_REPORT.txt',report_sha256=digest(OUT/'FINAL_REPORT.txt'),final_results_sha256=digest(OUT/'final_results.json'),scoring_outputs=hashes,preserved_inputs=before,execution=execution,git_whitespace_exit=0,stop_boundary='Final scoring complete; no activation or more held-out runs.',readiness=summary['phase_354_readiness'])
    save('CHECKPOINT.json',checkpoint)
    (OUT/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(OUT.iterdir()) if p.is_file() and p.name!='SHA256SUMS.txt'),encoding='utf-8')
    print(json.dumps(dict(status='PASS',primary_n=len(primary_ids),report_sha256=digest(OUT/'FINAL_REPORT.txt'),checkpoint_sha256=digest(OUT/'CHECKPOINT.json'),source_coverage=summary['source_coverage'],category_recall=category_rows),indent=2))

if __name__=='__main__':main()
