"""Explicit admin materialization; permission-first pgvector hint inspection. No commits/hooks."""
from dataclasses import asdict
import uuid
from sqlalchemy import select,update,func
from app.models import Document,DocumentVersion,DocumentChunk
from app.models.okf_semantic import SemanticRun,SemanticVector,SemanticDependency,SemanticCandidate
from app.services.okf_graph_store import _user
from app.services.okf_reference_store import _lock_documents,_build
from app.services.document_retrieval import _retrieval_conditions
from app.services.okf_graph import construct_graph
from app.services.okf_concepts import ConceptError
from app.services.okf_references import digest
from app.services.okf_semantic import EmbeddingSpec,CandidateConfig,pool_concept,vector_hash,ALGORITHM_VERSION,MAX_VECTORS

def _embedding_spec(value,method):
    try:
        if method=='dedicated':
            from app.services.okf_dedicated import DedicatedSpec
            return DedicatedSpec(**value)
        return EmbeddingSpec(**value)
    except (TypeError,ValueError):raise ConceptError('invalid_semantic_embedding_configuration') from None

def _materialize(session,catalog,receipts,spec,method,user):
    valid={};unavailable=[]
    for source in sorted(catalog,key=lambda s:s.document_id):
        concepts=construct_graph(source,role='admin').concepts
        try:
            build,nodes,witnesses=_build(session,source,user)
            version=session.get(DocumentVersion,uuid.UUID(source.version_id),populate_existing=True)
            if version.embedding_status!='complete' or version.embedding_model!=spec.model or version.embedding_dimensions!=spec.dimensions:
                raise ConceptError('incompatible_or_incomplete_source_embeddings')
            chunks={str(c.id):c for c in session.scalars(select(DocumentChunk).where(DocumentChunk.document_version_id==version.id).execution_options(populate_existing=True))}
        except ConceptError as error:
            unavailable.extend(dict(concept_key=c.concept_id,reason=str(error)) for c in concepts);continue
        for concept in concepts:
            try:
                if method=='dedicated':
                    from app.services.okf_dedicated import dedicated_vector
                    pooled=dedicated_vector(source,concept,receipts,spec=spec)
                else:pooled=pool_concept(source,concept,receipts,spec=spec,method=method)
                for dependency in pooled.dependencies:
                    chunk=chunks[dependency['chunk_id']]
                    if chunk.embedding is None or vector_hash(list(chunk.embedding))!=dependency['vector_hash']:
                        raise ConceptError('source_embedding_changed_or_missing')
                valid[concept.concept_id]=(source,build,nodes[concept.concept_id],witnesses[nodes[concept.concept_id].id],pooled)
            except ConceptError as error:unavailable.append(dict(concept_key=concept.concept_id,reason=str(error)))
    if len(valid)>MAX_VECTORS:raise ConceptError('semantic_vector_limit_exceeded')
    return valid,unavailable

def _neighbours(session,origin,eligible,config):
    distance=SemanticVector.embedding.cosine_distance(list(origin.embedding))
    statement=select(SemanticVector.id,distance.label('distance')).where(SemanticVector.id.in_(eligible),SemanticVector.id!=origin.id)
    if config.scope=='cross':statement=statement.where(SemanticVector.version_id!=origin.version_id)
    elif config.scope=='same':statement=statement.where(SemanticVector.version_id==origin.version_id)
    rows=session.execute(statement.order_by(distance,SemanticVector.concept_key,SemanticVector.id).limit(config.depth)).all()
    return [(key,max(-1.0,min(1.0,1-float(d)))) for key,d in rows if 1-float(d)>=config.minimum_similarity][:config.neighbours]

def discover_pgvector(session,rows,config):
    byid={r.id:r for r in rows};lists={r.id:_neighbours(session,r,list(byid),config) for r in rows}
    if config.mutual:
        lists={key:[(other,score) for other,score in values if key in {k for k,s in lists[other]}] for key,values in lists.items()}
    return lists

def publish_semantic(session,catalog,receipts,*,spec,method,config,user):
    """Publish vectors and canonical pairs atomically; global pairs are admin diagnostics only."""
    # Reconstruct typed configs: caller cannot bypass dataclass validation with a modified object.
    spec=_embedding_spec(asdict(spec),method);config=CandidateConfig(**asdict(config))
    if method not in ('single','mean','coverage','dedicated'):raise ConceptError('unknown_concept_pooling_method')
    with session.begin_nested():
        user=_user(session,user)
        if user.role.name.casefold()!='admin':raise ConceptError('semantic_publication_requires_admin')
        user=_lock_documents(session,catalog,user)
        valid,unavailable=_materialize(session,catalog,receipts,spec,method,user)
        scope=digest([sorted(s.document_id for s in catalog),asdict(spec),method,asdict(config)])
        fingerprint=digest([ALGORITHM_VERSION,scope,sorted((key,data[-1].fingerprint) for key,data in valid.items()),unavailable])
        old=session.scalar(select(SemanticRun).where(SemanticRun.fingerprint==fingerprint))
        if old and old.status=='published':
            present={key:fp for key,fp in session.execute(select(SemanticVector.concept_key,SemanticVector.fingerprint).where(SemanticVector.run_id==old.id))}
            dep_count=session.scalar(select(func.count()).select_from(SemanticDependency).join(SemanticVector,SemanticVector.id==SemanticDependency.vector_id).where(SemanticVector.run_id==old.id))
            pair_count=session.scalar(select(func.count()).select_from(SemanticCandidate).where(SemanticCandidate.run_id==old.id))
            if present=={key:data[-1].fingerprint for key,data in valid.items()} and dep_count==old.expected_dependencies and pair_count==old.expected_candidates:return old.id
        if old:session.delete(old);session.flush()
        rid=uuid.uuid5(uuid.NAMESPACE_URL,'companyos-semantic:'+fingerprint)
        run=SemanticRun(id=rid,scope_key=scope,fingerprint=fingerprint,status='staging',method=method,algorithm_version=ALGORITHM_VERSION,
            embedding_config=asdict(spec),search_config=asdict(config),unavailable=unavailable,expected_vectors=len(valid),
            expected_dependencies=sum(len(data[-1].dependencies) for data in valid.values()),expected_candidates=0)
        session.add(run);session.flush()
        vectors=[]
        for key,(source,build,node,witness,pooled) in sorted(valid.items()):
            vid=uuid.uuid5(rid,key)
            row=SemanticVector(id=vid,run_id=rid,concept_id=node.id,concept_key=key,build_id=build.id,version_id=uuid.UUID(source.version_id),
                evidence_id=witness.id,fingerprint=pooled.fingerprint,embedding=list(pooled.vector),dependencies=list(pooled.dependencies),skipped=list(pooled.skipped))
            vectors.append(row);session.add(row)
        session.flush()
        for row in vectors:
            for dep in row.dependencies:
                session.add(SemanticDependency(id=uuid.uuid5(row.id,dep['chunk_id']),vector_id=row.id,version_id=row.version_id,
                    chunk_id=uuid.UUID(dep['chunk_id']),vector_hash=dep['vector_hash'],input_hash=dep['input_hash'],span_start=dep['start'],span_end=dep['end'],weight=dep['weight']))
        session.flush()
        pairs={}
        for source,neighbours in discover_pgvector(session,vectors,config).items():
            for target,score in neighbours:
                a,b=sorted((source,target),key=str)
                entry=pairs.setdefault((a,b),dict(score=score,selected_ab=False,selected_ba=False))
                entry['selected_ab' if source==a else 'selected_ba']=True
        for (a,b),entry in sorted(pairs.items(),key=lambda x:str(x[0])):
            session.add(SemanticCandidate(id=uuid.uuid5(rid,str(a)+':'+str(b)),run_id=rid,source_id=a,target_id=b,
                relationship_type='SEMANTICALLY_RELATED',status='candidate',**entry))
        run.expected_candidates=len(pairs);session.flush()
        session.execute(update(SemanticRun).where(SemanticRun.scope_key==scope,SemanticRun.status=='published').values(status='retired'))
        run.status='published';session.flush()
        return rid

def _inspect_semantic(session,run_id,source,catalog,receipts,*,user,concept_key):
    """Re-rank BEFORE top-k within authorized CURRENT vectors; never expose global pairs/counts."""
    user=_user(session,user)
    run=session.get(SemanticRun,run_id,populate_existing=True)
    if run is None or run.status!='published':return []
    spec=_embedding_spec(run.embedding_config,run.method);config=CandidateConfig(**run.search_config)
    ids=[uuid.UUID(s.document_id) for s in catalog]
    permitted=set(session.scalars(select(Document.id).join(DocumentVersion,DocumentVersion.document_id==Document.id)
        .join(DocumentChunk,DocumentChunk.document_version_id==DocumentVersion.id).where(Document.id.in_(ids),*_retrieval_conditions(user,spec.model)).distinct()))
    authorized=tuple(s for s in catalog if uuid.UUID(s.document_id) in permitted)
    if source not in authorized:return []
    user=_lock_documents(session,authorized,user)
    valid,unavailable=_materialize(session,authorized,receipts,spec,run.method,user)
    stored=session.scalars(select(SemanticVector).where(SemanticVector.run_id==run.id,SemanticVector.concept_key.in_(valid))).all()
    eligible={}
    for row in stored:
        s,b,n,w,p=valid[row.concept_key]
        deps=session.scalars(select(SemanticDependency).where(SemanticDependency.vector_id==row.id)).all()
        expected={(d['chunk_id'],d['vector_hash'],d['input_hash'],d['start'],d['end'],d['weight']) for d in p.dependencies}
        actual={(str(d.chunk_id),d.vector_hash,d.input_hash,d.span_start,d.span_end,d.weight) for d in deps}
        if (row.fingerprint==p.fingerprint and row.build_id==b.id and row.concept_id==n.id and row.evidence_id==w.id
            and row.version_id==uuid.UUID(s.version_id) and vector_hash(list(row.embedding))==vector_hash(p.vector) and expected==actual):eligible[row.id]=row
    origin=next((r for r in eligible.values() if r.concept_key==concept_key),None)
    if origin is None:return []
    neighbours=_neighbours(session,origin,list(eligible),config)
    if config.mutual:
        neighbours=[(key,score) for key,score in neighbours if origin.id in {k for k,s in _neighbours(session,eligible[key],list(eligible),config)}]
    return [(eligible[key].concept_key,valid[eligible[key].concept_key][2].title,score,'SEMANTICALLY_RELATED') for key,score in neighbours]

def inspect_semantic(session,run_id,source,catalog,receipts,*,user,concept_key):
    try:return _inspect_semantic(session,run_id,source,catalog,receipts,user=user,concept_key=concept_key)
    except ConceptError:return []
