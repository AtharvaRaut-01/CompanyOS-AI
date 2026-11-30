import copy
import json
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.benchmark import RetrievalBenchmarkRun, RetrievalBenchmarkObservation
from app.services.benchmark_import import validate, import_payload
from app.routes.benchmark_analytics import compare
import pytest
import test_rbac

ARTIFACT = Path(__file__).resolve().parents[1] / 'benchmarks/results/retrieval_baseline.json'


@pytest.fixture
def baseline():
    return json.loads(ARTIFACT.read_text(encoding='utf-8'))


def test_baseline_validation_and_sanitized_import(baseline):
    assert len(validate(baseline)[3]) == 9
    engine = create_engine('sqlite://')
    RetrievalBenchmarkRun.__table__.create(engine)
    RetrievalBenchmarkObservation.__table__.create(engine)
    with Session(engine) as session:
        run, created = import_payload(session, baseline)
        session.commit()
        assert created and run.embedding_model is None and run.top_k is None
        assert len(run.observations) == 9
        assert 'explain' not in str(run.methodology) and 'samples_ms' not in str(run.methodology)
        same, created = import_payload(session, baseline)
        assert not created and same.id == run.id
    engine.dispose()


@pytest.mark.parametrize('change', [
    lambda x: x.pop('hardware'),
    lambda x: x['corpora'].pop(),
    lambda x: x['corpora'][0]['roles'].pop('employee'),
    lambda x: x['corpora'][0]['roles']['employee'].pop('p95_ms'),
    lambda x: x['corpora'][0]['roles']['employee']['result_counts'].pop(),
    lambda x: x['corpora'][0]['roles']['employee'].update(mean_ms=-1),
])
def test_malformed_artifact_rejected(baseline, change):
    payload = copy.deepcopy(baseline)
    change(payload)
    with pytest.raises(ValueError):
        validate(payload)


def test_api_rbac_and_unverified_comparison(baseline):
    case = test_rbac.RoleBasedAccessTests()
    case.setUp()
    try:
        with case.session_factory() as session:
            first, _ = import_payload(session, baseline)
            modified = copy.deepcopy(baseline)
            modified['timestamp_utc'] = '2026-11-22T08:46:08+00:00'
            second, _ = import_payload(session, modified, strategy='synthetic_variant')
            session.commit()
            first_id, second_id = first.id, second.id
        root = '/api/admin/analytics/benchmarks'
        assert case.client.get(root).status_code == 401
        for role in ('employee','hr'):
            assert case.get_as(root, role).status_code == 403
            assert case.get_as(root+f'/compare?baseline_id={first_id}&comparison_id={second_id}', role).status_code == 403
        listing = case.get_as(root, 'admin')
        assert listing.status_code == 200 and listing.json()['total'] == 2
        detail = case.get_as(root+f'/{first_id}', 'admin').json()
        assert detail['embedding_model'] is None and detail['top_k'] is None
        assert 'explain' not in str(detail) and 'samples_ms' not in str(detail)
        response = case.get_as(root+f'/compare?baseline_id={first_id}&comparison_id={second_id}', 'admin')
        assert response.status_code == 200
        result = response.json()
        assert result['status'] == 'unverified' and 'top_k' in result['missing_metadata']
        assert result['observations'][0]['metrics']['mean_ms']['improvement_percent'] is None
    finally:
        case.tearDown()


def test_controlled_improvement_and_regression(baseline):
    case = test_rbac.RoleBasedAccessTests()
    case.setUp()
    try:
        metadata = dict(embedding_model='synthetic-768', dimensions=768, top_k=5,
                        workload='fixed-query-v1', authorization_policy='roles-v1',
                        dataset={'distribution': 'fixed-v1'})
        with case.session_factory() as session:
            first, _ = import_payload(session, baseline, metadata=metadata)
            later = copy.deepcopy(baseline)
            later['timestamp_utc'] = '2026-11-22T08:46:08+00:00'
            later['corpora'][0]['roles']['employee']['mean_ms'] = baseline['corpora'][0]['roles']['employee']['mean_ms'] / 2
            later['corpora'][0]['roles']['employee']['p50_ms'] = baseline['corpora'][0]['roles']['employee']['p50_ms'] * 2
            second, _ = import_payload(session, later, strategy='optimized', metadata=metadata)
            session.commit()
            first_id, second_id = first.id, second.id
        result = case.get_as(f'/api/admin/analytics/benchmarks/compare?baseline_id={first_id}&comparison_id={second_id}', 'admin').json()
        assert result['status'] == 'compatible'
        item = next(row for row in result['observations'] if row['corpus_size'] == 1000 and row['role'] == 'employee')
        assert item['metrics']['mean_ms']['improvement_percent'] == pytest.approx(50)
        assert item['metrics']['p50_ms']['improvement_percent'] == pytest.approx(-100)
    finally:
        case.tearDown()


def test_role_and_size_are_filtered_by_server(baseline):
    case = test_rbac.RoleBasedAccessTests()
    case.setUp()
    try:
        with case.session_factory() as session:
            first, _ = import_payload(session, baseline)
            changed = copy.deepcopy(baseline)
            changed['timestamp_utc'] = '2026-11-23T08:46:08+00:00'
            second, _ = import_payload(session, changed, strategy='synthetic_variant')
            session.commit()
            ids = first.id, second.id
        path = f'/api/admin/analytics/benchmarks/compare?baseline_id={ids[0]}&comparison_id={ids[1]}'
        for role in ('employee', 'hr', 'admin'):
            for size in (1000, 10000, 100000):
                response = case.get_as(path+f'&role={role}&corpus_size={size}', 'admin')
                assert response.status_code == 200
                assert [(item['role'], item['corpus_size']) for item in response.json()['observations']] == [(role, size)]
        assert case.get_as(path+'&role=ceo', 'admin').status_code == 422
        assert case.get_as(path+'&corpus_size=500', 'admin').status_code == 422
    finally:
        case.tearDown()
