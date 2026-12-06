"""Local authorized component diagnostics for both development hybrid variants."""
from collections import Counter
from dataclasses import replace
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

BACKEND=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(BACKEND))
os.chdir(BACKEND)
for name in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):
    os.environ[name]=''
from app.services import benchmark_runner as runner
from app.services import hybrid_retrieval_strategy as hybrid_module
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider
from app.services.benchmark_executor import BenchmarkExecutor, BenchmarkExecutionRequest
from app.services.benchmark_isolation import disposable_database
from app.services.benchmark_retrieval_evaluator import evaluate_query
from app.services.embedding_service import GeminiEmbeddingService

OUT=Path(__file__).resolve().parent
BASE=OUT.parent
DATASET=Path('evaluation/datasets/enterprise_v1/evaluation_manifest.json')
SNAPSHOT=BASE/'phase35-semantic-development-20261204'
dataset=load_dataset(DATASET)
cfg=runner.BatchConfig(dataset=DATASET,expected_fingerprint=dataset.fingerprint,output=OUT/'unused',
    provider='semantic-snapshot-v1',embedding_snapshot=SNAPSHOT,snapshot_model='gemini-embedding-2')
questions=runner.select_questions(dataset,cfg)
assert len(questions)==60 and all(q.split=='development' for q in questions)
plan=runner.build_snapshot_plan(dataset,questions,DATASET,'gemini-embedding-2')
provider=SnapshotReplayProvider(SNAPSHOT,spec=runner.snapshot_replay_spec(SNAPSHOT,plan.spec))
original_rrf=hybrid_module.reciprocal_rank_fusion
rows=[]
trace=Counter()
with patch.object(GeminiEmbeddingService,'_configured_client',side_effect=AssertionError('live provider forbidden')):
    with disposable_database() as (engine,isolation), TemporaryDirectory(prefix='companyos-diagnostic-') as storage:
        factory,users,_,mappings=runner.prepare_corpus(engine,dataset,cfg,storage,snapshot_provider=provider)
        by_chunk={c['chunk_id']:c for d in mappings for c in d['chunks']}
        def stable(evidence):
            m=by_chunk[evidence.evidence_id]
            return [m['dataset_document_id'],m['dataset_version'],m['ordinal']]
        provider.stage='query'
        for label,strategy_id in (('and','hybrid_vector_lexical_rrf'),('or','hybrid_vector_lexical_or_rrf_v1')):
            saved=json.loads((BASE/f'phase35-threeway-{label}-20261205/run.json').read_text())
            saved_rows={r['question_id']:r for r in saved['results']}
            config=cfg.model_copy(update={'strategy':strategy_id})
            strategy=runner.benchmark_strategy(config,provider,'gemini-embedding-2')
            executor=BenchmarkExecutor(strategy)
            for question in questions:
                captured={}
                vector_call=strategy.vector.retrieve
                lexical_call=strategy.lexical.retrieve
                def vector(session,*,request):
                    trace[label+'_vector_calls']+=1
                    captured['vector']=vector_call(session,request=request)
                    return captured['vector']
                def lexical(session,*,request):
                    trace[label+'_lexical_calls']+=1
                    captured['lexical']=lexical_call(session,request=request)
                    return captured['lexical']
                def fusion(rankings,**kwargs):
                    trace[label+'_rrf_calls']+=1
                    return original_rrf(rankings,**kwargs)
                with factory() as session:
                    try:
                        user=runner.resolve_user(session,users,question.role)
                        with patch.object(strategy.vector,'retrieve',vector), patch.object(strategy.lexical,'retrieve',lexical), patch.object(hybrid_module,'reciprocal_rank_fusion',fusion):
                            result=executor.execute(session,request=BenchmarkExecutionRequest(query=question.text,user=user,top_k=5))
                        ve=captured['vector'].evidence
                        le=captured['lexical'].evidence
                        final=result.retrieved_evidence
                        saved_stable=[p['mapping'] for e in saved_rows[question.question_id]['retrieved_evidence'] for p in e['passages']]
                        assert [stable(e) for e in final]==[[m['dataset_document_id'],m['dataset_version'],m['ordinal']] for m in saved_stable]
                        scores={}
                        for group in (ve,le):
                            for rank,e in enumerate(group,1):
                                scores[e.evidence_id]=scores.get(e.evidence_id,Fraction())+Fraction(1,60+rank)
                        full=sorted(scores,key=lambda eid:(-scores[eid],UUID(eid)))
                        assert [e.evidence_id for e in final]==full[:5]
                        assert all(e.score.value==float(scores[e.evidence_id]) for e in final)
                        def evaluate(evidence):
                            serialized=runner.serialize_result(replace(result,retrieved_evidence=tuple(evidence)),by_chunk)
                            evaluation=evaluate_query(question=question,row=serialized,documents=dataset.documents,sources=dataset.sources,k=len(evidence) or 1)
                            assert evaluation.security_status=='verified_safe'
                            return set(evaluation.complete_relevant_sources)
                        lexical_known=evaluate(le)
                        vector_known=evaluate(ve[:5])
                        final_known=evaluate(final)
                        vi={e.evidence_id for e in ve}; li={e.evidence_id for e in le}
                        rows.append(dict(variant=label,question_id=question.question_id,category=question.category,role=question.role,
                            vector_count=len(ve),lexical_count=len(le),overlap=len(vi&li),
                            lexical_outside_vector20=len(li-vi),
                            lexical_known_source_ids=sorted(lexical_known),
                            lexical_known_beyond_vector5=sorted(lexical_known-vector_known),
                            final_known_gained=sorted(final_known-vector_known),final_known_lost=sorted(vector_known-final_known),
                            top5_order_changed=[e.evidence_id for e in final]!=[e.evidence_id for e in ve[:5]],
                            top5_membership_changed={e.evidence_id for e in final}!={e.evidence_id for e in ve[:5]},
                            vector_ranking=[stable(e) for e in ve],lexical_ranking=[stable(e) for e in le],
                            final_ranking=[dict(stable_identity=stable(e),rank=e.rank,score=e.score.value) for e in final]))
                    finally:
                        session.rollback()
                (OUT/'diagnostic-progress.json').write_text(json.dumps(dict(completed=len(rows),trace=dict(trace)))+'\n')
            print(label+' diagnostics PASS',flush=True)
provider.verify_unchanged()
summary={}
for label in ('and','or'):
    group=[r for r in rows if r['variant']==label]
    summary[label]=dict(questions=60,nonempty_lexical=sum(r['lexical_count']>0 for r in group),
        lexical_mean=mean(r['lexical_count'] for r in group),lexical_median=median(r['lexical_count'] for r in group),
        lexical_distribution=dict(Counter(r['lexical_count'] for r in group)),
        lexical_total=sum(r['lexical_count'] for r in group),overlap_questions=sum(r['overlap']>0 for r in group),
        dual_contribution_candidates=sum(r['overlap'] for r in group),
        overlap_distribution=dict(Counter(r['overlap'] for r in group)),
        lexical_outside_vector20=sum(r['lexical_outside_vector20'] for r in group),
        questions_lexical_outside_vector20=sum(r['lexical_outside_vector20']>0 for r in group),
        questions_lexical_known_beyond_vector5=sum(bool(r['lexical_known_beyond_vector5']) for r in group),
        questions_lexical_known=sum(bool(r['lexical_known_source_ids']) for r in group),
        top5_order_changes=sum(r['top5_order_changed'] for r in group),
        top5_membership_changes=sum(r['top5_membership_changed'] for r in group),
        questions_final_known_gained=sum(bool(r['final_known_gained']) for r in group),
        questions_final_known_lost=sum(bool(r['final_known_lost']) for r in group),
        final_candidates_outside_vector20=sum(f['stable_identity'] not in r['vector_ranking']
            for r in group for f in r['final_ranking']),
        questions_final_outside_vector20=sum(any(f['stable_identity'] not in r['vector_ranking']
            for f in r['final_ranking']) for r in group))
(OUT/'diagnostics.json').write_text(json.dumps(dict(status='PASS',trace=dict(trace),summary=summary,rows=rows),indent=2)+'\n')
print(json.dumps(summary,indent=2))
