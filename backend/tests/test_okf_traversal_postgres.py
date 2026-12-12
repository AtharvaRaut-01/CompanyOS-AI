"""Hand-authored synthetic paths/evidence, pending independent human review."""
from dataclasses import replace
import uuid
import pytest
from sqlalchemy import select,text,event
from sqlalchemy.orm import Session
from app.models import Document,DocumentVersion,DocumentChunk,User,Role
from app.models.okf_graph import GraphBuild,GraphSource,GraphEdge
from app.models.okf_reference import ReferenceBatch
from app.services.okf_concepts import SourceSnapshot,ChunkAnchor,text_digest
from app.services.okf_graph_store import persist_graph
from app.services.okf_reference_store import publish_references
from app.services.okf_traversal import expand_graph,revalidate_expansion,TraversalConfig
from app.services.reciprocal_rank_fusion import reciprocal_rank_fusion
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db


def document(s,admin,title,body,n,visibility='COMPANY'):
    did,vid=uuid.UUID(int=n),uuid.UUID(int=n+10000)
    d=Document(id=did,owner_id=admin.id,title=title,original_filename='synthetic.txt',visibility=visibility)
    s.add(d);s.flush()
    v=DocumentVersion(id=vid,document_id=did,version_number=1,content_hash=text_digest(body),
        storage_key='synthetic/'+str(n),file_size=len(body),extracted_text=body,
        extraction_status='complete',embedding_status='complete',embedding_model='gemini-embedding-2',embedding_dimensions=768)
    s.add(v);s.flush();d.active_version_id=vid
    anchors=[];offset=0
    for i,line in enumerate(body.splitlines(keepends=True)):
        cid=uuid.uuid5(did,'chunk:'+str(i))
        s.add(DocumentChunk(id=cid,document_version_id=vid,ordinal=i,text=line,embedding=[.1]*768))
        anchors.append(ChunkAnchor(str(cid),offset,offset+len(line),text_digest(line)));offset+=len(line)
    s.flush()
    source=SourceSnapshot(str(did),str(vid),title,visibility,body,text_digest(body),tuple(anchors))
    persist_graph(s,source,user=admin)
    return source


def fixture(s,visibility='COMPANY',hub=0):
    admin=User(name='Admin',email='traversal-admin@example.test',password_hash='synthetic',role=Role(name='admin'),is_verified=True)
    s.add(admin);s.flush()
    a=document(s,admin,'Alpha Guide','# Alpha Guide\nSee Beta Policy.\n## First Rule\nFirst local text.\n## Second Rule\nSecond local text.\n',301)
    b=document(s,admin,'Beta Policy','# Beta Policy\nSee Gamma Guide.\n## Beta Detail\nBeta local text.\n',302,visibility)
    c=document(s,admin,'Gamma Guide','# Gamma Guide\nSee Alpha Guide.\n',303)
    cat=[a,b,c]
    for i in range(hub):cat.append(document(s,admin,'Distractor '+str(i),'# Distractor '+str(i)+'\n',400+i,'PRIVATE'))
    for src in cat:publish_references(s,src,tuple(cat),user=admin)
    s.flush()
    return admin,tuple(cat)


def reader(s,role):
    u=User(name='Reader',email='traversal-reader@example.test',password_hash='synthetic',role=Role(name=role),is_verified=True)
    s.add(u);s.flush();return u


def run(s,u,cat,**kw):
    s.flush()
    return expand_graph(s,user=u,originals=(cat[0].chunks[0].chunk_id,),catalog=cat,
                        config=replace(TraversalConfig(),**kw))


def titles(result):return [x.evidence.passages[0].source.document_title for x in result.evidence]


def test_contains_outgoing_incoming_original_passages_and_rrf(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        result=run(s,u,cat,references='none')
        assert result.state=='complete' and len(result.evidence)==2
        assert {x.evidence.text for x in result.evidence}=={'## First Rule\n','## Second Rule\n'}
        assert all(p.relationships==('CONTAINS',) for p in result.paths)
        assert all(x.evidence.score is None for x in result.evidence)
        assert reciprocal_rank_fusion([result.fusion_candidates()]).evidence
        original=tuple(x.evidence for x in result.evidence)
        reverse=expand_graph(s,user=u,originals=[cat[0].chunks[2].chunk_id],catalog=cat,
            config=TraversalConfig(contains='incoming',references='none'))
        assert reverse.evidence[0].evidence.text=='# Alpha Guide\n'
        assert tuple(x.evidence for x in result.evidence)==original


def test_references_one_two_hops_cycles_and_duplicate_originals(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        one=run(s,u,cat,contains='none')
        two=run(s,u,cat,contains='none',depth=2)
        assert titles(one)==['Beta Policy']
        assert titles(two)==['Beta Policy','Gamma Guide']
        assert [len(p.relationships) for p in two.paths]==[1,2]
        assert len({x.evidence.evidence_id for x in two.evidence})==2
        repeat=expand_graph(s,user=u,originals=[cat[0].chunks[0].chunk_id]*3,catalog=cat,config=TraversalConfig(contains='none',depth=2))
        assert repeat.evidence==two.evidence
        incoming=run(s,u,cat,contains='none',references='incoming')
        assert titles(incoming)==['Gamma Guide']
        assert all(len(p.dependency_chunk_ids)>=3 for p in two.paths)


@pytest.mark.parametrize('visibility,role,expected',[
    ('COMPANY','employee',['Beta Policy','Gamma Guide']),('HR_ONLY','employee',[]),
    ('HR_ONLY','hr',['Beta Policy','Gamma Guide']),('PRIVATE','hr',[]),
    ('PRIVATE','admin',['Beta Policy','Gamma Guide'])])
def test_real_role_rules_and_restricted_intermediate(reference_db,visibility,role,expected):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s,visibility);u=admin if role=='admin' else reader(s,role)
        result=run(s,u,cat,contains='none',depth=2)
        assert titles(result)==expected
        assert 'private' not in repr(result).casefold()


@pytest.mark.parametrize('change',['deleted','inactive','embedding','text','classification','graph','chunk','role','disabled','provenance'])
def test_lifecycle_fail_closed_and_revalidation(reference_db,change):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s);u=reader(s,'employee');baseline=run(s,u,cat,contains='none',depth=2)
        assert titles(baseline)==['Beta Policy','Gamma Guide']
        target=s.get(Document,uuid.UUID(cat[1].document_id));v=s.get(DocumentVersion,uuid.UUID(cat[1].version_id))
        if change=='deleted':target.deleted_at=s.scalar(select(__import__('sqlalchemy').func.now()))
        elif change=='inactive':target.active_version_id=None
        elif change=='embedding':v.embedding_status='pending'
        elif change=='text':v.extracted_text='Changed'
        elif change=='classification':target.visibility='PRIVATE'
        elif change=='graph':s.scalar(select(GraphBuild).where(GraphBuild.document_version_id==v.id)).status='retired'
        elif change=='chunk':s.get(DocumentChunk,uuid.UUID(cat[1].chunks[0].chunk_id)).text='Changed'
        elif change=='role':u.role.name='unknown'
        elif change=='disabled':u.is_active=False
        elif change=='provenance':
            s.scalar(select(GraphBuild).where(GraphBuild.document_version_id==v.id)).status='retired';s.flush()
            s.execute(text('DELETE FROM okf_concept_sources WHERE document_version_id=:v'),{'v':v.id})
        s.flush()
        now=revalidate_expansion(s,user=u,originals=[cat[0].chunks[0].chunk_id],catalog=cat,config=TraversalConfig(contains='none',depth=2))
        assert now.evidence==() and now.paths==()


def test_private_distractor_noninterference_and_permission_first_neighbours(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s);u=reader(s,'employee')
        before=run(s,u,cat,neighbours=1,contains='none',depth=2)
        hidden=document(s,admin,'Hidden Guide','# Hidden Guide\n',390,'PRIVATE');s.flush()
        after=run(s,u,cat+(hidden,),neighbours=1,contains='none',depth=2)
        assert before.evidence==after.evidence and before.paths==after.paths
        assert before.diagnostics['queries']==after.diagnostics['queries']
        assert before.diagnostics['examined_edges']==after.diagnostics['examined_edges']


@pytest.mark.parametrize('budget', ['max_queries','max_provenance','max_concepts','max_documents'])
def test_materialization_budgets_fail_safely(reference_db,budget):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s);result=run(s,u,cat,**{budget:1})
        assert result.state=='budget_exhausted' and not result.evidence
        assert s.scalar(select(__import__('sqlalchemy').func.count()).select_from(Document))==3


def test_node_edge_and_neighbour_limits(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        limited=run(s,u,cat,max_nodes=1,depth=2)
        assert len(limited.paths)<=1 and limited.state=='limited'
        edge=run(s,u,cat,max_edges=1,depth=2)
        assert edge.diagnostics['examined_edges']==1 and edge.state=='limited'
        neighbours=run(s,u,cat,neighbours=1,references='none')
        assert len(neighbours.paths)==1


def test_missing_tables_and_expired_time_do_not_break_transaction(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        ticks=iter(range(100))
        expired=expand_graph(s,user=u,originals=[cat[0].chunks[0].chunk_id],catalog=cat,clock=lambda:next(ticks))
        assert expired.state=='budget_exhausted' and not expired.evidence
        assert s.scalar(text('SELECT 1'))==1
        s.execute(text('ALTER TABLE okf_graph_builds RENAME TO missing_graph_builds'))
        missing=run(s,u,cat)
        assert missing.state=='unavailable' and not missing.evidence
        assert s.scalar(text('SELECT 1'))==1


def test_unauthorized_unmapped_stale_seeds_and_empty_graph(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s,'PRIVATE');u=reader(s,'employee')
        assert expand_graph(s,user=u,originals=[cat[1].chunks[0].chunk_id],catalog=cat).state=='empty'
        assert expand_graph(s,user=u,originals=[str(uuid.uuid4())],catalog=cat).state=='empty'
        result=run(s,u,cat,references='none')
        source=result.evidence[0].evidence.passages[0].source
        assert not expand_graph(s,user=u,originals=[replace(source,document_title='Stale')],catalog=cat).evidence
        assert run(s,u,cat,contains='none').evidence==()


def test_hidden_reference_candidates_do_not_consume_limits_or_change_paths(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s)
        public=document(s,admin,'Public Root','# Public Root\nSee Hidden Guide.\nSee Beta Policy.\n',700)
        cat=(public,)+cat
        publish_references(s,public,cat,user=admin);u=reader(s,'employee');s.flush()
        before=run(s,u,cat,contains='none',neighbours=1)
        hidden=document(s,admin,'Hidden Guide','# Hidden Guide\n',701,'PRIVATE')
        cat=cat+(hidden,);publish_references(s,public,cat,user=admin);s.flush()
        after=run(s,u,cat,contains='none',neighbours=1)
        assert titles(before)==titles(after)==['Beta Policy']
        assert before.evidence==after.evidence and before.paths==after.paths
        assert before.diagnostics['examined_edges']==after.diagnostics['examined_edges']


def test_shared_target_ties_ignore_hidden_catalog_publication_ids(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s)
        # One original chunk supports several section seeds, each referencing
        # the same target. Authored text is public in both comparison worlds.
        from test_okf_reference_postgres import add_doc
        source=add_doc(s,admin,'Shared Origins',
            '# Shared Origins\nSee Beta Policy.\n## One Origin\nSee Beta Policy.\n## Two Origin\nSee Beta Policy.\n',899)
        cat=(source,)+cat;publish_references(s,source,cat,user=admin);u=reader(s,'employee');s.flush()
        before=run(s,u,cat,contains='none')
        assert titles(before)==['Beta Policy']
        # Repeat with independently changed catalog/batch IDs. Ranking and the
        # retained path must depend only on the authorized endpoint identities.
        for n in range(4):
            hidden=document(s,admin,'Private Filler '+str(n),'# Private Filler '+str(n)+'\n',910+n,'PRIVATE')
            cat=cat+(hidden,);publish_references(s,source,cat,user=admin);s.flush()
            after=run(s,u,cat,contains='none')
            assert after.paths==before.paths and after.evidence==before.evidence


def test_high_degree_bounded_frontier_and_evidence(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        hub=document(s,u,'Wide Guide','# Wide Guide\n'+''.join('## Rule '+str(i)+'\n' for i in range(80)),800)
        cat=(hub,)+cat
        result=run(s,u,cat,contains='outgoing',references='none',neighbours=10,max_frontier=7,max_chunks=3)
        assert result.state=='limited' and len(result.paths)==7 and len(result.evidence)==3
        assert result.diagnostics['examined_edges']==80
        assert max(result.diagnostics['frontier_sizes'])<=7
        assert result.diagnostics['queries']<=30


def test_multiple_seeds_converge_and_seed_cap(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        second=document(s,u,'Other Root','# Other Root\nSee Beta Policy.\n',850)
        cat=cat+(second,);publish_references(s,second,cat,user=u);s.flush()
        originals=[cat[0].chunks[0].chunk_id,second.chunks[0].chunk_id]
        result=expand_graph(s,user=u,originals=originals,catalog=cat,config=TraversalConfig(contains='none'))
        assert titles(result)==['Beta Policy'] and result.paths[0].seed_rank==1
        capped=expand_graph(s,user=u,originals=originals,catalog=cat,config=TraversalConfig(contains='none',max_seeds=1))
        assert capped.diagnostics['seeds']==1


def test_source_seed_revocation_and_pending_session_fallback(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        admin,cat=fixture(s);u=reader(s,'employee')
        s.get(Document,uuid.UUID(cat[0].document_id)).visibility='PRIVATE'
        assert expand_graph(s,user=u,originals=[cat[0].chunks[0].chunk_id],catalog=cat).state=='unavailable'
        s.flush()
        assert run(s,u,cat).state=='empty'


@pytest.mark.parametrize('writer',['classification','graph_rebuild'])
def test_concurrent_reclassification_waits_for_caller_transaction(reference_db,writer):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.exc import DBAPIError
    engine,_=reference_db
    with Session(engine) as s,s.begin():admin,cat=fixture(s);uid=admin.id
    with Session(engine) as s,s.begin():
        u=s.get(User,uid);result=run(s,u,cat,contains='none');assert titles(result)==['Beta Policy']
        def reclassify():
            with Session(engine) as other,other.begin():
                other.execute(text("SET LOCAL lock_timeout='100ms'"))
                with pytest.raises(DBAPIError):
                    if writer=='classification':
                        other.execute(text("UPDATE documents SET visibility='PRIVATE' WHERE id=:id"),{'id':uuid.UUID(cat[1].document_id)})
                    else:
                        # Atomic publication must retire the currently published
                        # build; its shared lock lasts through the caller transaction.
                        other.execute(text("UPDATE okf_graph_builds SET status='retired' WHERE document_version_id=:id"),{'id':uuid.UUID(cat[1].version_id)})
                other.rollback()
            return True
        with ThreadPoolExecutor(1) as pool:assert pool.submit(reclassify).result(timeout=5)


def test_required_reference_chunk_and_incomplete_batch(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        batch=s.scalar(select(ReferenceBatch).where(ReferenceBatch.source_build_id==s.scalar(
            select(GraphBuild.id).where(GraphBuild.document_version_id==uuid.UUID(cat[0].version_id)))))
        batch.status='retired';s.flush()
        assert run(s,u,cat,contains='none').evidence==()
        s.get(DocumentChunk,uuid.UUID(cat[0].chunks[1].chunk_id)).embedding=None;s.flush()
        assert run(s,u,cat).evidence==()


def test_actual_database_timeout_and_unexpected_failure_are_safe(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        for kind in ('timeout','unexpected'):
            triggered=[]
            def fail(conn,cursor,statement,parameters,context,many):
                if 'FROM okf_graph_builds' in statement and not triggered:
                    triggered.append(True)
                    if kind=='timeout':cursor.execute('SELECT pg_sleep(0.2)')
                    else:raise RuntimeError('SECRET_PRIVATE_DIAGNOSTIC')
            event.listen(engine,'before_cursor_execute',fail)
            try:result=run(s,u,cat,timeout_ms=100)
            finally:event.remove(engine,'before_cursor_execute',fail)
            assert triggered and result.state==('timeout' if kind=='timeout' else 'unavailable')
            assert not result.evidence and 'SECRET' not in repr(result)
            assert s.scalar(text('SELECT 1'))==1


def test_chunk_limit_and_initial_frontier_limit(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        result=run(s,u,cat,max_chunks=1)
        assert result.state=='limited' and len(result.evidence)==1
        multi=expand_graph(s,user=u,originals=[cat[0].chunks[0].chunk_id,cat[1].chunks[0].chunk_id],
            catalog=cat,config=TraversalConfig(max_frontier=1))
        assert max(multi.diagnostics['frontier_sizes'])<=1
