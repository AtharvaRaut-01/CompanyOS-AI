from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import importlib.util
from pathlib import Path
import uuid
import pytest
from sqlalchemy import select,func,update,event,text
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Document,DocumentVersion,DocumentChunk,User,Role
from app.models.okf_graph import GraphBuild,GraphConcept
from app.models.okf_reference import ReferenceBatch,ReferenceEdge,ReferenceIssue
from app.services.okf_graph_store import persist_graph
from app.services.okf_reference_store import publish_references,inspect_references
from app.services.okf_references import discover_references
from app.services.okf_concepts import ConceptError,text_digest,ChunkAnchor
from test_okf_graph_postgres import graph_db,seed
from test_okf_references import snapshot

def migrate(c,direction):
    path=Path(__file__).resolve().parents[1]/'alembic/versions/f43b02cd1901_explicit_references.py'
    spec=importlib.util.spec_from_file_location('reference_revision_test',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with Operations.context(MigrationContext.configure(c)):getattr(m,direction)()

@pytest.fixture
def reference_db(graph_db):
    engine,schema=graph_db
    # The existing fixture excludes every okf_* table, then migrates Phase 4.3A.
    with engine.begin() as c:
        migrate(c,'upgrade')
    return engine,schema

def add_doc(s,user,title,body,n,visibility='COMPANY'):
    source=snapshot(title,body,n,visibility)
    doc=Document(id=uuid.UUID(source.document_id),owner_id=user.id,title=title,original_filename='synthetic.txt',visibility=visibility)
    s.add(doc);s.flush()
    v=DocumentVersion(id=uuid.UUID(source.version_id),document_id=doc.id,version_number=1,content_hash=source.text_sha256,
        storage_key='synthetic/'+uuid.uuid4().hex,file_size=len(body),extraction_status='complete',embedding_status='complete',
        embedding_model='gemini-embedding-2',embedding_dimensions=768,extracted_text=body)
    s.add(v);s.flush();doc.active_version_id=v.id
    chunk=DocumentChunk(id=uuid.UUID(source.chunks[0].chunk_id),document_version_id=v.id,ordinal=0,text=body,embedding=[.1]*768)
    s.add(chunk);s.flush();persist_graph(s,source,user=user)
    return source

def setup(s,visibility='COMPANY',cycle=False):
    role=Role(name='admin');user=User(name='Admin',email='reference-admin@example.test',password_hash='synthetic',role=role,is_verified=True)
    s.add(user);s.flush()
    a=add_doc(s,user,'Operations Guide','# Operations Guide\nSee Payroll Policy.\nSee Payroll Policy.\n',101)
    b=add_doc(s,user,'Payroll Policy','# Payroll Policy\n'+('See Operations Guide.\n' if cycle else '')+'## 3 Approval\n',102,visibility)
    return user,a,b

def test_cross_document_persistence_idempotency_cycles_and_private_issues(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user,a,b=setup(s,cycle=True);cat=(a,b)
        bid=publish_references(s,a,cat,user=user)
        assert publish_references(s,a,cat,user=user)==bid
        publish_references(s,b,cat,user=user)
        assert s.scalar(select(func.count()).select_from(ReferenceEdge))==2
        assert s.scalar(select(func.count()).select_from(ReferenceIssue))==1
        key=discover_references(a,cat)[0].source_key
        assert [r[1] for r in inspect_references(s,a,cat,user=user,concept_key=key)]==['Payroll Policy']
        target=discover_references(a,cat)[0].target_key
        assert inspect_references(s,b,cat,user=user,concept_key=target,direction='incoming')[0][1]=='Operations Guide'

@pytest.mark.parametrize('visibility,role_name,allowed',[
    ('COMPANY','employee',True),('HR_ONLY','employee',False),('HR_ONLY','hr',True),('PRIVATE','hr',False),('PRIVATE','admin',True)])
def test_current_role_predicates(reference_db,visibility,role_name,allowed):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,a,b=setup(s,visibility);publish_references(s,a,(a,b),user=admin)
        role=admin.role if role_name=='admin' else Role(name=role_name)
        user=User(name='Reader',email='reader@example.test',password_hash='synthetic',role=role,is_verified=True);s.add(user);s.flush()
        key=discover_references(a,(a,b))[0].source_key
        assert bool(inspect_references(s,a,(a,b),user=user,concept_key=key))==allowed
        if role_name!='admin':
            with pytest.raises(ConceptError):publish_references(s,a,(a,b),user=user)

@pytest.mark.parametrize('change',['source_inactive','target_inactive','target_deleted','target_reclassified','source_text','target_text','chunk','revoked_role','disabled','embedding'])
def test_lifecycle_and_revocation(reference_db,change):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user,a,b=setup(s);publish_references(s,a,(a,b),user=user)
        key=discover_references(a,(a,b))[0].source_key
        if change=='source_inactive':s.get(Document,uuid.UUID(a.document_id)).active_version_id=None
        elif change=='target_inactive':s.get(Document,uuid.UUID(b.document_id)).active_version_id=None
        elif change=='target_deleted':s.execute(text('UPDATE documents SET deleted_at=now() WHERE id=:id'),{'id':uuid.UUID(b.document_id)})
        elif change=='target_reclassified':s.get(Document,uuid.UUID(b.document_id)).visibility='PRIVATE'
        elif change=='source_text':s.get(DocumentVersion,uuid.UUID(a.version_id)).extracted_text='changed'
        elif change=='target_text':s.get(DocumentVersion,uuid.UUID(b.version_id)).extracted_text='changed'
        elif change=='chunk':s.get(DocumentChunk,uuid.UUID(b.chunks[0].chunk_id)).text='changed'
        elif change=='revoked_role':s.get(Document,uuid.UUID(b.document_id)).visibility='HR_ONLY';user.role.name='employee'
        elif change=='disabled':user.is_active=False
        elif change=='embedding':s.get(DocumentVersion,uuid.UUID(b.version_id)).embedding_status='pending'
        s.flush();assert inspect_references(s,a,(a,b),user=user,concept_key=key)==[]

def test_incomplete_catalog_invalid_provenance_atomic_rollback(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user,a,b=setup(s)
        with pytest.raises(ConceptError):publish_references(s,a,(a,),user=user)
        altered=replace(a,text=a.text+'!',text_sha256=text_digest(a.text+'!'))
        with pytest.raises(ConceptError):publish_references(s,altered,(altered,b),user=user)
        def fail(mapper,conn,target):raise RuntimeError('synthetic_rollback')
        event.listen(ReferenceEdge,'before_insert',fail)
        try:
            with pytest.raises(RuntimeError):publish_references(s,a,(a,b),user=user)
        finally:event.remove(ReferenceEdge,'before_insert',fail)
        assert s.scalar(select(func.count()).select_from(ReferenceBatch))==0
        assert publish_references(s,a,(a,b),user=user)

def test_constraints_and_publication_guards(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user,a,b=setup(s);bid=publish_references(s,a,(a,b),user=user)
        edge=s.scalar(select(ReferenceEdge))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(ReferenceEdge).values(quote_hash='0'*64))
        s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(status='retired'))
        s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(status='staging'))
        for values in ({'target_build_id':edge.source_build_id},{'target_version_id':edge.source_version_id},{'reference_chunk_id':uuid.UUID(b.chunks[0].chunk_id)}):
            with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(ReferenceEdge).where(ReferenceEdge.id==edge.id).values(**values))
        with pytest.raises(DBAPIError),s.begin_nested():
            vals={c.name:getattr(edge,c.name) for c in ReferenceEdge.__table__.columns};vals['id']=uuid.uuid4();s.add(ReferenceEdge(**vals));s.flush()
        s.execute(update(ReferenceEdge).values(quote_hash='0'*64))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(status='published'))

def test_concurrent_opposite_discovery_and_migration_roundtrip(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():user,a,b=setup(s,cycle=True);uid=user.id
    def build(source):
        with Session(engine) as s,s.begin():return publish_references(s,source,(a,b),user=s.get(User,uid))
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(build,(a,b,a)))
    assert results[0]==results[2]
    with engine.begin() as c:
        migrate(c,'downgrade');assert c.scalar(text('SELECT count(*) FROM okf_graph_builds'))==2
        migrate(c,'upgrade');assert c.scalar(text('SELECT count(*) FROM okf_reference_batches'))==0

def test_private_catalog_addition_does_not_leak_through_visible_results(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,a,b=setup(s);publish_references(s,a,(a,b),user=admin)
        user=User(name='Reader',email='employee@example.test',password_hash='synthetic',role=Role(name='employee'),is_verified=True);s.add(user);s.flush()
        key=discover_references(a,(a,b))[0].source_key
        before=inspect_references(s,a,(a,b),user=user,concept_key=key)
        secret=add_doc(s,admin,'Payroll Policy','# Payroll Policy\n',103,'PRIVATE')
        assert inspect_references(s,a,(a,b,secret),user=user,concept_key=key)==before

@pytest.mark.parametrize('which',['source','target'])
def test_real_version_replacement_never_silently_rebinds(reference_db,which):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user,a,b=setup(s);oldbid=publish_references(s,a,(a,b),user=user)
        edge=s.scalar(select(ReferenceEdge));old_source,old_target=edge.source_id,edge.target_id
        old=a if which=='source' else b
        vid=uuid.uuid4();chunkid=uuid.uuid4()
        v=DocumentVersion(id=vid,document_id=uuid.UUID(old.document_id),version_number=2,content_hash=old.text_sha256,
            storage_key='synthetic/'+uuid.uuid4().hex,file_size=len(old.text),extraction_status='complete',embedding_status='complete',
            embedding_model='gemini-embedding-2',embedding_dimensions=768,extracted_text=old.text)
        s.add(v);s.flush()
        s.get(Document,uuid.UUID(old.document_id)).active_version_id=vid
        s.add(DocumentChunk(id=chunkid,document_version_id=vid,ordinal=0,text=old.text,embedding=[.1]*768));s.flush()
        new=replace(old,version_id=str(vid),chunks=(ChunkAnchor(str(chunkid),0,len(old.text),old.text_sha256),))
        persist_graph(s,new,user=user)
        na,nb=(new,b) if which=='source' else (a,new)
        key=discover_references(na,(na,nb))[0].source_key
        assert inspect_references(s,na,(na,nb),user=user,concept_key=key)==[]
        assert (edge.source_id,edge.target_id)==(old_source,old_target)
        newbid=publish_references(s,na,(na,nb),user=user)
        assert newbid!=oldbid
        assert inspect_references(s,na,(na,nb),user=user,concept_key=key)

def test_unresolved_retry_when_new_target_is_indexed(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user=User(name='Admin',email='retry@example.test',password_hash='synthetic',role=Role(name='admin'),is_verified=True);s.add(user);s.flush()
        a=add_doc(s,user,'Operations Guide','# Operations Guide\nSee Payroll Policy.\n',101)
        first=publish_references(s,a,(a,),user=user)
        assert s.scalar(select(func.count()).select_from(ReferenceEdge))==0
        assert s.scalar(select(ReferenceIssue.reason))=='missing_document'
        b=add_doc(s,user,'Payroll Policy','# Payroll Policy\n',102)
        second=publish_references(s,a,(a,b),user=user)
        assert second!=first and s.get(ReferenceBatch,first).status=='retired'
        assert s.scalar(select(func.count()).select_from(ReferenceEdge))==1

def test_pending_reference_batch_and_source_chunk_removal_are_ineligible(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        user,a,b=setup(s);bid=publish_references(s,a,(a,b),user=user)
        key=discover_references(a,(a,b))[0].source_key
        s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(status='retired'))
        s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(status='staging'))
        s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(expected_edges=999))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(status='published'))
        assert inspect_references(s,a,(a,b),user=user,concept_key=key)==[]

        s.execute(update(ReferenceBatch).where(ReferenceBatch.id==bid).values(expected_edges=1,status='published'))
        s.delete(s.get(DocumentChunk,uuid.UUID(a.chunks[0].chunk_id)));s.flush()
        assert inspect_references(s,a,(a,b),user=user,concept_key=key)==[]

@pytest.mark.parametrize('visibility',['HR_ONLY','PRIVATE'])
def test_incoming_does_not_expose_restricted_source(reference_db,visibility):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,a,b=setup(s)
        doc=s.get(Document,uuid.UUID(a.document_id));doc.visibility=visibility;s.flush()
        a=replace(a,visibility=visibility);persist_graph(s,a,user=admin)
        publish_references(s,a,(a,b),user=admin)
        reader=User(name='Reader',email='incoming@example.test',password_hash='synthetic',role=Role(name='employee'),is_verified=True);s.add(reader);s.flush()
        result=discover_references(a,(a,b))[0]
        assert inspect_references(s,b,(a,b),user=reader,concept_key=result.target_key,direction='incoming')==[]
