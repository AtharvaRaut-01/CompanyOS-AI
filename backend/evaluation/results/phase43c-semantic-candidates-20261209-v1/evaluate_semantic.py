"""Real cached-Gemini source vectors; no question manifest, live provider or production DB."""
from dataclasses import asdict
import hashlib,json,os,pathlib,re,statistics,subprocess,sys,time,uuid
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent/'semantic-evaluation'
OUT.mkdir(exist_ok=False);sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
for key in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):os.environ[key]=''
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,data):
    with (OUT/name).open('x',encoding='utf-8',newline='\n') as f:json.dump(data,f,indent=2,ensure_ascii=False,allow_nan=False);f.write('\n')
from app.config import Settings
from app.services.benchmark_embedding_cache import EmbeddingCache,embedding_config,embedding_config_from_hash,canonical
from app.services.document_extraction import extract_document
from app.services.document_chunking import chunk_extraction
from app.services.okf_concepts import ChunkAnchor,source_from_extraction,text_digest
from app.services.okf_graph import construct_graph
from app.services.okf_semantic import EmbeddingSpec,CandidateConfig,make_embedding,pool_concept,dedicated_input
from app.services.okf_semantic_store import publish_semantic,discover_pgvector,inspect_semantic
from app.services.okf_reference_store import publish_references
from app.models import Document,DocumentVersion,DocumentChunk,User,Role
from app.models.okf_graph import GraphConcept,GraphEdge
from app.models.okf_reference import ReferenceEdge
from app.models.okf_semantic import SemanticRun,SemanticVector,SemanticCandidate
from sqlalchemy import select,func,text,event
from sqlalchemy.engine import URL,Engine
from sqlalchemy.orm import Session
from test_okf_semantic_postgres import semantic_db
from test_okf_graph_postgres import graph_db
from app.services.okf_graph_store import persist_graph
from alembic.migration import MigrationContext
from alembic.operations import Operations
import importlib.util

cache_root=ROOT/'backend/evaluation/results/phase35-semantic-development-20261204'
assert sha(cache_root/'manifest.json')=='26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448'
assert sha(cache_root/'vectors.sqlite3')=='b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'
manifest=json.loads((cache_root/'manifest.json').read_text(encoding='utf-8'))
assert manifest['status']=='complete' and manifest['split']=='development'
cache=EmbeddingCache(cache_root/'vectors.sqlite3',read_only=True)
with cache.connect() as c:assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
fixture=ROOT/'backend/tests/fixtures/okf_semantic_v1.json';gold=json.loads(fixture.read_text(encoding='utf-8'))
configs=[CandidateConfig(10,.5,5),CandidateConfig(10,.8,5),CandidateConfig(10,.95,5),CandidateConfig(10,.8,5,True),CandidateConfig(5,.8,3)]
save('evaluation-protocol.json',dict(gold_sha256=sha(fixture),declared_before_scoring=True,
    implementation_hashes={p:sha(ROOT/p) for p in ('backend/app/services/okf_semantic.py','backend/app/services/okf_semantic_store.py','backend/app/models/okf_semantic.py','backend/alembic/versions/f43c03de1901_semantic_candidates.py')},
    methods=['single','mean','coverage'],configurations=[asdict(c) for c in configs],
    population='16 primary policy-identifier concepts selected by source header before vector scores; full extracted-concept coverage/storage reported separately.',
    judgments='Nine undirected related-evidence pairs; all other pairs in this 16-node synthetic task negative. Independent review pending.',
    precision='Question/concept macro correct selected candidates divided by K; empty slots count zero, 16 anchors. Also report precision among returned candidates.',
    recall='Anchor-macro recall and MRR among anchors with at least one gold positive only; zero-positive anchors excluded from these denominators.',
    graph='Unique undirected topology for components/density/degrees; directional neighbour selection for quality. Isolates included.',
    comparisons='CONTAINS/REFERENCES and pooled variants use identical primary-concept nodes/gold. No RAG or answer-quality experiment.',
    timing='Three measured pure pool passes/method after warmup; three measured pgvector discovery passes/config after warmup; one committed publication/config. Single host under concurrent regression.',
    dedicated='Proposed inputs only, not equivalent to chunk embeddings; no live requests without approval.'))
spec=EmbeddingSpec('gemini','gemini-embedding-2',sha(cache_root/'manifest.json'))
corpus=ROOT/'backend/evaluation/datasets/enterprise_v1'
# This is the ORIGINAL corpus/schema-only manifest, not evaluation_manifest.json.
documents=json.loads((corpus/'manifest.json').read_text(encoding='utf-8'))['documents']
settings=Settings(_env_file=None,DATABASE_URL=None,GEMINI_API_KEY=None,DOCUMENT_CHUNK_TARGET_TOKENS=700,DOCUMENT_CHUNK_OVERLAP_TOKENS=100,DOCUMENT_CHUNK_MIN_TOKENS=100,DOCUMENT_CHUNK_MAX_TOKENS=800)
sources={};receipts={};chunk_vectors={};primary={};bindings=[];prepared=[]
for d in documents:
    if d['document_id'] not in gold['documents']:continue
    path=corpus/d['path'];assert sha(path)==d['content_sha256']
    result=extract_document(path,d['format']);chunks=chunk_extraction(result,lambda t:len(t.split()),settings=settings)
    did=uuid.uuid5(uuid.NAMESPACE_URL,'phase43c-corpus:'+d['document_id']);vid=uuid.uuid5(did,d['version'])
    anchors=[]
    for chunk in chunks:
        start=result.text.find(chunk.text);assert start>=0 and result.text.find(chunk.text,start+1)<0
        anchor=ChunkAnchor(str(uuid.uuid5(vid,str(chunk.ordinal))),start,start+len(chunk.text),text_digest(chunk.text));anchors.append(anchor)
        config=embedding_config(chunk.text,d['title'],spec.model,'document');vector=cache.get(config);assert vector is not None
        record=next(r for r in manifest['documents'] if r['document_id']==d['document_id'] and r['version']==d['version'] and r['ordinal']==chunk.ordinal)
        assert config['input_sha256']==record['input_sha256'] and hashlib.sha256(canonical(vector).encode()).hexdigest()==record['vector_sha256']
        chunk_vectors[anchor.chunk_id]=vector
        bindings.append(dict(corpus_document=d['document_id'],version=d['version'],ordinal=chunk.ordinal,chunk_id=anchor.chunk_id,input_hash=config['input_sha256'],vector_hash=record['vector_sha256']))
    source=source_from_extraction(result,document_id=str(did),version_id=str(vid),title=d['title'],visibility=d['visibility'],chunks=tuple(anchors));sources[d['document_id']]=source
    for anchor in anchors:receipts[anchor.chunk_id]=make_embedding(source,anchor,chunk_vectors[anchor.chunk_id],spec)
    policy=re.search(r'^Policy (\S+) version',result.text,re.M)[1]
    primary[d['document_id']]=next(c for c in construct_graph(source,role='admin').concepts if c.kind=='Identifier' and c.label==policy)
    content=dedicated_input(source,primary[d['document_id']]);cfg=embedding_config_from_hash(text_digest(content),spec.model,'document')
    prepared.append(dict(document=d['document_id'],concept_key=primary[d['document_id']].concept_id,prepared_input=content,
        cache_hit=cache.get(cfg) is not None,input_hash=cfg['input_sha256']))
save('source-cache-bindings.json',bindings);save('dedicated-prepared-inputs.json',prepared)
missing=[r for r in prepared if not r['cache_hit']];characters=sum(len(r['prepared_input']) for r in missing);attempts=len(missing)+max(1,(len(missing)+9)//10)
save('dedicated-request-plan.json',dict(status='PENDING_EXPLICIT_APPROVAL',model=spec.model,dimensions=768,inputs=len(prepared),missing_embeddings=len(missing),
    prepared_characters=characters,estimated_tokens_chars_div4=characters/4,exact_tokens_known=False,
    planned_successful_requests=len(missing),maximum_attempts=attempts,maximum_attempts_per_input=4,serial=True,minimum_dispatch_spacing_seconds=1,
    sdk_transport_retries=0,timeout_seconds=30,continuous_dispatch_deadline_seconds=900,input_token_limit=8192,
    price_usd_per_million_text_tokens=.20,pricing_source='https://ai.google.dev/gemini-api/docs/pricing#gemini-embedding-2',
    estimated_cost_usd=characters/4*.20/1000000,conservative_cost_usd=attempts*8192*.20/1000000,proposed_spending_ceiling_usd=.05,
    expected_input_limit_check='No input estimated above8192 tokens; exact tokenization must be validated before an approved dispatch.',
    API_calls=0,actual_cost_usd=0,credential_quota_and_endpoint_availability='Not probed; separate prerequisites.',
    mutable_model_alias='Fresh dedicated vectors cannot be assumed compatible with historical vectors solely from the model alias; separate experiment/configuration.'))
assert all(len(r['prepared_input'])/4<8192 for r in prepared)
info=json.loads(subprocess.run(['docker','inspect','companyos-pgtest-20261120-02'],capture_output=True,check=True).stdout)[0]
assert info['HostConfig']['PortBindings']['5432/tcp']==[{'HostIp':'127.0.0.1','HostPort':'55432'}]
env=dict(x.split('=',1) for x in info['Config']['Env'] if '=' in x)
os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL']=URL.create('postgresql+psycopg',username=env.get('POSTGRES_USER','postgres'),password=env.get('POSTGRES_PASSWORD'),host='127.0.0.1',port=55432,database='companyos_test').render_as_string(hide_password=False)
guards=dict(external_connection_attempts=0,unauthorized_database_attempts=0)
@event.listens_for(Engine,'do_connect')
def dbguard(dialect,record,cargs,cparams):
    if dialect.name=='postgresql' and (cparams.get('dbname')!='companyos_test' or cparams.get('host')!='127.0.0.1' or int(cparams.get('port',5432))!=55432):guards['unauthorized_database_attempts']+=1;raise RuntimeError('forbidden_database')
def audit(event,args):
    if event=='socket.connect' and (not isinstance(args[1],tuple) or args[1][:2]!=('127.0.0.1',55432)):guards['external_connection_attempts']+=1;raise RuntimeError('external_network_forbidden')
sys.addaudithook(audit)
generator=graph_db.__wrapped__();engine,schema=semantic_db.__wrapped__(next(generator))
try:
    # References remain a separate baseline; install their unchanged revision in this disposable schema.
    p=ROOT/'backend/alembic/versions/f43b02cd1901_explicit_references.py';s=importlib.util.spec_from_file_location('reference_baseline',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    with engine.begin() as c:
        with Operations.context(MigrationContext.configure(c)):m.upgrade()
    with Session(engine) as s,s.begin():
        admin=User(name='Synthetic semantic admin',email='semantic-eval@example.test',password_hash='synthetic',role=Role(name='admin'),is_verified=True);s.add(admin);s.flush();uid=admin.id
        actors={'admin':uid}
        for role in ('employee','hr'):
            u=User(name=role,email=role+'@semantic-eval.test',password_hash='synthetic',role=Role(name=role),is_verified=True);s.add(u);s.flush();actors[role]=u.id
        for native,source in sources.items():
            doc=Document(id=uuid.UUID(source.document_id),owner_id=uid,title=source.title,original_filename='synthetic-corpus.txt',visibility=source.visibility);s.add(doc);s.flush()
            s.add(DocumentVersion(id=uuid.UUID(source.version_id),document_id=doc.id,version_number=1,content_hash=source.text_sha256,storage_key='semantic-eval/'+native,file_size=len(source.text),
                extraction_status='complete',embedding_status='complete',embedding_model=spec.model,embedding_dimensions=768,extracted_text=source.text));s.flush();doc.active_version_id=uuid.UUID(source.version_id)
            for ordinal,anchor in enumerate(source.chunks):s.add(DocumentChunk(id=uuid.UUID(anchor.chunk_id),document_version_id=uuid.UUID(source.version_id),ordinal=ordinal,text=source.text[anchor.start:anchor.end],embedding=chunk_vectors[anchor.chunk_id]))
            s.flush();persist_graph(s,source,user=admin)
        catalog=tuple(sources.values())
        for source in catalog:publish_references(s,source,catalog,user=admin)
        primary_rows={n.concept_key:n.id for n in s.scalars(select(GraphConcept).where(GraphConcept.concept_key.in_([c.concept_id for c in primary.values()])))}
        baseline_pairs={name:[(a,b) for a,b in s.execute(select(model.source_id,model.target_id)) if a in primary_rows.values() and b in primary_rows.values()] for name,model in [('CONTAINS',GraphEdge),('REFERENCES',ReferenceEdge)]}
    keys={c.concept_id:n for n,c in primary.items()};truth={n:set() for n in sources}
    for a,b in gold['positive_undirected_pairs']:truth[a].add(b);truth[b].add(a)
    def quality(lists,k):
        tp=returned=0;rec=[];rr=[]
        for native in sources:
            values=lists.get(native,[]);hits=sum(target in truth[native] for target,score in values);tp+=hits;returned+=len(values)
            if truth[native]:
                rec.append(hits/len(truth[native]));rr.append(next((1/(i+1) for i,(target,score) in enumerate(values) if target in truth[native]),0))
        return dict(precision_at_k=tp/(len(sources)*k),precision_returned=tp/returned if returned else None,recall_at_k=statistics.mean(rec),mrr=statistics.mean(rr),
            correct=tp,returned=returned,false_positive_rate=(returned-tp)/returned if returned else None,precision_anchors=len(sources),recall_anchors=len(rec),known_relevant_directed=sum(map(len,truth.values())))
    def topology(lists):
        neighbours={n:set() for n in sources};pairs=set()
        for a,values in lists.items():
            for b,score in values:pairs.add(tuple(sorted((a,b))));neighbours[a].add(b);neighbours[b].add(a)
        seen=set();components=0
        for node in sources:
            if node in seen:continue
            components+=1;todo=[node];seen.add(node)
            while todo:
                for other in neighbours[todo.pop()]:
                    if other not in seen:seen.add(other);todo.append(other)
        degrees={n:len(near) for n,near in neighbours.items()}
        return dict(pairs=len(pairs),isolated=sum(not n for n in neighbours.values()),components=components,density=2*len(pairs)/(len(sources)*(len(sources)-1)),
            maximum_degree=max(degrees.values()),degrees=degrees,candidates_per_anchor={n:len(lists.get(n,[])) for n in sources})
    baseline={}
    reverse={value:keys[key] for key,value in primary_rows.items()}
    for kind,pairs in baseline_pairs.items():
        values={n:[] for n in sources}
        for a,b in pairs:values[reverse[a]].append((reverse[b],0.0))
        baseline[kind]=dict(quality=quality(values,5),topology=topology(values))
    variants=[];primary_vectors={};all_concepts=sum(len(construct_graph(source,role='admin').concepts) for source in catalog)
    for method in ('single','mean','coverage'):
        construction=[]
        for iteration in range(4):
            started=time.perf_counter();pooled=[pool_concept(source,c,receipts,spec=spec,method=method) for source in catalog for c in construct_graph(source,role='admin').concepts]
            if iteration:construction.append((time.perf_counter()-started)*1000)
        for config in configs:
            started=time.perf_counter()
            with Session(engine) as s,s.begin():rid=publish_semantic(s,catalog,receipts,spec=spec,method=method,config=config,user=s.get(User,uid))
            persist_ms=(time.perf_counter()-started)*1000
            with Session(engine) as s:
                run=s.get(SemanticRun,rid);rows=list(s.scalars(select(SemanticVector).where(SemanticVector.run_id==rid,SemanticVector.concept_key.in_(keys))))
                byid={r.id:keys[r.concept_key] for r in rows};timings=[]
                for iteration in range(4):
                    started=time.perf_counter();selected=discover_pgvector(s,rows,config)
                    if iteration:timings.append((time.perf_counter()-started)*1000)
                values={byid[key]:[(byid[target],score) for target,score in near] for key,near in selected.items()}
                full_nodes=s.scalar(select(func.count()).select_from(SemanticVector).where(SemanticVector.run_id==rid));full_pairs=s.scalar(select(func.count()).select_from(SemanticCandidate).where(SemanticCandidate.run_id==rid))
                primary_vectors[method]={keys[r.concept_key]:list(r.embedding) for r in rows}
                variants.append(dict(method=method,config=asdict(config),run_id=str(rid),quality=quality(values,config.neighbours),topology=topology(values),neighbours=values,
                    vector_coverage=dict(all_concepts=all_concepts,valid=full_nodes,unavailable=run.unavailable),full_admin_pairs=full_pairs,construction_ms=construction,persistence_ms=persist_ms,discovery_ms=timings))
    # Scores for EVERY judged primary pair, not just accepted threshold hits.
    with Session(engine) as s:
        rid=uuid.UUID(variants[5]['run_id']) # mean method, first config, predeclared (not quality selected).
        rows=list(s.scalars(select(SemanticVector).where(SemanticVector.run_id==rid,SemanticVector.concept_key.in_(keys))))
        all_scores=discover_pgvector(s,rows,CandidateConfig(100,-1,100))
        byid={r.id:keys[r.concept_key] for r in rows}
        score_records=[dict(source=byid[a],target=byid[b],score=score,relevant=byid[b] in truth[byid[a]]) for a,near in all_scores.items() for b,score in near]
        storage={name:s.scalar(text('SELECT pg_total_relation_size(CAST(:n AS regclass))'),{'n':schema+'.'+name}) for name in ('okf_semantic_runs','okf_semantic_vectors','okf_semantic_dependencies','okf_semantic_candidates')}
    unauthorized=attempts=0;role_results={role:0 for role in actors};allowed={'employee':{'COMPANY'},'hr':{'COMPANY','HR_ONLY'},'admin':{'COMPANY','HR_ONLY','PRIVATE'}}
    bykey={c.concept_id:source for source in catalog for c in construct_graph(source,role='admin').concepts}
    for source in catalog:
        key=primary[next(n for n,x in sources.items() if x==source)].concept_id
        for role,actor in actors.items():
            attempts+=1
            with Session(engine) as s,s.begin():visible=inspect_semantic(s,rid,source,catalog,receipts,user=s.get(User,actor),concept_key=key)
            role_results[role]+=len(visible);unauthorized+=sum(source.visibility not in allowed[role] or bykey[row[0]].visibility not in allowed[role] for row in visible)
    assert unauthorized==0
    save('synthetic-sources.json',[asdict(source) for source in catalog]);save('variants.json',variants);save('pair-score-distribution.json',score_records)
    save('metrics.json',dict(status='PASS',source_documents=len(catalog),cache_source_inputs=len(bindings),primary_concepts=len(primary),all_concepts=all_concepts,
        baseline=baseline,pooled_primary_vectors_identical=primary_vectors['single']==primary_vectors['mean']==primary_vectors['coverage'],
        unauthorized_inspections=unauthorized,inspection_attempts=attempts,authorized_result_counts=role_results,
        total_semantic_relation_bytes=storage,guards=guards,new_provider_requests=0,new_provider_tokens=0,new_provider_cost_usd=0,
        dedicated_experiment='Pending explicit authorization; not run; chunk vectors are not dedicated concept vectors.',
        score_summary={label:dict(count=len(values),minimum=min(values),maximum=max(values),mean=statistics.mean(values),median=statistics.median(values)) for label in ('related','negative')
            for values in [[r['score'] for r in score_records if r['relevant']==(label=='related')]]}))
finally:
    try:next(generator)
    except StopIteration:pass
assert sha(cache_root/'manifest.json')==spec.revision and sha(cache_root/'vectors.sqlite3')=='b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'
print(json.dumps(dict(status='PASS',variants=len(variants),concepts=all_concepts,cache_inputs=len(bindings),unauthorized=unauthorized,dedicated='pending',provider_calls=0)))
