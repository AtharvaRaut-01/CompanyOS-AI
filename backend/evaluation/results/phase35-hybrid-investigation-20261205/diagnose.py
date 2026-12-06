"""Bounded local development diagnostics; no runtime or dataset changes."""
from collections import Counter
from dataclasses import asdict
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
os.environ['DATABASE_URL'] = ''
os.environ['GEMINI_API_KEY'] = ''
os.environ['GOOGLE_API_KEY'] = ''
from sqlalchemy import select, text
from app.models import Document, DocumentChunk, DocumentVersion
from app.services import benchmark_runner as runner
from app.services import hybrid_retrieval_strategy as hybrid_module
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider
from app.services.benchmark_executor import BenchmarkExecutor, BenchmarkExecutionRequest
from app.services.benchmark_isolation import disposable_database
from app.services.document_retrieval import _retrieval_conditions
from app.services.embedding_service import GeminiEmbeddingService
from app.services.benchmark_retrieval_evaluator import evaluate_query

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
SNAPSHOT = BASE / 'phase35-semantic-development-20261204'
DATASET = OUT.parents[1] / 'datasets/enterprise_v1/evaluation_manifest.json'
EXPECTED = {'manifest.json': '26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448',
            'vectors.sqlite3': 'b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'}
def hashes():
    return {name: hashlib.sha256((SNAPSHOT/name).read_bytes()).hexdigest() for name in EXPECTED}
assert hashes() == EXPECTED
originals = {label: BASE/f'phase35-semantic-{label}-20261204/run.json' for label in ('vector','hybrid')}
original_hashes = {label: hashlib.sha256(path.read_bytes()).hexdigest() for label,path in originals.items()}
raw = {label: json.loads(path.read_text(encoding='utf-8')) for label,path in originals.items()}
assert raw['hybrid']['configuration']['strategy'] == 'hybrid_vector_lexical_rrf'
assert raw['vector']['configuration']['snapshot_replay'] == raw['hybrid']['configuration']['snapshot_replay']
assert all(item['score']['score_type'] == 'rrf' for row in raw['hybrid']['results'] for item in row['retrieved_evidence'])
dataset = load_dataset(DATASET)
cfg = runner.BatchConfig(dataset=DATASET, expected_fingerprint=dataset.fingerprint,
    output=OUT/'unused-run-output', provider='semantic-snapshot-v1', embedding_snapshot=SNAPSHOT,
    snapshot_model='gemini-embedding-2', strategy='hybrid_vector_lexical_rrf',
    hybrid_vector_depth=20, hybrid_lexical_depth=20, hybrid_rrf_k=60)
selected = runner.select_questions(dataset,cfg)
assert len(selected) == 60 and all(q.split == 'development' for q in selected)
plan = runner.build_snapshot_plan(dataset,selected,DATASET,'gemini-embedding-2')
provider = SnapshotReplayProvider(SNAPSHOT,spec=plan.spec)
rows = []
trace = Counter()
original_rrf = hybrid_module.reciprocal_rank_fusion

def stable_saved(row):
    return [(p['mapping']['dataset_document_id'],p['mapping']['dataset_version'],p['mapping']['ordinal'])
            for candidate in row['retrieved_evidence'] for p in candidate['passages']]
saved_rows = {label: {row['question_id']:row for row in item['results']} for label,item in raw.items()}

with patch.object(GeminiEmbeddingService, '_configured_client', side_effect=AssertionError('live provider forbidden')):
    with disposable_database() as (engine,isolation), TemporaryDirectory(prefix='companyos-diagnostic-') as storage:
        factory, users, _, mappings = runner.prepare_corpus(engine,dataset,cfg,storage,snapshot_provider=provider)
        by_chunk = {c['chunk_id']:c for d in mappings for c in d['chunks']}
        def stable(e):
            m=by_chunk[e.evidence_id]
            return (m['dataset_document_id'],m['dataset_version'],m['ordinal'])
        provider.stage='query'
        strategy=runner.benchmark_strategy(cfg,provider,'gemini-embedding-2')
        executor=BenchmarkExecutor(strategy)
        for question in selected:
            captured={}
            vector_call=strategy.vector.retrieve
            lexical_call=strategy.lexical.retrieve
            def vector(session, *, request):
                trace['vector_calls']+=1
                captured['vector']=vector_call(session,request=request)
                return captured['vector']
            def lexical(session, *, request):
                trace['lexical_calls']+=1
                captured['lexical']=lexical_call(session,request=request)
                return captured['lexical']
            def fusion(rankings, **kwargs):
                trace['rrf_calls']+=1
                captured['fusion']=original_rrf(rankings,**kwargs)
                return captured['fusion']
            with factory() as session:
                try:
                    user=runner.resolve_user(session,users,question.role)
                    with patch.object(strategy.vector,'retrieve',vector), patch.object(strategy.lexical,'retrieve',lexical), patch.object(hybrid_module,'reciprocal_rank_fusion',fusion):
                        result=executor.execute(session,request=BenchmarkExecutionRequest(query=question.text,user=user,top_k=5))
                    assert result.retrieved_evidence == captured['fusion'].evidence
                    serialized=runner.serialize_result(result,by_chunk)
                    assert [tuple(x) for x in stable_saved(serialized)] == [stable(e) for e in result.retrieved_evidence]
                    assert stable_saved(serialized) == stable_saved(saved_rows['hybrid'][question.question_id])
                    assert [e.score.value for e in result.retrieved_evidence] == [e['score']['value'] for e in saved_rows['hybrid'][question.question_id]['retrieved_evidence']]
                    ve=captured['vector'].evidence
                    le=captured['lexical'].evidence
                    scores={}
                    for group in (ve,le):
                        for rank,e in enumerate(group,1):
                            scores[e.evidence_id]=scores.get(e.evidence_id,Fraction())+Fraction(1,60+rank)
                    full=sorted(scores,key=lambda eid:(-scores[eid],UUID(eid)))
                    assert [e.evidence_id for e in result.retrieved_evidence] == full[:5]
                    assert all(e.score.value == float(scores[e.evidence_id]) for e in result.retrieved_evidence)
                    def evaluation(evidence):
                        # Existing evaluator over current authorized synthetic mappings.
                        from dataclasses import replace
                        r=runner.serialize_result(replace(result,retrieved_evidence=tuple(evidence)),by_chunk)
                        return evaluate_query(question=question,row=r,documents=dataset.documents,sources=dataset.sources,k=len(evidence) or 1)
                    lex_eval=evaluation(le)
                    vec_eval=evaluation(ve[:5])
                    lex_known=set(lex_eval.complete_relevant_sources)
                    vec_known=set(vec_eval.complete_relevant_sources)
                    lexical_ids={e.evidence_id for e in le}
                    vector_ids={e.evidence_id for e in ve}
                    query=session.scalar(text("SELECT plainto_tsquery('english', :q)::text"),{'q':question.text})
                    # Diagnostic observation of the same SQL-authorized corpus, not an alternative retriever.
                    authorized=list(session.execute(select(DocumentChunk.id,DocumentChunk.text)
                        .join(DocumentVersion,DocumentChunk.document_version_id==DocumentVersion.id)
                        .join(Document,Document.id==DocumentVersion.document_id)
                        .where(*_retrieval_conditions(user,'gemini-embedding-2'))))
                    required=set(re.findall(r"'([^']+)'",query))
                    lexemes=[set(session.scalar(text("SELECT tsvector_to_array(to_tsvector('english', :t))"),{'t':chunk_text}))
                             for _,chunk_text in authorized]
                    matching_all=sum(bool(required) and required<=terms for terms in lexemes)
                    matching_any=sum(bool(required & terms) for terms in lexemes)
                    assert len(le) == min(20,matching_all)
                    rows.append(dict(question_id=question.question_id,category=question.category,role=question.role,
                        vector_count=len(ve),lexical_count=len(le),overlap=len(vector_ids & lexical_ids),
                        lexical_outside_vector_pool=len(lexical_ids-vector_ids),
                        lexical_known_source_ids=sorted(lex_known),lexical_known_absent_vector5=sorted(lex_known-vec_known),
                        full_order_changed=full != [e.evidence_id for e in ve],
                        vector_projection_order_changed=[eid for eid in full if eid in vector_ids] != [e.evidence_id for e in ve],
                        top5_order_changed=[e.evidence_id for e in result.retrieved_evidence] != [e.evidence_id for e in ve[:5]],
                        top5_membership_changed={e.evidence_id for e in result.retrieved_evidence} != {e.evidence_id for e in ve[:5]},
                        query_lexeme_count=len(required),authorized_chunks=len(authorized),
                        chunks_matching_all=matching_all,chunks_matching_any=matching_any,
                        query_terms_absent_from_authorized_corpus=len(required-set().union(*lexemes)),
                        vector_ranking=[dict(stable_identity=stable(e),rank=e.rank) for e in ve],
                        lexical_ranking=[dict(stable_identity=stable(e),rank=e.rank) for e in le],
                        fused_top5=[dict(stable_identity=stable(e),rank=e.rank,score=e.score.value) for e in result.retrieved_evidence]))
                finally:
                    session.rollback()
            (OUT/'progress.json').write_text(json.dumps(dict(completed=len(rows),trace=dict(trace)))+'\n',encoding='utf-8')
provider.verify_unchanged()
assert hashes()==EXPECTED
assert all(hashlib.sha256(path.read_bytes()).hexdigest()==original_hashes[label] for label,path in originals.items())
summary=dict(status='PASS',questions=len(rows),trace=dict(trace),snapshot_unchanged=True,
    original_artifacts_unchanged=True,external_provider_calls=0,
    lexical_zero=sum(r['lexical_count']==0 for r in rows),lexical_nonzero=sum(r['lexical_count']>0 for r in rows),
    lexical_mean=mean(r['lexical_count'] for r in rows),lexical_median=median(r['lexical_count'] for r in rows),
    lexical_distribution=dict(Counter(r['lexical_count'] for r in rows)),
    lexical_known_relevant_questions=sum(bool(r['lexical_known_source_ids']) for r in rows),
    lexical_known_absent_vector5_questions=sum(bool(r['lexical_known_absent_vector5']) for r in rows),
    lexical_outside_vector_pool_questions=sum(r['lexical_outside_vector_pool']>0 for r in rows),
    nonempty_overlap_questions=sum(r['overlap']>0 for r in rows),dual_contribution_candidates=sum(r['overlap'] for r in rows),
    total_vector_candidates=sum(r['vector_count'] for r in rows),total_lexical_candidates=sum(r['lexical_count'] for r in rows),
    full_order_changes=sum(r['full_order_changed'] for r in rows),
    vector_projection_order_changes=sum(r['vector_projection_order_changed'] for r in rows),
    top5_order_changes=sum(r['top5_order_changed'] for r in rows),top5_membership_changes=sum(r['top5_membership_changed'] for r in rows),
    questions_with_any_term_match=sum(r['chunks_matching_any']>0 for r in rows),
    questions_with_globally_absent_query_terms=sum(r['query_terms_absent_from_authorized_corpus']>0 for r in rows),
    snapshot_hashes=EXPECTED,original_artifact_hashes=original_hashes,rows=rows)
(OUT/'diagnostics.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in summary.items() if k!='rows'},indent=2))
