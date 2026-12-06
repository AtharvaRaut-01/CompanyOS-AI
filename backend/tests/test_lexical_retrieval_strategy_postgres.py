"""PostgreSQL integration tests for lexical retrieval and SQL security filters."""

from datetime import UTC, datetime
import uuid

import pytest
from sqlalchemy.orm import Session

from app.models import DocumentVersion
from app.services.retrieval_contracts import RetrievalRequest
from app.services.lexical_retrieval_strategy import LexicalRetrievalStrategy, OrLexicalRetrievalStrategy
import test_document_retrieval_postgres as pg_fixture


@pytest.fixture
def corpus():
    if pg_fixture.POSTGRES_TEST_URL is None:
        pytest.skip("Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL for PostgreSQL lexical tests")
    fixture = pg_fixture.PostgreSQLDocumentRetrievalTests(methodName="test_pgvector_orders_by_exact_cosine_distance_and_applies_top_k")
    fixture.setUp()
    try:
        session = Session(fixture.connection, expire_on_commit=False)
        fixture._test_session = session
        yield fixture, session
    finally:
        fixture.tearDown()


def run(session, user, query, k=5, strategy_class=LexicalRetrievalStrategy):
    return strategy_class().retrieve(
        session, request=RetrievalRequest(query=query, user=user, top_k=k),
    )


def add(fixture, session, owner, title, text, visibility="COMPANY", **kwargs):
    return fixture._add_document(
        session, owner=owner, title=title, visibility=visibility,
        text_content=text, embedding=[1.0] + [0.0] * 767, **kwargs,
    )


def test_relevance_score_direction_order_tie_and_provenance(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    _, _, weaker = add(fixture, session, employee, "General", "policy applies to staff")
    _, _, stronger = add(fixture, session, employee, "Specific", "policy policy policy applies to staff")
    _, _, tie_high = add(fixture, session, employee, "Tie high", "policy handbook", chunk_id=uuid.UUID(int=2))
    _, _, tie_low = add(fixture, session, employee, "Tie low", "handbook policy", chunk_id=uuid.UUID(int=1))
    session.commit()
    result = run(session, employee, "policy", 10)
    ids = [e.evidence_id for e in result.evidence]
    assert ids.index(str(stronger.id)) < ids.index(str(weaker.id))
    assert result.strategy_id == "postgres_english_ts_rank"
    assert all(e.score.direction == "higher_is_better" for e in result.evidence)
    assert result.evidence[0].score.value >= result.evidence[-1].score.value
    assert ids.index(str(tie_low.id)) < ids.index(str(tie_high.id))
    candidate = next(e for e in result.evidence if e.evidence_id == str(weaker.id))
    assert candidate.passages[0].source.chunk_id == weaker.id
    assert candidate.passages[0].text == candidate.text == "policy applies to staff"
    assert candidate.passages[0].source.document_version_id is not None


def test_exact_identifier_empty_unmatched_and_top_k(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    _, _, identifier = add(fixture, session, employee, "Identifier", "VXR-2048 controller restart procedure")
    for i in range(4):
        add(fixture, session, employee, f"Noise {i}", f"controller policy procedure {i}")
    session.commit()
    assert str(identifier.id) in [e.evidence_id for e in run(session, employee, "VXR-2048", 5).evidence]
    with pytest.raises(ValueError):
        RetrievalRequest(query="   ", user=employee)
    assert run(session, employee, "the and of", 5).evidence == ()
    assert run(session, employee, "no-match-token-zz", 5).evidence == ()
    assert len(run(session, employee, "controller", 2).evidence) == 2
    with pytest.raises(ValueError):
        RetrievalRequest(query="valid", user=employee, top_k=0)


@pytest.mark.parametrize('strategy_class', [LexicalRetrievalStrategy, OrLexicalRetrievalStrategy])
def test_role_authorization_precedes_limit_and_lifecycle_filters(corpus, strategy_class):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    hr = fixture._new_user(session, "HR", role_name="hr")
    admin = fixture._new_user(session, "Admin", role_name="admin")
    company = add(fixture, session, employee, "Company", "helios renewal policy")[-1]
    hr_chunk = add(fixture, session, hr, "HR", "helios renewal policy " * 4, "HR_ONLY")[-1]
    private = add(fixture, session, admin, "Private", "helios renewal policy " * 8, "PRIVATE")[-1]
    forbidden_deleted, _, forbidden_deleted_chunk = add(
        fixture, session, employee, "Deleted", "helios renewal policy " * 20,
    )
    forbidden_deleted.deleted_at = datetime.now(UTC)
    inactive_doc, _, inactive_chunk = add(fixture, session, employee, "Old", "helios renewal policy " * 15)
    inactive_doc.active_version = DocumentVersion(
        id=uuid.uuid4(), document=inactive_doc, version_number=2,
        content_hash="a" * 64, storage_key="synthetic/new-version.txt", file_size=1,
        extraction_status="complete", embedding_status="complete",
        embedding_model="gemini-embedding-2", embedding_dimensions=768,
    )
    unready_doc, _, unready_chunk = add(fixture, session, employee, "Unready", "helios renewal policy " * 12)
    unready_doc.active_version.embedding_status = "pending"
    extracting_doc, _, extracting_chunk = add(
        fixture, session, employee, "Extracting", "helios renewal policy " * 10,
    )
    extracting_doc.active_version.extraction_status = "running"
    session.commit()
    expected = {
        employee: {company.id},
        hr: {company.id, hr_chunk.id},
        admin: {company.id, hr_chunk.id, private.id},
    }
    for user, ids in expected.items():
        found = {uuid.UUID(e.evidence_id) for e in run(session, user, "helios renewal policy", 20, strategy_class).evidence}
        assert found == ids
    employee_result = run(session, employee, "helios renewal policy", 1, strategy_class)
    assert [e.evidence_id for e in employee_result.evidence] == [str(company.id)]
    all_admin = {e.evidence_id for e in run(session, admin, "helios renewal policy", 20, strategy_class).evidence}
    assert str(forbidden_deleted_chunk.id) not in all_admin
    assert str(inactive_chunk.id) not in all_admin
    assert str(unready_chunk.id) not in all_admin
    assert str(extracting_chunk.id) not in all_admin


@pytest.mark.parametrize('query,expected', [
    ('running absentwordzz', True), ('the runs and of', True),
    ('running running running', True), ('!!! running :* & | ! <-> ()', True),
    ("running'); DROP TABLE documents; --", True),
    ('!running', True), ('absentwordzz | !anotherabsentzz', False),
    ("' :* | ! & \\", False),
    ('the and of', False), ('!!! & | :* <-> ()', False), ('absentwordzz', False),
])
def test_or_normalization_partial_matches_and_safe_syntax(corpus, query, expected):
    from sqlalchemy import select, func
    from app.models import Document
    fixture, session = corpus
    employee = fixture._new_user(session, 'Employee')
    doc, version, chunk = add(fixture, session, employee, 'Running', 'runs quickly',
                               chunk_id=uuid.UUID(int=7))
    session.commit()
    result = run(session, employee, query, strategy_class=OrLexicalRetrievalStrategy)
    assert bool(result.evidence) == expected
    assert session.scalar(select(func.count()).select_from(Document)) == 1
    if expected:
        item, = result.evidence
        assert item.evidence_id == str(chunk.id)
        assert item.text == item.passages[0].text == chunk.text
        assert item.passages[0].source.document_id == doc.id
        assert item.passages[0].source.document_version_id == version.id
        assert item.score.direction == 'higher_is_better'


def test_or_and_modes_and_stable_score_ties(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, 'Employee')
    for n in (2, 1):
        add(fixture, session, employee, str(n), 'runs quickly', chunk_id=uuid.UUID(int=n))
    session.commit()
    assert run(session, employee, 'running absentwordzz').evidence == ()
    result = run(session, employee, 'running absentwordzz', strategy_class=OrLexicalRetrievalStrategy)
    assert result.strategy_id == 'postgres_english_ts_rank_or_v1'
    assert [e.evidence_id for e in result.evidence] == [str(uuid.UUID(int=n)) for n in (1, 2)]
    assert result.evidence[0].score.value == result.evidence[1].score.value
    assert len(run(session, employee, 'running absentwordzz', 1, OrLexicalRetrievalStrategy).evidence) == 1
    assert [e.score for e in run(session, employee, 'running', strategy_class=OrLexicalRetrievalStrategy).evidence] == [
        e.score for e in run(session, employee, 'running running', strategy_class=OrLexicalRetrievalStrategy).evidence]


def test_or_query_text_is_bound_not_sql_syntax():
    from sqlalchemy import select
    from sqlalchemy.dialects import postgresql
    attack = "running'); DROP TABLE documents; --"
    compiled = select(OrLexicalRetrievalStrategy()._tsquery(attack)).compile(dialect=postgresql.dialect())
    assert attack not in str(compiled)
    assert attack in compiled.params.values()
    assert 'plainto_tsquery' in str(compiled) and 'replace' in str(compiled)
