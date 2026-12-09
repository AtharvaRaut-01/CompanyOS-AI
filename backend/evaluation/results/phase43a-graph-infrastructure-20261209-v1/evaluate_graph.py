"""Synthetic graph/storage evaluation; isolated disposable schema, no manifest/provider."""
import hashlib, json, os, pathlib, statistics, subprocess, sys, time, uuid
from dataclasses import asdict
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent/next((x.split('=',1)[1] for x in sys.argv if x.startswith('--output=')),'graph-evaluation')
OUT.mkdir(exist_ok=False);sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
for key in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):os.environ[key]=''
info=json.loads(subprocess.run(['docker','inspect','companyos-pgtest-20261120-02'],capture_output=True,check=True).stdout)[0]
assert info['HostConfig']['PortBindings']['5432/tcp']==[{'HostIp':'127.0.0.1','HostPort':'55432'}]
env=dict(x.split('=',1) for x in info['Config']['Env'] if '=' in x)
from sqlalchemy import select,text,func,event
from sqlalchemy.engine import URL,Engine
url=URL.create('postgresql+psycopg',username=env.get('POSTGRES_USER','postgres'),password=env.get('POSTGRES_PASSWORD'),host='127.0.0.1',port=55432,database='companyos_test')
os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL']=url.render_as_string(hide_password=False)
from postgres_test_config import validate_postgres_test_url
validate_postgres_test_url(os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL'])
from test_okf_graph_postgres import graph_db,seed
from app.models import Document,DocumentVersion,DocumentChunk,User
from app.models.okf_graph import GraphBuild,GraphConcept,GraphSource,GraphEdge
from app.services.okf_concepts import SourceSnapshot,ChunkAnchor,text_digest
from app.services.okf_graph import construct_graph
from app.services.okf_graph_store import persist_graph,inspect_adjacency
from sqlalchemy.orm import Session
guards=dict(unauthorized_database_attempts=0,external_connection_attempts=0)
@event.listens_for(Engine,'do_connect')
def dbguard(dialect,record,cargs,cparams):
    if dialect.name=='postgresql' and (cparams.get('host')!='127.0.0.1' or cparams.get('dbname')!='companyos_test' or int(cparams.get('port',5432))!=55432):
        guards['unauthorized_database_attempts']+=1;raise RuntimeError('wrong_database')
def audit(event,args):
    if event=='socket.connect' and (not isinstance(args[1],tuple) or args[1][:2]!=('127.0.0.1',55432)):
        guards['external_connection_attempts']+=1;raise RuntimeError('external_network_forbidden')
sys.addaudithook(audit)
def save(name,value):
    with (OUT/name).open('x',encoding='utf-8',newline='\n') as f:json.dump(value,f,indent=2,allow_nan=False);f.write('\n')
def times(values):
    a=sorted(values)
    def quantile(q):
        x=(len(a)-1)*q;i=int(x);return a[i]+(a[min(i+1,len(a)-1)]-a[i])*(x-i)
    return dict(samples=len(a),mean_ms=statistics.mean(a),p50_ms=quantile(.5),p95_ms=quantile(.95))
fixtures=[]
for d in range(10):
    body=f'# Synthetic Handbook {d}\n'
    for i in range(20):body+=f'## Topic {i}\nAPI guidance.\n### Review {i}\n'
    fixtures.append(body)
fixtures += ['# Repeated\n## Child\n# Repeated\n## Other\n','1.1 Unmarked hierarchy\nAPI guidance.\n']
save('evaluation-protocol.json',dict(scope='12 standalone synthetic documents; no benchmark manifest or held-out access.',
    implementation_hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in (
        'backend/app/services/okf_graph.py','backend/app/services/okf_graph_store.py','backend/app/models/okf_graph.py',
        'backend/app/services/okf_concepts.py','backend/alembic/versions/f43a019dc901_okf_graph_infrastructure.py')},
    fixture_hashes=[text_digest(x) for x in fixtures],construction='One unmeasured warmup per document; ten timed repetitions per document.',
    persistence='One fresh transaction/build per document, wall time includes commit and builder revalidation; separate five idempotent transactions per document.',
    adjacency='One warmup then five repetitions of incoming/outgoing on ten unambiguous roots; full internal authorization/provenance checks included.',
    quantiles='Linear interpolation over sorted timings at (n-1)*q; single local host, no throughput claim.',
    storage='pg_total_relation_size for four graph tables including TOAST/indexes; compare empty vs populated disposable schema.',
    query_plans='Natural planner EXPLAIN ANALYZE BUFFERS FORMAT JSON, after ANALYZE; no forced index settings.'))
fixture_generator=graph_db.__wrapped__();engine,schema=next(fixture_generator)
try:
    tables=('okf_graph_builds','okf_concepts','okf_concept_sources','okf_edges')
    def sizes(session):return {t:session.scalar(text('SELECT pg_total_relation_size(CAST(:relation AS regclass))'),{'relation':schema+'.'+t}) for t in tables}
    with Session(engine) as s:
        before=sizes(s)
        chunk_index_before=s.scalar(text('SELECT pg_relation_size(CAST(:name AS regclass))'),{'name':schema+'.uq_document_chunks_version_id'})
    sources=[];graphs=[];construction=[];fresh=[];repeat=[];adjacency=[];uid=None
    for i,body in enumerate(fixtures):
        with Session(engine) as s,s.begin():
            if uid is None:
                user,doc,v,chunk,source=seed(s,body);uid=user.id
            else:
                user=s.get(User,uid)
                doc=Document(owner_id=uid,title=f'Synthetic {i}',original_filename='synthetic.txt',visibility='COMPANY');s.add(doc);s.flush()
                v=DocumentVersion(document_id=doc.id,version_number=1,content_hash=text_digest(body),storage_key='synthetic/'+uuid.uuid4().hex,file_size=len(body),
                    extraction_status='complete',embedding_status='complete',embedding_model='gemini-embedding-2',embedding_dimensions=768,extracted_text=body)
                s.add(v);s.flush();doc.active_version_id=v.id
                chunk=DocumentChunk(document_version_id=v.id,ordinal=0,text=body,embedding=[.1]*768);s.add(chunk);s.flush()
                source=SourceSnapshot(str(doc.id),str(v.id),doc.title,'COMPANY',body,text_digest(body),(ChunkAnchor(str(chunk.id),0,len(body),text_digest(body)),))
        graph=construct_graph(source,role='admin')
        for _ in range(10):
            start=time.perf_counter();assert construct_graph(source,role='admin')==graph;construction.append((time.perf_counter()-start)*1000)
        start=time.perf_counter()
        with Session(engine) as s,s.begin():bid=persist_graph(s,source,user=s.get(User,uid))
        fresh.append((time.perf_counter()-start)*1000)
        for _ in range(5):
            start=time.perf_counter()
            with Session(engine) as s,s.begin():assert persist_graph(s,source,user=s.get(User,uid))==bid
            repeat.append((time.perf_counter()-start)*1000)
        sources.append(source);graphs.append(graph)
    for source,graph in zip(sources[:10],graphs[:10]):
        root=next(c for c in graph.concepts if c.label.startswith('Synthetic Handbook'))
        child=next(c for c in graph.concepts if c.label=='Topic 0')
        for direction,key in [('outgoing',root.concept_id),('incoming',child.concept_id)]:
            for iteration in range(6):
                start=time.perf_counter()
                with Session(engine) as s,s.begin():rows=inspect_adjacency(s,source,user=s.get(User,uid),concept_key=key,direction=direction)
                assert len(rows)==(20 if direction=='outgoing' else 1)
                if iteration:adjacency.append((time.perf_counter()-start)*1000)
    with Session(engine) as s,s.begin():
        counts={model.__table__.name:s.scalar(select(func.count()).select_from(model)) for model in (GraphBuild,GraphConcept,GraphSource,GraphEdge)}
        after=sizes(s)
        chunk_index_after=s.scalar(text('SELECT pg_relation_size(CAST(:name AS regclass))'),{'name':schema+'.uq_document_chunks_version_id'})
        for table in tables:s.execute(text('ANALYZE '+table))
        sample=s.scalar(select(GraphEdge))
        plans={}
        for direction,near,far in [('outgoing','source_id','target_id'),('incoming','target_id','source_id')]:
            plans[direction]=s.scalar(text(f'EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT c.concept_key,c.title,e.relationship_type FROM okf_edges e JOIN okf_concepts c ON c.id=e.{far} WHERE e.build_id=:build AND e.{near}=:origin AND e.relationship_type=:kind'),dict(build=sample.build_id,origin=getattr(sample,near),kind='CONTAINS'))
        indexes=s.execute(text('SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname=:schema AND tablename LIKE \'okf_%\' ORDER BY tablename,indexname'),dict(schema=schema)).mappings().all()
        save('query-plans.json',plans);save('indexes.json',[dict(r) for r in indexes])
    node_count=sum(len(g.concepts) for g in graphs);edge_count=sum(len(g.edges) for g in graphs)
    isolated=0;components=0;max_degree=0;max_in=0;max_out=0
    examples=[]
    for source,g in zip(sources,graphs):
        incoming={c.concept_id:0 for c in g.concepts};outgoing=incoming.copy();neighbors={key:set() for key in incoming}
        for e in g.edges:
            outgoing[e.source]+=1;incoming[e.target]+=1;neighbors[e.source].add(e.target);neighbors[e.target].add(e.source)
        isolated+=sum(not neighbors[key] for key in neighbors)
        max_degree=max(max_degree,max((incoming[k]+outgoing[k] for k in incoming),default=0))
        max_in=max(max_in,max(incoming.values(),default=0));max_out=max(max_out,max(outgoing.values(),default=0))
        seen=set()
        for key in neighbors:
            if key in seen:continue
            components+=1;todo=[key];seen.add(key)
            while todo:
                for near in neighbors[todo.pop()]:
                    if near not in seen:seen.add(near);todo.append(near)
        titles={c.concept_id:c.label for c in g.concepts}
        examples.append(dict(document_id=source.document_id,fingerprint=g.fingerprint,nodes=len(g.concepts),edges=len(g.edges),
            relationships=[dict(source=titles[e.source],relationship=e.relationship_type,target=titles[e.target],parent_start=e.parent_start,child_start=e.child_start) for e in g.edges]))
    assert counts['okf_concepts']==node_count and counts['okf_edges']==edge_count
    expected_mappings=sum(len(m.chunk_ids) for g in graphs for c in g.concepts for m in c.mentions)
    assert counts['okf_concept_sources']==expected_mappings
    duplicate_edges=sum(len(g.edges)-len({(e.source,e.target,e.relationship_type) for e in g.edges}) for g in graphs)
    invalid_edges=sum(e.source not in {c.concept_id for c in g.concepts} or e.target not in {c.concept_id for c in g.concepts}
        or e.source==e.target or e.relationship_type!='CONTAINS' or e.child_level!=e.parent_level+1 for g in graphs for e in g.edges)
    assert duplicate_edges==invalid_edges==0
    save('synthetic-sources.json',[asdict(s) for s in sources])
    save('representative-graphs.json',examples)
    save('metrics.json',dict(status='PASS',documents_processed=len(fixtures),concepts_generated=node_count,concepts_persisted=counts['okf_concepts'],
        concept_source_mappings=counts['okf_concept_sources'],edges=edge_count,edges_by_type={'CONTAINS':edge_count},isolated_nodes=isolated,
        weakly_connected_components=components,average_incoming_degree=edge_count/node_count,average_outgoing_degree=edge_count/node_count,
        maximum_total_degree=max_degree,maximum_incoming_degree=max_in,maximum_outgoing_degree=max_out,
        duplicate_edges=duplicate_edges,invalid_edges=invalid_edges,provenance_completeness=dict(expected_mappings=expected_mappings,persisted_mappings=counts['okf_concept_sources'],fraction=1.0),
        construction_latency=times(construction),fresh_persistence_latency=times(fresh),idempotent_persistence_latency=times(repeat),
        internal_adjacency_latency=times(adjacency),storage_before_bytes=before,storage_after_bytes=after,storage_growth_bytes=sum(after.values())-sum(before.values()),
        supporting_chunk_unique_index_bytes=dict(empty=chunk_index_before,populated=chunk_index_after),
        provider_calls=0,guards=guards,heldout_access=False,limitations='Synthetic single-host microbenchmark. Full-document synthetic chunks; no retrieval or answer-quality measurement.'))
finally:
    try:next(fixture_generator)
    except StopIteration:pass
print(json.dumps(dict(status='PASS',documents=len(fixtures),concepts=node_count,edges=edge_count,provider_calls=0)))
