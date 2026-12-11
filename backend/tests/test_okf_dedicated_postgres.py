"""Geometry-only synthetic integration tests; no semantic accuracy claims."""
from dataclasses import asdict, replace
from concurrent.futures import ThreadPoolExecutor
import uuid
import pytest
from sqlalchemy import select, func, event, text
from sqlalchemy.orm import Session
from app.models import User, Role, Document, DocumentVersion, DocumentChunk
from app.models.okf_semantic import SemanticRun, SemanticVector, SemanticCandidate
from app.services.okf_semantic import CandidateConfig
from app.services.okf_semantic_store import publish_semantic, inspect_semantic
from app.services.okf_dedicated import DedicatedSpec, prepare_concept, make_dedicated_embedding
from app.services.okf_graph import construct_graph
from test_okf_semantic_postgres import semantic_db, setup, SPEC, CFG, vector
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import add_doc
from app.services.okf_semantic import make_embedding

DEDICATED = DedicatedSpec('fixture','gemini-embedding-2','dedicated-geometry',source_config=asdict(SPEC))


def populate(session):
    admin,catalog,receipts=setup(session)
    for source in catalog:
        values=list(session.get(DocumentChunk,uuid.UUID(source.chunks[0].chunk_id)).embedding)
        for concept in construct_graph(source,role='admin').concepts:
            prepared=prepare_concept(source,concept,role='admin')
            receipts[concept.concept_id]=make_dedicated_embedding(prepared,values,DEDICATED)
    return admin,catalog,receipts


def test_dedicated_atomic_idempotent_publication_and_permission_first_inspection(semantic_db):
    engine,_=semantic_db
    with Session(engine) as session,session.begin():
        admin,catalog,receipts=populate(session)
        pooled=publish_semantic(session,catalog,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        run=publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CFG,user=admin)
        assert run!=pooled and session.get(SemanticRun,pooled).status=='published'
        assert publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CFG,user=admin)==run
        assert session.get(SemanticRun,run).embedding_config['representation_version']=='2.0.0'
        reader=User(name='Reader',email='dedicated-reader@example.test',password_hash='synthetic',role=Role(name='employee'),is_verified=True);session.add(reader);session.flush()
        key=construct_graph(catalog[0],role='admin').concepts[0].concept_id
        assert inspect_semantic(session,run,catalog[0],catalog,receipts,user=admin,concept_key=key)[0][1]=='Secret'
        result=inspect_semantic(session,run,catalog[0],catalog,receipts,user=reader,concept_key=key)
        assert result[0][1]=='Accessible' and abs(result[0][2]-.8)<1e-5 and result[0][3]=='SEMANTICALLY_RELATED'


@pytest.mark.parametrize('change',['deleted','reclassified','inactive','chunk','dedicated','provenance','model','graph','disabled','role'])
def test_dedicated_current_source_and_actor_invalidations(semantic_db,change):
    engine,_=semantic_db
    with Session(engine) as session,session.begin():
        admin,catalog,receipts=populate(session)
        run=publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CFG,user=admin)
        source=catalog[0];key=construct_graph(source,role='admin').concepts[0].concept_id
        if change=='deleted':session.execute(text('UPDATE documents SET deleted_at=now() WHERE id=:id'),dict(id=uuid.UUID(source.document_id)))
        elif change=='reclassified':session.get(Document,uuid.UUID(source.document_id)).visibility='HR_ONLY'
        elif change=='inactive':session.get(Document,uuid.UUID(source.document_id)).active_version_id=None
        elif change=='chunk':session.get(DocumentChunk,uuid.UUID(source.chunks[0].chunk_id)).embedding=vector(0,1)
        elif change=='dedicated':receipts[key]=replace(receipts[key],vector=tuple(vector(0,1)))
        elif change=='provenance':receipts[key]=replace(receipts[key],provenance_hash='0'*64)
        elif change=='model':session.get(DocumentVersion,uuid.UUID(source.version_id)).embedding_model='different'
        elif change=='graph':session.get(DocumentVersion,uuid.UUID(source.version_id)).extracted_text='changed'
        elif change=='disabled':admin.is_active=False
        elif change=='role':admin.role.name='unknown'
        session.flush()
        assert inspect_semantic(session,run,source,catalog,receipts,user=admin,concept_key=key)==[]


@pytest.mark.parametrize('visibility',['COMPANY','HR_ONLY','PRIVATE'])
def test_dedicated_target_visibility_role_changes_and_revocation(semantic_db,visibility):
    engine,_=semantic_db
    with Session(engine) as session,session.begin():
        admin,catalog,receipts=populate(session)
        run=publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CandidateConfig(3,-1,3),user=admin)
        reader=User(name='HR',email='dedicated-hr@example.test',password_hash='synthetic',role=Role(name='hr'),is_verified=True);session.add(reader);session.flush()
        key=construct_graph(catalog[0],role='admin').concepts[0].concept_id
        # Reclassification invalidates old graph/provenance even when the new ACL permits it.
        session.get(Document,uuid.UUID(catalog[1].document_id)).visibility=visibility;session.flush()
        result=inspect_semantic(session,run,catalog[0],catalog,receipts,user=reader,concept_key=key)
        assert all(row[1]!='Secret' for row in result)
        if visibility!='COMPANY':assert all(row[1]!='Accessible' for row in result)
        reader.role=Role(name='employee');session.flush()
        assert all(row[1]!='Secret' for row in inspect_semantic(session,run,catalog[0],catalog,receipts,user=reader,concept_key=key))


def test_dedicated_missing_vectors_rollback_and_concurrent_publication(semantic_db):
    engine,_=semantic_db
    with Session(engine) as session,session.begin():
        admin,catalog,receipts=populate(session);uid=admin.id
        def fail(*args):raise RuntimeError('synthetic_failure')
        event.listen(SemanticCandidate,'before_insert',fail)
        try:
            with pytest.raises(RuntimeError):publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CFG,user=admin)
        finally:event.remove(SemanticCandidate,'before_insert',fail)
        assert session.scalar(select(func.count()).select_from(SemanticRun))==0
    def build(_):
        with Session(engine) as session,session.begin():return publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CFG,user=session.get(User,uid))
    with ThreadPoolExecutor(2) as pool:
        a,b=list(pool.map(build,range(2)))
    assert a==b
    with Session(engine) as session,session.begin():
        chunk_only={k:v for k,v in receipts.items() if not k.startswith('concepts/')}
        empty=publish_semantic(session,catalog,chunk_only,spec=DEDICATED,method='dedicated',config=CFG,user=session.get(User,uid))
        assert session.get(SemanticRun,empty).expected_vectors==0 and len(session.get(SemanticRun,empty).unavailable)==3


def test_current_hr_authorization_revocation_and_physical_target_chunk_deletion(semantic_db):
    engine,_=semantic_db
    with Session(engine) as session,session.begin():
        admin,catalog,receipts=populate(session)
        hr_source=add_doc(session,admin,'HR Evidence','# HR Evidence\n',809,'HR_ONLY')
        chunk=session.get(DocumentChunk,uuid.UUID(hr_source.chunks[0].chunk_id));chunk.embedding=vector(1,0);session.flush()
        receipts[str(chunk.id)]=make_embedding(hr_source,hr_source.chunks[0],vector(1,0),SPEC)
        for concept in construct_graph(hr_source,role='admin').concepts:
            receipts[concept.concept_id]=make_dedicated_embedding(prepare_concept(hr_source,concept,role='admin'),vector(1,0),DEDICATED)
        catalog=(*catalog,hr_source)
        rid=publish_semantic(session,catalog,receipts,spec=DEDICATED,method='dedicated',config=CandidateConfig(5,-1,5),user=admin)
        reader=User(name='HR reader',email='dedicated-role@example.test',password_hash='synthetic',role=Role(name='hr'),is_verified=True);session.add(reader);session.flush()
        key=construct_graph(catalog[0],role='admin').concepts[0].concept_id
        assert any(row[1]=='HR Evidence' for row in inspect_semantic(session,rid,catalog[0],catalog,receipts,user=reader,concept_key=key))
        reader.role=Role(name='employee');session.flush()
        before=inspect_semantic(session,rid,catalog[0],catalog,receipts,user=reader,concept_key=key)
        assert before and all(row[1] not in ('HR Evidence','Secret') for row in before)
        session.execute(text('DELETE FROM document_chunks WHERE document_version_id=:id'),dict(id=uuid.UUID(hr_source.version_id)))
        session.flush()
        assert inspect_semantic(session,rid,catalog[0],catalog,receipts,user=reader,concept_key=key)==before
