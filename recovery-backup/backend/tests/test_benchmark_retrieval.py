import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from benchmarks.retrieval import validate_url, vector, summarize, allowed, assert_results, seed, run_size
from app.database import Base
from app.models import DocumentChunk, Document


@pytest.mark.parametrize('raw', [None, '', 'garbage', 'sqlite:///companyos_bench',
    'postgresql+psycopg://localhost/companyos_test',
    'postgresql+psycopg://localhost/companyos',
    'postgresql+psycopg://remote.example/companyos_bench',
    'postgresql+psycopg://localhost/companyos_bench?host=remote',
    'postgresql+psycopg:///companyos_bench',
    'postgresql://localhost/companyos_bench'])
def test_unsafe_database_rejected(raw):
    with pytest.raises(ValueError, match='Require a loopback'):
        validate_url(raw)


@pytest.mark.parametrize('host', ['localhost', '127.0.0.1', '[::1]'])
def test_designated_loopback_database_accepted(host):
    assert validate_url('postgresql+psycopg://'+host+'/companyos_bench').database == 'companyos_bench'


def test_deterministic_vector_and_percentiles():
    values = vector(42)
    assert len(values) == 768 and values == vector(42) and values != vector(43)
    assert all(math.isfinite(v) for v in values)
    assert sum(v*v for v in values) == pytest.approx(1)
    summary = summarize([4, 1, 3, 2], [5]*4)
    assert (summary['mean_ms'], summary['p50_ms'], summary['p95_ms']) == (2.5, 2, 4)
    with pytest.raises(ValueError):
        summarize([], [])


def test_fixture_sizes_visibility_and_lifecycle():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            users, permitted = seed(session, 1000)
            assert set(users) == {'employee', 'hr', 'admin'}
            assert session.scalar(select(func.count()).select_from(DocumentChunk)) == 1000
            assert session.scalar(select(func.count()).select_from(Document)) == 10
            assert {role: len(ids) for role, ids in permitted.items()} == {'employee': 400, 'hr': 600, 'admin': 800}
            assert permitted['employee'] < permitted['hr'] < permitted['admin']
            for role in users:
                assert not allowed(role, 'COMPANY', True, True)
                assert not allowed(role, 'COMPANY', False, False)
                with pytest.raises(AssertionError):
                    assert_results([SimpleNamespace(source=SimpleNamespace(chunk_id='not-allowed'))], permitted[role])
    finally:
        engine.dispose()


def test_connected_database_guard_rolls_back_before_any_ddl():
    engine = MagicMock()
    conn = engine.connect.return_value.__enter__.return_value
    conn.scalar.return_value = 'companyos_test'
    with pytest.raises(ValueError, match='Connected database'):
        run_size(engine, 1000, 0, 1)
    conn.execute.assert_not_called()
    conn.begin.return_value.rollback.assert_called_once()
