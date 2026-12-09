"""Real migration/constraints/lifecycle tests in disposable PostgreSQL schemas only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import importlib.util
import os
from pathlib import Path
import uuid
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import MetaData, create_engine, event, select, text, update, func
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Document,DocumentVersion,DocumentChunk,User,Role
from app.models.okf_graph import GraphBuild,GraphConcept,GraphSource,GraphEdge
from app.services.okf_concepts import SourceSnapshot,ChunkAnchor,ConceptError,text_digest
from app.services.okf_graph import construct_graph
from app.services.okf_graph_store import persist_graph,inspect_adjacency,record_failed_build
from postgres_test_config import validate_postgres_test_url

REV=Path(__file__).resolve().parents[1]/'alembic/versions/f43a019dc901_okf_graph_infrastructure.py'

def revision(connection, direction):
    spec=importlib.util.spec_from_file_location('okf_migration_test',REV)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(m,direction)()

@pytest.fixture
def graph_db():
    raw=os.getenv('DOCUMENT_RETRIEVAL_TEST_DATABASE_URL')
    if not raw:pytest.skip('Dedicated PostgreSQL test URL required')
    url=validate_postgres_test_url(raw)
    schema='okf_graph_test_'+uuid.uuid4().hex
    engine=create_engine(url)
    @event.listens_for(engine,'connect')
    def set_path(dbapi, record):
        with dbapi.cursor() as cursor:cursor.execute(f'SET search_path TO "{schema}", public')
        dbapi.commit()
    try:
        with engine.begin() as c:
            c.execute(text(f'CREATE SCHEMA "{schema}"'))
            old=MetaData()
            for table in Base.metadata.tables.values():
                if not table.name.startswith('okf_'):table.to_metadata(old)
            chunks=old.tables['document_chunks']
            for constraint in list(chunks.constraints):
                if constraint.name=='uq_document_chunks_version_id':chunks.constraints.remove(constraint)
            old.create_all(c.execution_options(schema_translate_map={None:schema}))
            assert c.scalar(text('SELECT current_schema()'))==schema
            assert c.scalar(text('SELECT count(*) FROM roles'))==0
            revision(c,'upgrade')
        yield engine,schema
    finally:
        engine.dispose()
        with engine.begin() as c:c.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()

def seed(session, content='# Policy\n## Annual Leave\nAPI\n### Approval\n## Unpaid Leave\n', visibility='COMPANY'):
    role=Role(name='admin');user=User(name='Graph test',email=uuid.uuid4().hex+'@example.test',password_hash='synthetic',role=role,is_verified=True)
    session.add(user);session.flush()
    doc=Document(owner_id=user.id,title='Policy',original_filename='synthetic.txt',visibility=visibility)
    session.add(doc);session.flush()
    v=DocumentVersion(document_id=doc.id,version_number=1,content_hash=text_digest(content),storage_key='synthetic/'+uuid.uuid4().hex,
        file_size=len(content),extraction_status='complete',embedding_status='complete',embedding_model='gemini-embedding-2',embedding_dimensions=768,extracted_text=content)
    session.add(v);session.flush();doc.active_version_id=v.id
    chunk=DocumentChunk(document_version_id=v.id,ordinal=0,text=content,embedding=[.1]*768)
    session.add(chunk);session.flush()
    source=SourceSnapshot(str(doc.id),str(v.id),doc.title,visibility,content,text_digest(content),
        (ChunkAnchor(str(chunk.id),0,len(content),text_digest(content)),))
    return user,doc,v,chunk,source

def test_persist_provenance_adjacency_idempotence_and_indexes(graph_db):
    engine,schema=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);g=construct_graph(source,role='admin')
        bid=persist_graph(s,source,user=user)
        assert persist_graph(s,source,user=user)==bid
        assert s.scalar(select(func.count()).select_from(GraphConcept))==5
        assert s.scalar(select(func.count()).select_from(GraphSource))==5
        assert s.scalar(select(func.count()).select_from(GraphEdge))==3
        root=next(c for c in g.concepts if c.label=='Policy')
        child=next(c for c in g.concepts if c.label=='Annual Leave')
        assert {r[1] for r in inspect_adjacency(s,source,user=user,concept_key=root.concept_id)}=={'Annual Leave','Unpaid Leave'}
        assert [r[1] for r in inspect_adjacency(s,source,user=user,concept_key=child.concept_id,direction='incoming')]==['Policy']
        with pytest.raises(ConceptError):inspect_adjacency(s,source,user=user,concept_key=root.concept_id,relationship_type='SIMILAR')
        names=set(s.scalars(text('SELECT indexname FROM pg_indexes WHERE schemaname=:schema'),{'schema':schema}))
        assert {'ix_okf_edges_outgoing','ix_okf_edges_incoming','ix_okf_concepts_version','ix_okf_sources_chunk','uq_okf_published_version'}<=names

@pytest.mark.parametrize('kind',['duplicate_node','duplicate_edge','bad_endpoint','self_loop','cross_version','bad_chunk','build_scope'])
def test_database_integrity_constraints(graph_db,kind):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);bid=persist_graph(s,source,user=user)
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='retired'))
        # Mutations into a staging copy exercise FKs/unique/checks, not the publication guard.
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='staging'))
        node=s.scalar(select(GraphConcept));edge=s.scalar(select(GraphEdge));mapping=s.scalar(select(GraphSource))
        with pytest.raises(DBAPIError),s.begin_nested():
            if kind=='duplicate_node':
                s.add(GraphConcept(id=uuid.uuid4(),build_id=bid,document_version_id=v.id,concept_key=node.concept_key,title='x',concept_type='Section'))
            elif kind=='duplicate_edge':
                vals={c.name:getattr(edge,c.name) for c in GraphEdge.__table__.columns};vals['id']=uuid.uuid4();s.add(GraphEdge(**vals))
            elif kind in ('bad_endpoint','self_loop','build_scope'):
                s.execute(update(GraphEdge).where(GraphEdge.id==edge.id).values(**({'source_id':uuid.uuid4()} if kind=='bad_endpoint' else {'target_id':edge.source_id} if kind=='self_loop' else {'build_id':uuid.uuid4()})))
            else:
                s.execute(update(GraphSource).where(GraphSource.id==mapping.id).values(**({'chunk_id':uuid.uuid4()} if kind=='bad_chunk' else {'document_version_id':uuid.uuid4()})))
            s.flush()

def test_publication_completeness_immutability_and_invalid_provenance(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);bid=persist_graph(s,source,user=user)
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(GraphConcept).values(title='tampered'))
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='retired'))
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='staging'))
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(expected_nodes=999))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='published'))
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(expected_nodes=5))
        s.execute(update(GraphSource).values(quote_hash='0'*64))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='published'))

@pytest.mark.parametrize('change',['deleted','reclassified','inactive','extraction','embedding','chunk','text','unverified','disabled_user','restricted'])
def test_current_lifecycle_and_authorization_hide_graph(graph_db,change):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);bid=persist_graph(s,source,user=user)
        key=next(c.concept_id for c in construct_graph(source,role='admin').concepts if c.label=='Policy')
        if change=='deleted':s.execute(text('UPDATE documents SET deleted_at=now() WHERE id=:id'),{'id':doc.id})
        elif change=='reclassified':doc.visibility='PRIVATE'
        elif change=='inactive':doc.active_version_id=None
        elif change=='extraction':v.extraction_status='failed'
        elif change=='embedding':v.embedding_status='pending'
        elif change=='chunk':chunk.text='different'
        elif change=='text':v.extracted_text='different'
        elif change=='unverified':user.is_verified=False
        elif change=='disabled_user':user.is_active=False
        elif change=='restricted':doc.visibility='HR_ONLY';user.role.name='employee'
        s.flush()
        assert inspect_adjacency(s,source,user=user,concept_key=key)==[]

def test_rollback_failure_recovery_and_rebuild_replacement(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s)
        with pytest.raises(ConceptError):persist_graph(s,replace(source,chunks=()),user=user)
        assert s.scalar(select(func.count()).select_from(GraphBuild))==0
        failure=record_failed_build(s,source,user=user)
        assert s.get(GraphBuild,failure).status=='failed'
        old=persist_graph(s,source,user=user)
        changed=source.text+'\n## Special Leave\n'
        v.extracted_text=changed;chunk.text=changed;s.flush()
        source2=replace(source,text=changed,text_sha256=text_digest(changed),chunks=(ChunkAnchor(str(chunk.id),0,len(changed),text_digest(changed)),))
        new=persist_graph(s,source2,user=user)
        assert new!=old and s.get(GraphBuild,old).status=='retired'
        assert s.get(GraphBuild,new).status=='published'
        s.delete(chunk);s.flush()
        assert s.get(GraphBuild,new).status=='retired' or s.scalar(select(GraphBuild.status).where(GraphBuild.id==new))=='retired'

def test_concurrent_builds_serialize_and_outer_rollback(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);uid=user.id
    def build():
        with Session(engine) as s,s.begin():return persist_graph(s,source,user=s.get(User,uid))
    with ThreadPoolExecutor(2) as pool:
        a,b=list(pool.map(lambda _:build(),range(2)))
    assert a==b
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(GraphBuild))==1
        s.execute(update(GraphBuild).where(GraphBuild.id==a).values(status='retired'));s.rollback()
        assert s.get(GraphBuild,a).status=='published'

def test_migration_roundtrip_preserves_original_data(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);persist_graph(s,source,user=user)
    with engine.begin() as c:
        revision(c,'downgrade')
        assert c.scalar(text('SELECT count(*) FROM document_chunks'))==1
        revision(c,'upgrade')
        assert c.scalar(text('SELECT count(*) FROM okf_graph_builds'))==0

def test_valid_other_version_chunk_and_forged_graph_rejected(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s)
        other=DocumentVersion(document_id=doc.id,version_number=2,content_hash=source.text_sha256,
            storage_key='synthetic/'+uuid.uuid4().hex,file_size=1)
        s.add(other);s.flush()
        other_chunk=DocumentChunk(document_version_id=other.id,ordinal=0,text=source.text)
        s.add(other_chunk);s.flush()
        wrong=replace(source,chunks=(ChunkAnchor(str(other_chunk.id),0,len(source.text),source.text_sha256),))
        with pytest.raises(ConceptError):persist_graph(s,wrong,user=user)
        graph=construct_graph(source,role='admin')
        with pytest.raises(ConceptError):persist_graph(s,source,user=user,graph=replace(graph,edges=()))
        bid=persist_graph(s,source,user=user)
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='retired'))
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='staging'))
        mapping=s.scalar(select(GraphSource))
        with pytest.raises(DBAPIError),s.begin_nested():
            s.execute(update(GraphSource).where(GraphSource.id==mapping.id).values(chunk_id=other_chunk.id))

def test_mid_write_failure_rolls_back_every_row(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s)
        def break_write(mapper, connection, target):raise RuntimeError('synthetic_storage_failure')
        event.listen(GraphEdge,'before_insert',break_write)
        try:
            with pytest.raises(RuntimeError,match='synthetic_storage_failure'):persist_graph(s,source,user=user)
        finally:event.remove(GraphEdge,'before_insert',break_write)
        assert all(s.scalar(select(func.count()).select_from(model))==0 for model in (GraphBuild,GraphConcept,GraphSource,GraphEdge))
        assert persist_graph(s,source,user=user)

def test_uncommitted_publication_not_visible_to_other_session(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);uid=user.id
    with Session(engine) as writer:
        bid=persist_graph(writer,source,user=writer.get(User,uid))
        with Session(engine) as reader:
            assert reader.scalar(select(func.count()).select_from(GraphBuild).where(GraphBuild.status=='published'))==0
        writer.commit()
    with Session(engine) as reader:
        assert reader.get(GraphBuild,bid).status=='published'

def test_incomplete_build_invisible_and_structural_order_enforced(graph_db):
    engine,_=graph_db
    with Session(engine) as s,s.begin():
        user,doc,v,chunk,source=seed(s);bid=persist_graph(s,source,user=user)
        root=next(c.concept_id for c in construct_graph(source,role='admin').concepts if c.label=='Policy')
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='retired'))
        assert inspect_adjacency(s,source,user=user,concept_key=root)==[]
        s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='staging'))
        assert inspect_adjacency(s,source,user=user,concept_key=root)==[]
        s.execute(update(GraphEdge).values(relationship_type='SIMILAR'))
        with pytest.raises(DBAPIError),s.begin_nested():
            s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='published'))
        s.execute(update(GraphEdge).values(relationship_type='CONTAINS'))
        edge=s.scalar(select(GraphEdge))
        vals=dict(source_id=edge.target_id,target_id=edge.source_id,
                  source_evidence_id=edge.target_evidence_id,target_evidence_id=edge.source_evidence_id)
        s.execute(update(GraphEdge).where(GraphEdge.id==edge.id).values(**vals))
        with pytest.raises(DBAPIError),s.begin_nested():
            s.execute(update(GraphBuild).where(GraphBuild.id==bid).values(status='published'))
