import json
from pathlib import Path
from copy import deepcopy
from unittest.mock import Mock
import pytest
from app.services.benchmark_reporting import aggregate, latency_summary, evaluate_artifact, write_report, ReportValidationError

ROOT=Path(__file__).resolve().parents[1]
DATASET=ROOT/'evaluation/datasets/enterprise_v1/evaluation_manifest.json'
RUN=ROOT/'evaluation/results/phase24-generation-smoke/run.json'


def save(tmp_path, mutate):
    raw=json.loads(RUN.read_text()); mutate(raw)
    p=tmp_path/'raw.json';p.write_text(json.dumps(raw));return p


@pytest.mark.parametrize('change',[
    lambda r:r.update(dataset_fingerprint='0'*64),
    lambda r:r.update(artifact_schema_version=99),
    lambda r:r['results'][0].update(question_id='unknown'),
    lambda r:r['results'].append(deepcopy(r['results'][0])),
    lambda r:r['results'][0].update(role='admin'),
    lambda r:r['results'][0].update(strategy_id='hybrid'),
])
def test_invalid_artifact_rejected(tmp_path,change):
    with pytest.raises(ReportValidationError):evaluate_artifact(save(tmp_path,change),DATASET)


def test_question_macro_unequal_repetitions_none_and_failures():
    rows=[dict(question_id='a',status='success',metrics={'p':1,'u':None}),
          dict(question_id='a',status='success',metrics={'p':0,'u':None}),
          dict(question_id='b',status='success',metrics={'p':1,'u':None}),
          dict(question_id='b',status='failed',metrics={'p':None,'u':None})]
    a=aggregate(rows)
    assert a['metrics']['p']['mean']==.75 and a['metrics']['p']['contributing_questions']==2
    assert a['metrics']['p']['excluded_failed_executions']==1
    assert a['metrics']['u']['mean'] is None and a['metrics']['u']['undefined_executions']==3
    assert aggregate([])==dict(questions=0,executions=0,metrics={})


def test_nearest_rank_latency():
    result=latency_summary([None,1,2,3,4,100])
    assert result==dict(count=5,mean=22,p50=3,p95=100,minimum=1,maximum=100)
    assert latency_summary([None])['mean'] is None
    with pytest.raises(ReportValidationError):latency_summary([-1])


def test_both_smokes_offline_serialization_and_overwrite(tmp_path,monkeypatch):
    from google import genai
    monkeypatch.setattr(genai,'Client',Mock(side_effect=AssertionError('provider forbidden')))
    for mode,path in [('retrieval',RUN.parent.parent/'phase24-retrieval-final/run.json'),('generation',RUN)]:
        original=path.read_bytes()
        report=evaluate_artifact(path,DATASET)
        assert report['security']['status']=='verified_safe'
        assert report['execution']['success']==3
        assert set(report['strata']['role'])=={'employee','hr','admin'}
        assert report['aggregate']['metrics']['candidate_recall_at_k']['mean'] is None
        assert report['aggregate']['metrics']['candidate_ndcg_at_k']['mean'] is None
        if mode=='retrieval':assert report['latency_ns']['generation_ns']['count']==0
        write_report(report,tmp_path/mode)
        for name in ('evaluation.json','per_query_metrics.csv','summary.md'):assert (tmp_path/mode/name).is_file()
        with pytest.raises(FileExistsError):write_report(report,tmp_path/mode)
        assert path.read_bytes()==original


def test_missing_mapping_never_passes_security(tmp_path):
    p=save(tmp_path,lambda r:r['results'][0]['retrieved_evidence'][0]['passages'][0].pop('mapping'))
    report=evaluate_artifact(p,DATASET)
    assert report['security']['status']=='unverifiable'
    assert report['security']['unverifiable_retrieved']['executions']>=1


def test_failed_execution_is_excluded_and_recorded(tmp_path):
    def change(raw):
        raw['results'][0]['status']='failed'
    report=evaluate_artifact(save(tmp_path,change),DATASET)
    assert report['execution']['failed']==1 and report['execution']['failure_rate']==1/3
    assert report['aggregate']['metrics']['candidate_precision_at_k']['excluded_failed_executions']==1


def test_verified_unauthorized_candidate_remains_visible(tmp_path):
    def change(raw):
        # Admin candidate over a private doc, replayed in employee row with its verified provenance.
        employee=next(r for r in raw['results'] if r['role']=='employee')
        private=next(d for d in raw['corpus']['mapping'] if d['visibility']=='PRIVATE')
        chunk=private['chunks'][0]
        passage=employee['retrieved_evidence'][0]['passages'][0]
        passage['mapping']=deepcopy(chunk)
        passage['runtime_source'].update(document_id=private['runtime_document_id'],document_version_id=private['runtime_version_id'],chunk_id=chunk['chunk_id'])
    report=evaluate_artifact(save(tmp_path,change),DATASET)
    assert report['security']['status']=='violation'
    assert report['security']['inaccessible_retrieved']['executions']>=1
