from app.services.benchmark_dataset import EvaluationQuestion, SourceDocument, SourcePassageAnnotation
from app.services.benchmark_retrieval_evaluator import evaluate_query


def fixture(role='employee', answerability='answerable'):
    documents=[SourceDocument(document_id='a',title='A',inline_content='alpha beta',format='txt',version='2',visibility='COMPANY',content_sha256='0'*64),
               SourceDocument(document_id='b',title='B',inline_content='private',format='txt',version='2',visibility='PRIVATE',content_sha256='0'*64)]
    sources=[SourcePassageAnnotation(source_id='s',document_id='a',document_version='2',text='alpha beta',location={},provenance='synthetic'),
             SourcePassageAnnotation(source_id='t',document_id='b',document_version='2',text='private',location={},provenance='synthetic')]
    q=EvaluationQuestion(question_id='q',text='Question?',category='direct_fact',split='development',role=role,
        answerability=answerability,expected_answer='alpha',expected_facts=['alpha'],relevant_source_ids=['s'],
        forbidden_source_ids=['t'],relevance={'s':3},rubric='Use alpha')
    return q,documents,sources


def candidate(eid,rank,source='s',start=0,end=5,size=10,document='a',version='2',status='mapped'):
    return dict(evidence_id=eid,rank=rank,passages=[dict(runtime_source=dict(document_id='r'+document,document_version_id='v'+document),
      mapping=dict(runtime_document_id='r'+document,runtime_version_id='v'+document,dataset_document_id=document,dataset_version=version,
      alignment={'status':status},source_overlaps=[dict(source_id=source,overlap_start=start,overlap_end=end,source_characters=size)]))])


def evaluate(items,**kwargs):
    q,d,s=fixture(kwargs.pop('role','employee'))
    row=dict(status='success',outcome='retrieved',strategy_id='vector',retrieved_evidence=items,supplied_evidence=[])
    return evaluate_query(question=q,row=row,documents=d,sources=s,k=kwargs.pop('k',len(items) or 1),**kwargs)


def test_cumulative_coverage_and_candidate_cutoff():
    r=evaluate([candidate('one',1,end=6),candidate('two',2,start=4,end=10)],k=2,essential_source_ids=['s'])
    assert r.complete_relevant_sources==('s',) and not r.partial_relevant_sources
    assert r.known_relevant_recall_at_k==1 and r.all_essential_sources_retrieved
    assert r.candidate_metrics.precision_at_k==0  # Neither individual candidate fully covers s.
    one=evaluate([candidate('one',1,end=6),candidate('two',2,start=4,end=10)],k=1)
    assert one.partial_relevant_sources==('s',) and one.known_relevant_recall_at_k==0


def test_duplicate_spans_and_multi_source_candidate():
    r=evaluate([candidate('one',1,end=10),candidate('two',2,end=10)])
    assert r.known_relevant_recall_at_k==1 and r.candidate_metrics.recall_at_k is None
    assert r.candidate_metrics.precision_at_k==1
    multi=candidate('multi',1,end=10)
    multi['passages'].append(candidate('other',1,source='t',end=7,size=7,document='b')['passages'][0])
    r=evaluate([multi])
    assert r.candidate_count==1 and r.forbidden_retrieved==('t',)
    assert r.inaccessible_retrieved==('t',) and r.security_status=='violation'


def test_disjoint_spans_cannot_claim_complete_source():
    r=evaluate([candidate('one',1,start=0,end=5),candidate('two',2,start=10,end=15)])
    assert r.complete_relevant_sources==() and r.partial_relevant_sources==('s',)


def test_missing_ambiguous_wrong_version_are_unverifiable():
    for item in (dict(evidence_id='x',rank=1,passages=[]), candidate('x',1,status='ambiguous'),candidate('x',1,version='3')):
        r=evaluate([item])
        assert r.security_status=='unverifiable' and r.unverifiable_retrieved==('x',)


def test_unannotated_private_document_is_still_unauthorized():
    item=candidate('x',1,source='t',document='b')
    item['passages'][0]['mapping']['source_overlaps']=[]
    result=evaluate([item])
    assert result.security_status=='violation' and result.inaccessible_retrieved==('document:b',)


def test_supplied_coverage_and_role_boundaries():
    private=candidate('private',2,source='t',end=7,size=7,document='b')
    items=[candidate('public',1,end=10),private]
    for role in ('employee','hr','admin'):
        r=evaluate(items,role=role,supplied_evidence_ids=['private'])
        assert r.supplied_complete_sources==('t',)
        assert r.forbidden_supplied==('t',)
        assert r.inaccessible_supplied==(() if role=='admin' else ('t',))


def test_unanswerable_and_failed_execution():
    q,d,s=fixture()
    q=q.model_copy(update=dict(answerability='unanswerable',expected_answer=None,expected_facts=[],relevant_source_ids=[],relevance={}))
    row=dict(status='success',outcome='retrieved',strategy_id='vector',retrieved_evidence=[candidate('x',1,end=10)])
    r=evaluate_query(question=q,row=row,documents=d,sources=s,k=1)
    assert r.known_relevant_recall_at_k is None and r.candidate_metrics.ndcg_at_k is None
    assert r.outcome=='retrieved'
    failed=evaluate_query(question=q,row={'status':'failed','strategy_id':'vector'},documents=d,sources=s,k=1)
    assert failed.outcome=='failed' and failed.candidate_metrics is None
