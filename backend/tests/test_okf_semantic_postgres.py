from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import importlib.util,uuid
from pathlib import Path
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select,func,event,update,text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.models import User,Role,Document,DocumentChunk,DocumentVersion
from app.models.okf_semantic import SemanticRun,SemanticVector,SemanticDependency,SemanticCandidate
from app.services.okf_semantic import EmbeddingSpec,CandidateConfig,make_embedding
from app.services.okf_semantic_store import publish_semantic,inspect_semantic,discover_pgvector
from app.services.okf_concepts import ConceptError,ChunkAnchor
from app.services.okf_graph import construct_graph
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import add_doc

SPEC=EmbeddingSpec('fixture','gemini-embedding-2','fixture-v1')
CFG=CandidateConfig(3,0.0,1)
def vector(a,b):return [a,b]+[0.0]*766
def migrate(c,direction):
    p=Path(__file__).resolve().parents[1]/'alembic/versions/f43c03de1901_semantic_candidates.py'
    spec=importlib.util.spec_from_file_location('semantic_revision',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with Operations.context(MigrationContext.configure(c)):getattr(m,direction)()
@pytest.fixture
def semantic_db(graph_db):
    engine,schema=graph_db
    with engine.begin() as c:migrate(c,'upgrade')
    return engine,schema
def setup(s):
    admin=User(name='Admin',email='semantic-admin@example.test',password_hash='synthetic',role=Role(name='admin'),is_verified=True);s.add(admin);s.flush()
    catalog=[];receipts={}
    for n,(title,visibility,values) in enumerate([('Origin','COMPANY',vector(1,0)),('Accessible','COMPANY',vector(.8,.6)),('Secret','PRIVATE',vector(1,0))],201):
        source=add_doc(s,admin,title,'# '+title+'\n',n,visibility)
        chunk=s.get(DocumentChunk,uuid.UUID(source.chunks[0].chunk_id));chunk.embedding=values;s.flush()
        catalog.append(source)
        receipts[str(chunk.id)]=make_embedding(source,source.chunks[0],values,SPEC)
    return admin,tuple(catalog),receipts

def test_permission_first_rank_does_not_postfilter_global_topk(semantic_db):
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s);rid=publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        assert publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)==rid
        reader=User(name='Reader',email='reader-semantic@example.test',password_hash='synthetic',role=Role(name='employee'),is_verified=True);s.add(reader);s.flush()
        key=construct_graph(cat[0],role='admin').concepts[0].concept_id
        assert inspect_semantic(s,rid,cat[0],cat,receipts,user=admin,concept_key=key)[0][1]=='Secret'
        rows=inspect_semantic(s,rid,cat[0],cat,receipts,user=reader,concept_key=key)
        assert rows[0][1]=='Accessible' and abs(rows[0][2]-.8)<1e-5 and rows[0][3]=='SEMANTICALLY_RELATED'
        s.execute(text('UPDATE documents SET deleted_at=now() WHERE id=:id'),{'id':uuid.UUID(cat[2].document_id)})
        assert inspect_semantic(s,rid,cat[0],cat,receipts,user=reader,concept_key=key)==rows

@pytest.mark.parametrize('change',['embedding','missing','inactive','deleted','classification','graph','model','disabled','role'])
def test_source_lifecycle_and_embedding_invalidation(semantic_db,change):
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s);rid=publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        key=construct_graph(cat[0],role='admin').concepts[0].concept_id
        if change=='embedding':s.get(DocumentChunk,uuid.UUID(cat[0].chunks[0].chunk_id)).embedding=vector(0,1)
        elif change=='missing':s.get(DocumentChunk,uuid.UUID(cat[0].chunks[0].chunk_id)).embedding=None
        elif change=='inactive':s.get(Document,uuid.UUID(cat[0].document_id)).active_version_id=None
        elif change=='deleted':s.execute(text('UPDATE documents SET deleted_at=now() WHERE id=:id'),{'id':uuid.UUID(cat[0].document_id)})
        elif change=='classification':s.get(Document,uuid.UUID(cat[0].document_id)).visibility='HR_ONLY'
        elif change=='graph':s.get(DocumentVersion,uuid.UUID(cat[0].version_id)).extracted_text='changed'
        elif change=='model':s.get(DocumentVersion,uuid.UUID(cat[0].version_id)).embedding_model='other'
        elif change=='disabled':admin.is_active=False
        elif change=='role':admin.role.name='unknown'
        s.flush();assert inspect_semantic(s,rid,cat[0],cat,receipts,user=admin,concept_key=key)==[]

def test_mutual_threshold_scope_stable_order_and_limits(semantic_db):
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s)
        rid=publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CandidateConfig(3,.9,2,True),user=admin)
        vectors=list(s.scalars(select(SemanticVector).where(SemanticVector.run_id==rid)))
        a=discover_pgvector(s,vectors,CandidateConfig(3,.9,2,True));assert a==discover_pgvector(s,vectors,CandidateConfig(3,.9,2,True))
        assert sum(map(len,a.values()))==2
        assert all(not x for x in discover_pgvector(s,vectors,CandidateConfig(3,-1,2,False,'same')).values())
        assert s.scalar(select(func.count()).select_from(SemanticCandidate).where(SemanticCandidate.run_id==rid))==1

def test_atomic_rollback_missing_reports_and_concurrent_rebuild(semantic_db):
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s);uid=admin.id
        def fail(mapper,c,target):raise RuntimeError('synthetic_insert_failure')
        event.listen(SemanticCandidate,'before_insert',fail)
        try:
            with pytest.raises(RuntimeError):publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        finally:event.remove(SemanticCandidate,'before_insert',fail)
        assert s.scalar(select(func.count()).select_from(SemanticRun))==0
    def build(_):
        with Session(engine) as s,s.begin():return publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=s.get(User,uid))
    with ThreadPoolExecutor(2) as pool:a,b=list(pool.map(build,range(2)))
    assert a==b
    with Session(engine) as s,s.begin():
        missing=publish_semantic(s,cat,{},spec=SPEC,method='single',config=CFG,user=s.get(User,uid))
        assert len(s.get(SemanticRun,missing).unavailable)==3
        assert s.scalar(select(func.count()).select_from(SemanticVector).where(SemanticVector.run_id==missing))==0

def test_candidate_constraints_and_migration_data_preservation(semantic_db):
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s);rid=publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(SemanticCandidate).values(status='verified'))
        s.execute(update(SemanticRun).where(SemanticRun.id==rid).values(status='retired'));s.execute(update(SemanticRun).where(SemanticRun.id==rid).values(status='staging'))
        c=s.scalar(select(SemanticCandidate))
        for vals in ({'score':2.0},{'source_id':c.target_id},{'target_id':uuid.uuid4()},{'relationship_type':'CAUSES'}):
            with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(SemanticCandidate).where(SemanticCandidate.id==c.id).values(**vals))
        dep=s.scalar(select(SemanticDependency))
        other=next(source for source in cat if source.version_id!=str(dep.version_id))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(SemanticDependency).where(SemanticDependency.id==dep.id).values(version_id=uuid.UUID(other.version_id)))
        s.execute(update(SemanticRun).where(SemanticRun.id==rid).values(expected_vectors=999))
        with pytest.raises(DBAPIError),s.begin_nested():s.execute(update(SemanticRun).where(SemanticRun.id==rid).values(status='published'))
    with engine.begin() as c:
        migrate(c,'downgrade');assert c.scalar(text('SELECT count(*) FROM okf_graph_builds'))==3
        migrate(c,'upgrade')

@pytest.mark.parametrize('change',['deleted','reclassified','embedding','revision'])
def test_target_invalidations_remove_only_affected_authorized_neighbours(semantic_db,change):
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s);rid=publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        reader=User(name='Reader',email='target-reader@example.test',password_hash='synthetic',role=Role(name='employee'),is_verified=True);s.add(reader);s.flush()
        key=construct_graph(cat[0],role='admin').concepts[0].concept_id
        assert inspect_semantic(s,rid,cat[0],cat,receipts,user=reader,concept_key=key)
        target=cat[1]
        if change=='deleted':s.execute(text('UPDATE documents SET deleted_at=now() WHERE id=:id'),{'id':uuid.UUID(target.document_id)})
        elif change=='reclassified':s.get(Document,uuid.UUID(target.document_id)).visibility='HR_ONLY'
        elif change=='embedding':s.get(DocumentChunk,uuid.UUID(target.chunks[0].chunk_id)).embedding=vector(0,1)
        elif change=='revision':receipts=dict(receipts);cid=target.chunks[0].chunk_id;receipts[cid]=replace(receipts[cid],spec=replace(SPEC,revision='new-revision'))
        s.flush();assert inspect_semantic(s,rid,cat[0],cat,receipts,user=reader,concept_key=key)==[]

def test_replaced_target_version_requires_explicit_candidate_rebuild(semantic_db):
    from app.services.okf_graph_store import persist_graph
    engine,_=semantic_db
    with Session(engine) as s,s.begin():
        admin,cat,receipts=setup(s);rid=publish_semantic(s,cat,receipts,spec=SPEC,method='mean',config=CFG,user=admin)
        old=cat[1];vid=uuid.uuid4();cid=uuid.uuid4()
        s.add(DocumentVersion(id=vid,document_id=uuid.UUID(old.document_id),version_number=2,content_hash=old.text_sha256,storage_key='synthetic/'+uuid.uuid4().hex,
            file_size=len(old.text),extraction_status='complete',embedding_status='complete',embedding_model=SPEC.model,embedding_dimensions=768,extracted_text=old.text));s.flush()
        s.get(Document,uuid.UUID(old.document_id)).active_version_id=vid
        s.add(DocumentChunk(id=cid,document_version_id=vid,ordinal=0,text=old.text,embedding=vector(.8,.6)));s.flush()
        new=replace(old,version_id=str(vid),chunks=(ChunkAnchor(str(cid),0,len(old.text),old.text_sha256),));persist_graph(s,new,user=admin)
        fresh=(cat[0],new,cat[2]);entries=dict(receipts);entries[str(cid)]=make_embedding(new,new.chunks[0],vector(.8,.6),SPEC)
        reader=User(name='Reader',email='version-reader@example.test',password_hash='synthetic',role=Role(name='employee'),is_verified=True);s.add(reader);s.flush()
        key=construct_graph(cat[0],role='admin').concepts[0].concept_id
        assert inspect_semantic(s,rid,cat[0],fresh,entries,user=reader,concept_key=key)==[]
        rebuilt=publish_semantic(s,fresh,entries,spec=SPEC,method='mean',config=CFG,user=admin)
        assert rebuilt!=rid and inspect_semantic(s,rebuilt,cat[0],fresh,entries,user=reader,concept_key=key)[0][1]=='Accessible'
