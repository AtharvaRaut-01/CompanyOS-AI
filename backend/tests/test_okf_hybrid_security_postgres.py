"""Committed lifecycle changes across independent PostgreSQL sessions."""
from dataclasses import replace
from uuid import UUID

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk, DocumentVersion, User
from app.models.okf_graph import GraphBuild
from app.models.okf_reference import ReferenceBatch
from app.services.grounded_vector_evidence import prepare_vector_evidence, vector_citation_payload
from app.services.okf_reference_store import publish_references
from app.services.retrieval_revalidation import RetrievalAuthorizationError
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db
from test_okf_traversal_postgres import document, reader
from test_okf_hybrid_experiment_postgres import request, setup_corpus, strategy


def create(engine, visibility="COMPANY"):
    with Session(engine) as s, s.begin():
        admin, user, cat = setup_corpus(s, visibility)
        return admin.id, user.id, cat


def selection(engine, exp, uid):
    with Session(engine) as s:
        return exp.retrieve(s, request=request(s.get(User, uid)))


def change(s, cat, kind, uid):
    did, vid = UUID(cat[1].document_id), UUID(cat[1].version_id)
    d, v = s.get(Document, did), s.get(DocumentVersion, vid)
    if kind == "role":
        s.get(User, uid).role.name = "unknown"
    elif kind == "account":
        s.get(User, uid).is_verified = False
    elif kind == "session":
        s.get(User, uid).auth_version += 1
    elif kind == "classification":
        d.visibility = "PRIVATE"
    elif kind == "deleted":
        d.deleted_at = s.scalar(select(func.now()))
    elif kind == "inactive":
        d.active_version_id = None
    elif kind == "extraction":
        v.extraction_status = "pending"
    elif kind == "witness":
        s.get(DocumentChunk, UUID(cat[1].chunks[1].chunk_id)).embedding = None
    elif kind == "text":
        s.get(DocumentChunk, UUID(cat[1].chunks[0].chunk_id)).text = "Replaced original text"
    elif kind == "retire":
        s.scalar(select(GraphBuild).where(GraphBuild.document_version_id == vid)).status = "retired"
    elif kind == "reference":
        bid = s.scalar(select(GraphBuild.id).where(GraphBuild.document_version_id == vid))
        s.scalar(select(ReferenceBatch).where(ReferenceBatch.source_build_id == bid)).status = "retired"
    else:
        raise AssertionError("Unknown test change")


@pytest.mark.parametrize("kind", ["classification", "deleted", "inactive", "extraction", "retire",
                                  "role", "witness", "text", "reference", "account", "session"])
def test_path_invalidation_restores_fresh_baseline(reference_db, kind):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    if kind in ("retire", "reference"):
        # Deliberate shared-passage security case, separate from quality evaluation.
        with Session(engine) as w, w.begin():
            w.get(DocumentChunk, UUID(cat[1].chunks[0].chunk_id)).embedding = [1.0, .001] + [0.0] * 766
    exp = strategy(cat, depth=2)
    previous = selection(engine, exp, uid)
    assert any(len(p.directions) == 2 for p in previous.ranking.paths)
    with Session(engine) as writer, writer.begin():
        change(writer, cat, kind, uid)
    with Session(engine) as s:
        req = request(s.get(User, uid))
        if kind in ("account", "session"):
            with pytest.raises(RetrievalAuthorizationError):
                exp.refresh(s, request=req, previous=previous)
            return
        now = exp.refresh(s, request=req, previous=previous)
        assert not now.ranking.paths and not now.ranking.origins
        assert now.ranking.final == exp._baseline.retrieve(s, request=req)
        if kind in ("reference", "retire"):
            assert now.ranking.final == previous.ranking.baseline
            assert any(o.graph_rank and o.baseline_rank for o in previous.ranking.origins)


@pytest.mark.parametrize("visibility,role,allowed", [
    ("COMPANY", "employee", True), ("HR_ONLY", "employee", False),
    ("PRIVATE", "employee", False), ("HR_ONLY", "hr", True),
    ("PRIVATE", "hr", False), ("PRIVATE", "admin", True),
])
def test_both_endpoints_and_restricted_intermediate(reference_db, visibility, role, allowed):
    with Session(reference_db[0]) as s, s.begin():
        admin, employee, cat = setup_corpus(s, visibility)
        employee.email = "experiment-employee@example.test"
        s.flush()
        user = {"admin": admin, "employee": employee}.get(role) or reader(s, role)
        result = strategy(cat, depth=2).retrieve(s, request=request(user))
        assert bool(result.ranking.paths) == allowed
        if not allowed:
            assert all(e.passages[0].source.document_title != "Beta Policy" for e in result.ranking.final.evidence)
            assert result.ranking.final == result.ranking.baseline


def test_paired_hidden_distractors_preserve_ranks_paths_work_and_citations(reference_db):
    engine, _ = reference_db
    aid, uid, cat = create(engine)
    base = selection(engine, strategy(cat, depth=2, neighbours=1), uid)
    with Session(engine) as w, w.begin():
        admin = w.get(User, aid)
        hidden = document(w, admin, "Hidden Alpha", "# Hidden Alpha\nSee Alpha Guide.\n", 440, "PRIVATE")
        extended = (*cat, hidden)
        for source in extended:
            publish_references(w, source, extended, user=admin)
    paired = selection(engine, strategy(extended, depth=2, neighbours=1), uid)
    assert paired.ranking == base.ranking
    assert prepare_vector_evidence(base.ranking.final.evidence) == prepare_vector_evidence(paired.ranking.final.evidence)
    assert [vector_citation_payload(x) for x in base.ranking.final.evidence] == [
        vector_citation_payload(x) for x in paired.ranking.final.evidence]
    for key in ("queries", "examined_edges", "seeds", "documents", "frontier_sizes"):
        assert [p[key] for p in paired.work["passes"]] == [p[key] for p in base.work["passes"]]


def test_concurrent_retirement_cannot_cross_fusion_boundary(reference_db, monkeypatch):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    exp = strategy(cat, depth=2)
    from app.services import hybrid_okf_experiment as module
    original = module.fuse
    attempted = []
    def during_fusion(*args, **kwargs):
        if not attempted:
            with Session(engine) as writer, pytest.raises(DBAPIError) as error, writer.begin():
                writer.execute(text("SET LOCAL lock_timeout='75ms'"))
                writer.execute(update(ReferenceBatch).values(status="retired"))
            assert error.value.orig.sqlstate == "55P03"
            attempted.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(module, "fuse", during_fusion)
    before = selection(engine, exp, uid)
    assert before.state == "expanded" and attempted
    with Session(engine) as w, w.begin():
        change(w, cat, "reference", uid)
    with Session(engine) as s:
        assert not exp.refresh(s, request=request(s.get(User, uid)), previous=before).ranking.paths


def test_different_republished_build_rejects_old_path(reference_db):
    engine, _ = reference_db
    aid, uid, cat = create(engine)
    exp = strategy(cat, depth=2)
    before = selection(engine, exp, uid)
    with Session(engine) as w, w.begin():
        change(w, cat, "retire", uid)
    from app.services.okf_graph_store import persist_graph
    with Session(engine) as w, w.begin():
        admin = w.get(User, aid)
        persist_graph(w, cat[1], user=admin)
        for source in cat:
            publish_references(w, source, cat, user=admin)
    with Session(engine) as s:
        after = exp.refresh(s, request=request(s.get(User, uid)), previous=before)
        assert not after.ranking.paths
        assert after.ranking.final == before.ranking.baseline


def test_corrupt_sidecar_never_authorizes_a_shared_boost(reference_db):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    exp = strategy(cat, depth=2)
    item = selection(engine, exp, uid)
    old = item.ranking.paths[0]
    bad = replace(old, seed_chunk=cat[2].chunks[0].chunk_id)
    forged = replace(item, ranking=replace(item.ranking, paths=(bad, *item.ranking.paths[1:])))
    with Session(engine) as s:
        current = exp.refresh(s, request=request(s.get(User, uid)), previous=forged)
        assert current.ranking.final == item.ranking.baseline and not current.ranking.paths


def test_missing_graph_table_rolls_back_only_optional_reads(reference_db):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    with Session(engine) as s, s.begin():
        s.execute(text("ALTER TABLE okf_reference_batches RENAME TO absent_batches"))
        out = strategy(cat).retrieve(s, request=request(s.get(User, uid)))
        assert out.ranking.final is out.ranking.baseline and out.state == "unavailable"
        assert s.scalar(text("SELECT 1")) == 1


def test_stale_reference_cannot_resolve_through_visible_duplicate_title(reference_db):
    engine, _ = reference_db
    aid, uid, cat = create(engine)
    with Session(engine) as w, w.begin():
        duplicate = document(w, w.get(User, aid), "Beta Policy", "# Beta Policy\n", 470)
    result = selection(engine, strategy((*cat, duplicate)), uid)
    assert result.state == "unavailable" and result.ranking.final is result.ranking.baseline


def test_real_sql_lock_timeout_preserves_authorized_fallback_and_caller_settings(reference_db):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    with Session(engine) as writer, Session(engine) as s:
        writer.scalar(select(ReferenceBatch).with_for_update().limit(1))
        old = s.scalar(text("SHOW lock_timeout"))
        result = strategy(cat).retrieve(s, request=request(s.get(User, uid)))
        assert not result.ranking.paths and result.ranking.final is result.ranking.baseline
        assert result.state == "unavailable"
        assert s.scalar(text("SHOW lock_timeout")) == old


def test_source_version_mismatch_in_supplied_catalog_falls_back(reference_db):
    engine, _ = reference_db
    _, uid, cat = create(engine)
    stale = replace(cat[1], version_id=str(UUID(int=999)))
    result = selection(engine, strategy((cat[0], stale, cat[2])), uid)
    assert result.state == "unavailable" and result.ranking.final is result.ranking.baseline


def test_vector_only_passage_edited_before_hybrid_identity_lock(reference_db, monkeypatch):
    from app.services import hybrid_retrieval_strategy as module
    engine, _ = reference_db
    _, uid, cat = create(engine)
    original = module.revalidate_sources
    edited = []

    def edit_before_lock(*args, **kwargs):
        with Session(engine) as writer, writer.begin():
            writer.execute(text("SET LOCAL lock_timeout='300ms'"))
            writer.get(DocumentChunk, UUID(cat[0].chunks[3].chunk_id)).text = "Changed concurrently"
        edited.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "revalidate_sources", edit_before_lock)
    with pytest.raises(RetrievalAuthorizationError):
        selection(engine, strategy(None), uid)
    assert edited == [True]


@pytest.mark.parametrize("operation", ["reclassify", "republish", "revoke", "delete"])
def test_concurrent_writer_waits_for_ranked_evidence(reference_db, operation):
    engine, _ = reference_db
    aid, uid, cat = create(engine)
    exp = strategy(cat, depth=2)
    with Session(engine) as s, s.begin():
        result = exp.retrieve(s, request=request(s.get(User, uid)))
        assert cat[2].chunks[0].chunk_id in result.ranking.dependencies_by_chunk
        with Session(engine) as writer, pytest.raises(DBAPIError) as failure, writer.begin():
            writer.execute(text("SET LOCAL lock_timeout='100ms'"))
            if operation == "republish":
                publish_references(writer, cat[0], cat, user=writer.get(User, aid))
            elif operation == "revoke":
                writer.get(User, uid).auth_version += 1
            elif operation == "delete":
                change(writer, cat, "deleted", uid)
            else:
                change(writer, cat, "classification", uid)
        assert failure.value.orig.sqlstate == "55P03"
