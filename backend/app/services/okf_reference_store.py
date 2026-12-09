"""Admin-only discovery; internal authorized inspection. No commit, route or worker hook."""
from dataclasses import asdict, replace
import uuid
from sqlalchemy import select, update
from app.models import Document, DocumentVersion, DocumentChunk
from app.models.okf_graph import GraphBuild, GraphConcept, GraphSource
from app.models.okf_reference import ReferenceBatch, ReferenceEdge, ReferenceIssue
from app.services.document_retrieval import _retrieval_conditions
from app.services.okf_graph_store import _user, _current
from app.services.okf_graph import construct_graph
from app.services.okf_concepts import ConceptError, text_digest
from app.services.okf_references import (Reference, detect_references, resolve_reference, discover_references,
    digest, catalog_fingerprint, MAX_CATALOG, DETECTOR_VERSION, BUILDER_VERSION)


def _catalog_hash(session):
    rows=session.execute(select(Document.id,DocumentVersion.id,Document.title,Document.visibility,
        DocumentVersion.extracted_text,GraphBuild.fingerprint).join(DocumentVersion,DocumentVersion.document_id==Document.id)
        .join(GraphBuild,GraphBuild.document_version_id==DocumentVersion.id).where(GraphBuild.status=='published',
        Document.active_version_id==DocumentVersion.id,Document.deleted_at.is_(None),
        DocumentVersion.extraction_status=='complete',DocumentVersion.extracted_text.is_not(None))).all()
    return digest(sorted((str(d),str(v),title,visibility,text_digest(body),fp) for d,v,title,visibility,body,fp in rows))


def _lock_documents(session,catalog,user):
    user=_user(session,user)
    if len(catalog)>MAX_CATALOG or len({s.document_id for s in catalog})!=len(catalog):raise ConceptError('invalid_reference_catalog')
    try:ids=sorted(uuid.UUID(s.document_id) for s in catalog)
    except ValueError:raise ConceptError('invalid_reference_catalog') from None
    # One order for both endpoints and concurrent opposite-direction builds.
    session.scalars(select(Document).where(Document.id.in_(ids)).order_by(Document.id).with_for_update()).all()
    return user


def _build(session,source,user):
    user,document,version,chunks=_current(session,source,user,lock=True)
    graph=construct_graph(source,role=user.role.name.casefold())
    build=session.scalar(select(GraphBuild).where(GraphBuild.document_version_id==version.id,
        GraphBuild.status=='published',GraphBuild.fingerprint==graph.fingerprint))
    if not build:raise ConceptError('reference_graph_unavailable')
    nodes={n.concept_key:n for n in session.scalars(select(GraphConcept).where(GraphConcept.build_id==build.id))}
    expected={c.concept_id:(c.label,c.kind) for c in graph.concepts}
    if {k:(n.title,n.concept_type) for k,n in nodes.items()}!=expected:raise ConceptError('reference_graph_unavailable')
    witnesses={}
    mappings=session.scalars(select(GraphSource).where(GraphSource.build_id==build.id).order_by(GraphSource.id)).all()
    wanted={(c.concept_id,chunk,m.start,m.end,text_digest(m.quote)) for c in graph.concepts for m in c.mentions for chunk in m.chunk_ids}
    actual={(next((key for key,n in nodes.items() if n.id==m.concept_id),None),str(m.chunk_id),m.span_start,m.span_end,m.quote_hash) for m in mappings}
    if wanted!=actual:raise ConceptError('reference_graph_unavailable')
    for m in mappings:witnesses.setdefault(m.concept_id,m)
    return build,nodes,witnesses


def _partition(source,catalog):
    published=[];issues=[];seen=set()
    for result in discover_references(source,catalog):
        if result.status=='resolved':
            anchors=sorted((a for a in source.chunks if a.start<=result.reference.start and result.reference.end<=a.end),key=lambda a:a.chunk_id)
            if not anchors:result=replace(result,status='unresolved',reason='reference_without_chunk')
            elif (result.source_key,result.target_key) in seen:result=replace(result,status='redundant',reason='additional_support_same_pair')
            else:
                seen.add((result.source_key,result.target_key));published.append((result,anchors[0]));continue
        issues.append(result)
    return published,issues


def publish_references(session,source,catalog,*,user):
    """Caller owns transaction. Complete admin catalog prevents hidden-title guessing."""
    with session.begin_nested():
        user=_user(session,user)
        if user.role.name.casefold()!='admin':raise ConceptError('reference_discovery_requires_admin')
        user=_lock_documents(session,catalog,user)
        if source not in catalog:raise ConceptError('reference_source_not_in_catalog')
        builds={s.document_id:_build(session,s,user) for s in sorted(catalog,key=lambda s:s.document_id)}
        cat_hash=catalog_fingerprint(catalog)
        if cat_hash!=_catalog_hash(session):raise ConceptError('reference_catalog_incomplete_or_stale')
        edges,issues=_partition(source,catalog);origin=builds[source.document_id][0]
        fingerprint=digest([DETECTOR_VERSION,BUILDER_VERSION,cat_hash,str(origin.id),[asdict(r) for r,a in edges],[asdict(r) for r in issues]])
        existing=session.scalar(select(ReferenceBatch).where(ReferenceBatch.source_build_id==origin.id,ReferenceBatch.fingerprint==fingerprint))
        if existing and existing.status=='published':return existing.id
        if existing:session.delete(existing);session.flush()
        bid=uuid.uuid5(uuid.NAMESPACE_URL,'companyos-reference:'+fingerprint)
        batch=ReferenceBatch(id=bid,source_build_id=origin.id,fingerprint=fingerprint,catalog_hash=cat_hash,
            detector_version=DETECTOR_VERSION,builder_version=BUILDER_VERSION,status='staging',expected_edges=len(edges),expected_issues=len(issues))
        session.add(batch);session.flush()
        for result,anchor in edges:
            target,nodes,witnesses=builds[result.target_document]
            src=builds[source.document_id][1][result.source_key];dst=nodes[result.target_key]
            reference=result.reference
            session.add(ReferenceEdge(id=uuid.uuid5(bid,result.source_key+':'+result.target_key),batch_id=bid,
                source_build_id=origin.id,target_build_id=target.id,source_version_id=uuid.UUID(source.version_id),target_version_id=uuid.UUID(result.target_version),
                source_id=src.id,target_id=dst.id,source_evidence_id=builds[source.document_id][2][src.id].id,target_evidence_id=witnesses[dst.id].id,
                reference_chunk_id=uuid.UUID(anchor.chunk_id),span_start=reference.start,span_end=reference.end,quote_hash=text_digest(reference.quote),
                resolution_method=result.method,relationship_type='REFERENCES',evidence=dict(reference=asdict(reference),
                    chunk_start=anchor.start,chunk_end=anchor.end,source_hash=source.text_sha256,
                    target_hash=next(s.text_sha256 for s in catalog if s.document_id==result.target_document),
                    locations=[asdict(loc) for loc in source.locations if loc.start<=reference.start and reference.end<=loc.end])))
        for result in issues:
            ref=result.reference
            session.add(ReferenceIssue(id=uuid.uuid5(bid,f'issue:{ref.start}:{ref.end}'),batch_id=bid,span_start=ref.start,span_end=ref.end,
                status=result.status,reason=result.reason,reference=asdict(ref)))
        session.flush()
        session.execute(update(ReferenceBatch).where(ReferenceBatch.source_build_id==origin.id,ReferenceBatch.status=='published').values(status='retired'))
        batch.status='published';session.flush()
        return bid


def inspect_references(session,source,catalog,*,user,concept_key,direction='outgoing',embedding_model='gemini-embedding-2'):
    """Internal one-hop inspection only. Returns no issues, hidden counts or denied titles."""
    if direction not in ('outgoing','incoming'):raise ConceptError('unsupported_reference_query')
    try:
        user=_lock_documents(session,catalog,user)
        root,nodes,witnesses=_build(session,source,user)
        if concept_key not in nodes:return []
        snapshots={s.document_id:s for s in catalog}
        if source not in catalog:return []
        near=ReferenceEdge.source_id if direction=='outgoing' else ReferenceEdge.target_id
        rows=session.scalars(select(ReferenceEdge).where(near==nodes[concept_key].id).order_by(ReferenceEdge.id)).all()
        results=[]
        for edge in rows:
            batch=session.get(ReferenceBatch,edge.batch_id,populate_existing=True)
            if not batch or batch.status!='published':continue
            src=next((s for s in catalog if s.version_id==str(edge.source_version_id)),None)
            dst=next((s for s in catalog if s.version_id==str(edge.target_version_id)),None)
            if src is None or dst is None:continue
            try:
                sb,snodes,sw=_build(session,src,user);tb,tnodes,tw=_build(session,dst,user)
            except ConceptError:continue
            # Both source and target evidence must pass existing retrieval eligibility.
            def eligible(snapshot):
                actual=session.scalars(select(DocumentChunk.id).join(DocumentVersion,DocumentChunk.document_version_id==DocumentVersion.id)
                    .join(Document,Document.id==DocumentVersion.document_id).where(DocumentVersion.id==uuid.UUID(snapshot.version_id),
                    *_retrieval_conditions(user,embedding_model))).all()
                return {uuid.UUID(a.chunk_id) for a in snapshot.chunks}<=set(actual)
            if not eligible(src) or not eligible(dst):continue
            # Revalidate the PUBLISHED binding, not today's hidden corpus cardinality.
            # New unrelated/private documents must not change an authorized response.
            bound=tuple({s.document_id:s for s in (src,dst)}.values())
            try:result=resolve_reference(src,Reference(**edge.evidence['reference']),bound)
            except (ConceptError,TypeError,KeyError):continue
            if result.status!='resolved' or result.target_document!=dst.document_id:continue
            anchors=sorted((a for a in src.chunks if a.start<=result.reference.start and result.reference.end<=a.end),key=lambda a:a.chunk_id)
            if not anchors or result.source_key not in snodes or result.target_key not in tnodes:continue
            anchor=anchors[0]
            if (snodes[result.source_key].id!=edge.source_id or tnodes[result.target_key].id!=edge.target_id
                or edge.span_start!=result.reference.start or edge.span_end!=result.reference.end):continue
            if (edge.source_build_id!=sb.id or edge.target_build_id!=tb.id or edge.source_evidence_id!=sw[edge.source_id].id
                or edge.target_evidence_id!=tw[edge.target_id].id or str(edge.reference_chunk_id)!=anchor.chunk_id
                or edge.quote_hash!=text_digest(result.reference.quote) or edge.resolution_method!=result.method
                or edge.evidence.get('reference')!=asdict(result.reference)):continue
            other=tnodes[result.target_key] if direction=='outgoing' else snodes[result.source_key]
            results.append((other.concept_key,other.title,'REFERENCES'))
        return results
    except ConceptError:return []
