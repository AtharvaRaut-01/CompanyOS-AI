from uuid import UUID

import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session, sessionmaker

from app.models import Message, User
from app.services import okf_experimental_answer as answer
from app.services.llm_service import GroundedGeneration
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db
from test_okf_hybrid_experiment_postgres import request, strategy
from test_okf_hybrid_security_postgres import create, change


def run(engine, exp, uid):
    return answer.run_offline_answer(sessionmaker(engine), exp, user_id=uid, auth_version=0)


def test_authorized_ephemeral_answer_and_original_citation(reference_db, monkeypatch):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    exp = strategy(cat, depth=2)
    def cite_original(query, evidence):
        target = next(item for item in evidence if item.document_title == "Beta Policy")
        return GroundedGeneration("Synthetic " + target.text, [target.source_id, target.source_id])
    monkeypatch.setattr(answer, "mock_generation", cite_original)
    out = run(engine, exp, uid)
    assert out.answer == "Synthetic # Beta Policy\n" and len(out.citations) == 1
    assert out.citations[0]["chunk_id"] == cat[1].chunks[0].chunk_id
    assert set(out.public()) == {"answer", "citations"} and "dependency" not in str(out.public())
    assert out.provenance.dependencies and len(out.provenance.cited) == 1
    assert out.provenance.cited[0] in out.provenance.supplied
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Message)) == 0


@pytest.mark.parametrize("kind", ["classification", "reference", "inactive", "witness", "text",
                                  "deleted", "retire", "role", "session"])
def test_during_generation_reject_entire_answer_and_every_citation(reference_db, monkeypatch, kind):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    called = []
    def generate(query, evidence):
        # This is a distinct transaction. A held read lock would make this write fail.
        with Session(engine) as w, w.begin():
            from sqlalchemy import text
            w.execute(text("SET LOCAL lock_timeout='300ms'"))
            change(w, cat, kind, uid)
        called.append(True)
        return GroundedGeneration("Must never be exposed", [evidence[0].source_id])
    monkeypatch.setattr(answer, "mock_generation", generate)
    out = run(engine, strategy(cat, depth=2), uid)
    assert called == [True]
    assert out.answer == answer.INSUFFICIENT_EVIDENCE_RESPONSE
    assert not out.citations and out.provenance is None
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Message)) == 0


def test_between_ranking_and_context_use_current_baseline(reference_db, monkeypatch):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    exp = strategy(cat, depth=2)
    original = exp.refresh
    runs = []
    def before_use(s, *, request, previous):
        if not runs:
            with Session(engine) as w, w.begin():
                change(w, cat, "classification", uid)
        runs.append(True)
        return original(s, request=request, previous=previous)
    monkeypatch.setattr(exp, "refresh", before_use)
    def generate(query, prompt):
        assert all(p.document_title != "Beta Policy" for p in prompt)
        return GroundedGeneration("Authorized baseline", [prompt[0].source_id])
    monkeypatch.setattr(answer, "mock_generation", generate)
    out = run(engine, exp, uid)
    assert len(runs) == 2 and out.answer == "Authorized baseline" and not out.provenance.dependencies


def test_uncited_graph_input_is_still_an_answer_dependency(reference_db, monkeypatch):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    def generate(query, evidence):
        with Session(engine) as w, w.begin():
            change(w, cat, "retire", uid)
        return GroundedGeneration("Unsafe derived answer", [cat[0].chunks[0].chunk_id])
    monkeypatch.setattr(answer, "mock_generation", generate)
    assert run(engine, strategy(cat, depth=2), uid).provenance is None


def test_unknown_citation_and_revoked_principal_abstain(reference_db, monkeypatch):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    monkeypatch.setattr(answer, "mock_generation", lambda *args: GroundedGeneration("Never release", ["missing"]))
    exp = strategy(cat)
    assert run(engine, exp, uid).provenance is None
    with Session(engine) as w, w.begin():
        w.get(User, uid).must_change_password = True
    monkeypatch.setattr(answer, "mock_generation", lambda *args: pytest.fail("Unauthorized context"))
    assert run(engine, exp, uid).provenance is None
