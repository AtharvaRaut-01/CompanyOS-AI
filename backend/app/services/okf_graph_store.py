"""Explicit, internal, transaction-owned graph persistence and one-hop inspection.

Never commits. No ingestion hooks, provider fallback or public endpoints.
"""
from dataclasses import asdict
import uuid
from sqlalchemy import select, update
from app.models import Document, DocumentVersion, DocumentChunk, User, Role
from app.models.okf_graph import GraphBuild, GraphConcept, GraphSource, GraphEdge
from app.services.document_access import readable_document_predicate
from app.services.document_retrieval import _retrieval_conditions
from app.services.okf_concepts import ConceptError, text_digest
from app.services.okf_graph import construct_graph, BUILDER_VERSION


def _id(build_id, value):
    return uuid.uuid5(build_id, value)


def _user(session, user):
    persisted = session.scalar(select(User).where(User.id == user.id).with_for_update(read=True).execution_options(populate_existing=True))
    if persisted is None or not persisted.is_active or not persisted.is_verified:
        raise ConceptError('graph_source_unavailable')
    session.refresh(persisted, ['role'])
    session.scalar(select(Role).where(Role.id == persisted.role_id).with_for_update(read=True)
                   .execution_options(populate_existing=True))
    return persisted


def _current(session, source, user, *, lock=False):
    user = _user(session, user)
    try:
        did, vid = uuid.UUID(source.document_id), uuid.UUID(source.version_id)
    except (ValueError, AttributeError):
        raise ConceptError('graph_source_unavailable') from None
    statement = select(Document).where(Document.id == did, Document.deleted_at.is_(None),
        Document.active_version_id == vid, readable_document_predicate(user)).execution_options(populate_existing=True)
    if lock:
        statement = statement.with_for_update()
    document = session.scalar(statement)
    version_statement = select(DocumentVersion).where(DocumentVersion.id == vid).execution_options(populate_existing=True)
    if lock:
        version_statement = version_statement.with_for_update()
    version = session.scalar(version_statement) if document else None
    if (version is None or version.document_id != did or version.extraction_status != 'complete'
            or source.text != version.extracted_text or source.visibility != document.visibility
            or source.title != document.title):
        raise ConceptError('graph_source_unavailable')
    chunks_statement = select(DocumentChunk).where(DocumentChunk.document_version_id == vid).execution_options(populate_existing=True)
    if lock:
        chunks_statement = chunks_statement.with_for_update()
    chunks = {str(c.id): c for c in session.scalars(chunks_statement)}
    for anchor in source.chunks:
        chunk = chunks.get(anchor.chunk_id)
        if chunk is None or chunk.text != source.text[anchor.start:anchor.end]:
            raise ConceptError('graph_provenance_unavailable')
    return user, document, version, chunks


def persist_graph(session, source, *, user, graph=None):
    """Publish all rows atomically inside a savepoint; caller owns outer commit.

    Document/version/chunk locks follow existing lifecycle authority. Same-version
    writers serialize; READ COMMITTED readers see the old build until commit.
    """
    with session.begin_nested():
        user, document, version, chunks = _current(session, source, user, lock=True)
        expected = construct_graph(source, role=user.role.name.casefold())
        if graph is not None and graph != expected:
            raise ConceptError('graph_construction_mismatch')
        graph = expected
        if any(not m.chunk_ids for c in graph.concepts for m in c.mentions):
            raise ConceptError('complete_chunk_provenance_required')
        existing = session.scalar(select(GraphBuild).where(GraphBuild.document_version_id == version.id,
                                                         GraphBuild.fingerprint == graph.fingerprint))
        if existing and existing.status == 'published':
            return existing.id
        if existing:
            session.delete(existing); session.flush()
        build_id = uuid.uuid5(uuid.NAMESPACE_URL, 'companyos-graph:' + graph.fingerprint)
        build = GraphBuild(id=build_id, document_version_id=version.id, fingerprint=graph.fingerprint,
            source_hash=source.text_sha256, visibility=source.visibility, extractor_version='1.0.0',
            builder_version=BUILDER_VERSION, status='staging', expected_nodes=len(graph.concepts),
            expected_edges=len(graph.edges))
        session.add(build); session.flush()
        evidence = {}
        for concept in graph.concepts:
            cid = _id(build_id, concept.concept_id)
            session.add(GraphConcept(id=cid, build_id=build_id, document_version_id=version.id,
                concept_key=concept.concept_id, title=concept.label, concept_type=concept.kind))
        session.flush()
        for concept in graph.concepts:
            cid = _id(build_id, concept.concept_id)
            for mention in concept.mentions:
                for chunk in mention.chunk_ids:
                    sid = _id(cid, f'{chunk}:{mention.start}:{mention.end}')
                    evidence.setdefault((concept.concept_id, mention.start), sid)
                    session.add(GraphSource(id=sid, concept_id=cid, build_id=build_id,
                        document_version_id=version.id, chunk_id=uuid.UUID(chunk), span_start=mention.start,
                        span_end=mention.end, quote_hash=text_digest(mention.quote),
                        location=dict(line=mention.line_number, chunk_start=next(a.start for a in source.chunks if a.chunk_id == chunk),
                            chunk_end=next(a.end for a in source.chunks if a.chunk_id == chunk),
                            locations=[asdict(source.locations[i]) for i in mention.location_indices])))
        session.flush()
        for edge in graph.edges:
            session.add(GraphEdge(id=_id(build_id, edge.source + ':' + edge.target + ':' + edge.relationship_type),
                build_id=build_id, document_version_id=version.id, source_id=_id(build_id, edge.source),
                target_id=_id(build_id, edge.target), relationship_type=edge.relationship_type,
                method='structural', status='accepted', builder_version=BUILDER_VERSION,
                source_evidence_id=evidence[edge.source, edge.parent_start],
                target_evidence_id=evidence[edge.target, edge.child_start], evidence=asdict(edge)))
        session.flush()
        session.execute(update(GraphBuild).where(GraphBuild.document_version_id == version.id,
            GraphBuild.status == 'published').values(status='retired'))
        build.status = 'published'
        session.flush()
        return build_id


def record_failed_build(session, source, *, user, failure_code='build_failed'):
    """Optional explicit failure receipt AFTER rollback, in caller's transaction."""
    if failure_code not in ('build_failed', 'invalid_provenance'):
        raise ConceptError('invalid_failure_code')
    with session.begin_nested():
        user, document, version, chunks = _current(session, source, user, lock=True)
        graph = construct_graph(source, role=user.role.name.casefold())
        existing = session.scalar(select(GraphBuild).where(GraphBuild.document_version_id == version.id,
                                                          GraphBuild.fingerprint == graph.fingerprint))
        if existing:
            return existing.id
        build = GraphBuild(document_version_id=version.id, fingerprint=graph.fingerprint,
            source_hash=source.text_sha256, visibility=source.visibility, extractor_version='1.0.0',
            builder_version=BUILDER_VERSION, status='failed', expected_nodes=len(graph.concepts),
            expected_edges=len(graph.edges), failure_code=failure_code)
        session.add(build); session.flush()
        return build.id


def inspect_adjacency(session, source, *, user, concept_key, direction='outgoing',
                      relationship_type='CONTAINS', embedding_model='gemini-embedding-2'):
    """Internal diagnostic only. Revalidates ALL required evidence before returning titles.

    No recursion/expansion or endpoint. A missing/ineligible source returns no
    information; future traversal must repeat authorization on every hop.
    """
    if direction not in ('outgoing','incoming') or relationship_type != 'CONTAINS':
        raise ConceptError('unsupported_graph_query')
    try:
        user, document, version, chunks = _current(session, source, user, lock=True)
        # Reuse the actual retrieval predicate, including current embedding eligibility.
        eligible = session.scalars(select(DocumentChunk.id).join(DocumentVersion,
            DocumentChunk.document_version_id == DocumentVersion.id).join(Document,
            Document.id == DocumentVersion.document_id).where(DocumentVersion.id == version.id,
            *_retrieval_conditions(user, embedding_model))).all()
        graph = construct_graph(source, role=user.role.name.casefold())
        build = session.scalar(select(GraphBuild).where(GraphBuild.document_version_id == version.id,
            GraphBuild.status == 'published', GraphBuild.fingerprint == graph.fingerprint,
            GraphBuild.visibility == document.visibility, GraphBuild.source_hash == source.text_sha256))
        if not build:
            return []
        mappings = session.scalars(select(GraphSource).where(GraphSource.build_id == build.id)).all()
        if any(m.chunk_id not in eligible or m.chunk_id not in {uuid.UUID(a.chunk_id) for a in source.chunks}
               or source.text[m.span_start:m.span_end] != chunks[str(m.chunk_id)].text[m.span_start-m.location['chunk_start']:m.span_end-m.location['chunk_start']]
               or text_digest(source.text[m.span_start:m.span_end]) != m.quote_hash for m in mappings):
            return []
        origin = session.scalar(select(GraphConcept.id).where(GraphConcept.build_id == build.id,
                                                            GraphConcept.concept_key == concept_key))
        if origin is None:
            return []
        near, far = ((GraphEdge.source_id, GraphEdge.target_id) if direction == 'outgoing'
                     else (GraphEdge.target_id, GraphEdge.source_id))
        return list(session.execute(select(GraphConcept.concept_key, GraphConcept.title, GraphEdge.relationship_type)
            .join(GraphEdge, GraphConcept.id == far).where(GraphEdge.build_id == build.id,
                near == origin, GraphEdge.relationship_type == relationship_type,
                GraphEdge.status == 'accepted', GraphEdge.method == 'structural')
            .order_by(GraphConcept.concept_key)).tuples())
    except ConceptError:
        return []
