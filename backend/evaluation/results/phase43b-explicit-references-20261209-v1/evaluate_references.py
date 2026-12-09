"""Frozen synthetic gold evaluation. No benchmark manifest, paid API or tuning."""
from dataclasses import asdict
import hashlib,json,os,pathlib,statistics,subprocess,sys,time,uuid
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent/next((x.split('=',1)[1] for x in sys.argv if x.startswith('--output=')),'reference-evaluation')
OUT.mkdir(exist_ok=False);sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
for key in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):os.environ[key]=''
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,value):
    with (OUT/name).open('x',encoding='utf-8',newline='\n') as f:json.dump(value,f,indent=2,ensure_ascii=False,allow_nan=False);f.write('\n')
fixture=ROOT/'backend/tests/fixtures/okf_references_v1.json'
save('evaluation-protocol.json',dict(version='1.0.0',fixture_sha256=sha(fixture),declared_before_scoring=True,
    implementation_hashes={p:sha(ROOT/p) for p in ('backend/app/services/okf_references.py','backend/app/services/okf_reference_store.py',
        'backend/app/models/okf_reference.py','backend/alembic/versions/f43b02cd1901_explicit_references.py')},
    scope='23 source cases plus five synthetic target documents only; agent-authored gold, independent review pending.',
    detection='Occurrence micro precision/recall/F1 against explicit internal-reference intent; kinds explicit/historical count as predictions. Unsupported intended wording remains FN.',
    resolution='Correct status and exact target among ALL gold reference occurrences, misses incorrect. Also report conditional accuracy for recognized gold occurrences.',
    relationships='Unique source-concept/target-concept pair per source case; exact target document and normalized label; no fuzzy matching. Earliest support published.',
    provenance='Published edge count with exact span/hash, real source chunk and independent source/target witnesses. Database guards and authorized inspection also run.',
    security='Inspect every case as employee/hr/admin, counting any result whose source/target classification is forbidden. No unresolved records returned.',
    timing='One warmup and three pure discovery repetitions/case; one fresh committed reference publication/case, then idempotent repeat checks. No API latency.',
    connected_components='Undirected weak components of all synthetic concept nodes with CONTAINS edges, before/after REFERENCES; isolates included.',
    no_retuning=True,heldout_access=False))
info=json.loads(subprocess.run(['docker','inspect','companyos-pgtest-20261120-02'],capture_output=True,check=True).stdout)[0]
assert info['HostConfig']['PortBindings']['5432/tcp']==[{'HostIp':'127.0.0.1','HostPort':'55432'}]
env=dict(x.split('=',1) for x in info['Config']['Env'] if '=' in x)
from sqlalchemy.engine import URL,Engine
url=URL.create('postgresql+psycopg',username=env.get('POSTGRES_USER','postgres'),password=env.get('POSTGRES_PASSWORD'),host='127.0.0.1',port=55432,database='companyos_test')
os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL']=url.render_as_string(hide_password=False)
from sqlalchemy import select,func,event
from sqlalchemy.orm import Session
from app.models import User,Role
from app.models.okf_graph import GraphConcept,GraphEdge,GraphSource
from app.models.okf_reference import ReferenceBatch,ReferenceEdge,ReferenceIssue
from app.services.okf_graph import construct_graph
from app.services.okf_references import discover_references
from app.services.okf_reference_store import publish_references,inspect_references
from app.services.okf_concepts import canonical_label,text_digest
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db,add_doc
guards=dict(unauthorized_database_attempts=0,external_connection_attempts=0)
@event.listens_for(Engine,'do_connect')
def dbguard(dialect,record,cargs,cparams):
    if dialect.name=='postgresql' and (cparams.get('host')!='127.0.0.1' or cparams.get('dbname')!='companyos_test' or int(cparams.get('port',5432))!=55432):
        guards['unauthorized_database_attempts']+=1;raise RuntimeError('forbidden_database')
def audit(event,args):
    if event=='socket.connect' and (not isinstance(args[1],tuple) or args[1][:2]!=('127.0.0.1',55432)):
        guards['external_connection_attempts']+=1;raise RuntimeError('external_network_forbidden')
sys.addaudithook(audit)
gold=json.loads(fixture.read_text(encoding='utf-8'))
generator=graph_db.__wrapped__();engine,schema=reference_db.__wrapped__(next(generator))
try:
    targets={};sources={};construction=[];persistence=[];details=[]
    with Session(engine) as s,s.begin():
        admin=User(name='Synthetic admin',email='gold-admin@example.test',password_hash='synthetic',role=Role(name='admin'),is_verified=True)
        s.add(admin);s.flush();uid=admin.id
        for target in gold['targets']:targets[target['id']]=add_doc(s,admin,target['title'],target['text'],target['id'],target['visibility'])
        for case in gold['cases']:
            title=f"Case {case['id']} Guide"
            sources[case['id']]=add_doc(s,admin,title,'# '+title+'\n'+case['text']+'\n',100+case['id'])
        role_users={'admin':uid}
        for role in ('employee','hr'):
            user=User(name=role,email=role+'@example.test',password_hash='synthetic',role=Role(name=role),is_verified=True)
            s.add(user);s.flush();role_users[role]=user.id
    catalog=tuple([*targets.values(),*sources.values()])
    detection=dict(tp=0,fp=0,fn=0);relationships=dict(tp=0,fp=0,fn=0)
    correct=recognized_correct=recognized_gold=gold_occurrences=0
    for case in gold['cases']:
        source=sources[case['id']];resolved=discover_references(source,catalog)
        for _ in range(3):
            start=time.perf_counter();assert discover_references(source,catalog)==resolved;construction.append((time.perf_counter()-start)*1000)
        predicted=[r for r in resolved if r.reference.kind in ('explicit','historical')]
        gold_count=case['detection'];gold_occurrences+=gold_count
        detection['tp']+=min(len(predicted),gold_count);detection['fp']+=max(0,len(predicted)-gold_count);detection['fn']+=max(0,gold_count-len(predicted))
        expected_target=source if case.get('target')=='self' else targets.get(case.get('target'))
        expected=set() if expected_target is None else {(expected_target.document_id,canonical_label(case['concept']))}
        ok=0
        for result in predicted[:gold_count]:
            match=result.status==case['status']
            if match and result.status=='resolved':
                target=next(x for x in catalog if x.document_id==result.target_document)
                concept=next(c for c in construct_graph(target,role='admin').concepts if c.concept_id==result.target_key)
                match=(target.document_id,canonical_label(concept.label)) in expected
            ok+=bool(match)
        correct+=ok;recognized_correct+=ok;recognized_gold+=min(len(predicted),gold_count)
        start=time.perf_counter()
        with Session(engine) as s,s.begin():bid=publish_references(s,source,catalog,user=s.get(User,uid))
        persistence.append((time.perf_counter()-start)*1000)
        with Session(engine) as s,s.begin():
            assert publish_references(s,source,catalog,user=s.get(User,uid))==bid
            rows=s.execute(select(ReferenceEdge,GraphConcept).join(GraphConcept,GraphConcept.id==ReferenceEdge.target_id).where(ReferenceEdge.batch_id==bid)).all()
            actual={(next(x.document_id for x in catalog if x.version_id==str(e.target_version_id)),canonical_label(c.title)) for e,c in rows}
        relationships['tp']+=len(expected&actual);relationships['fp']+=len(actual-expected);relationships['fn']+=len(expected-actual)
        details.append(dict(case_id=case['id'],gold=case,detected=[asdict(r) for r in resolved],expected_pairs=sorted(expected),published_pairs=sorted(actual),batch_id=str(bid)))
    visibility={c.concept_id:source.visibility for source in catalog for c in construct_graph(source,role='admin').concepts}
    allowed={'employee':{'COMPANY'},'hr':{'COMPANY','HR_ONLY'},'admin':{'COMPANY','HR_ONLY','PRIVATE'}}
    unauthorized=0;inspection_attempts=0;visible={r:0 for r in allowed}
    for case in gold['cases']:
        source=sources[case['id']]
        key=next(c.concept_id for c in construct_graph(source,role='admin').concepts if c.label==source.title)
        for role,actor in role_users.items():
            inspection_attempts+=1
            with Session(engine) as s,s.begin():rows=inspect_references(s,source,catalog,user=s.get(User,actor),concept_key=key)
            visible[role]+=len(rows)
            unauthorized+=sum(source.visibility not in allowed[role] or visibility[row[0]] not in allowed[role] for row in rows)
    assert unauthorized==0
    with Session(engine) as s:
        nodes=list(s.scalars(select(GraphConcept.id)))
        structural=list(s.execute(select(GraphEdge.source_id,GraphEdge.target_id)).tuples())
        edges=list(s.scalars(select(ReferenceEdge)))
        source_maps={m.id:m for m in s.scalars(select(GraphSource))}
        grounded=0;cross=0
        for e in edges:
            source=next(x for x in catalog if x.version_id==str(e.source_version_id))
            assert text_digest(source.text[e.span_start:e.span_end])==e.quote_hash
            assert source_maps[e.source_evidence_id].concept_id==e.source_id and source_maps[e.target_evidence_id].concept_id==e.target_id
            assert str(e.reference_chunk_id) in {a.chunk_id for a in source.chunks}
            grounded+=1;cross+=e.source_version_id!=e.target_version_id
        issue_counts=dict(s.execute(select(ReferenceIssue.status,func.count()).group_by(ReferenceIssue.status)).tuples().all())
        graph_counts=dict(concepts=len(nodes),structural_edges=len(structural),reference_edges=len(edges),cross_document_edges=cross)
    def components(pairs):
        adjacent={n:set() for n in nodes}
        for a,b in pairs:adjacent[a].add(b);adjacent[b].add(a)
        visited=set();count=0
        for node in nodes:
            if node in visited:continue
            count+=1;todo=[node];visited.add(node)
            while todo:
                for n in adjacent[todo.pop()]:
                    if n not in visited:visited.add(n);todo.append(n)
        return count
    def prf(values):
        tp,fp,fn=(values[k] for k in ('tp','fp','fn'))
        return values|dict(precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)
    def timings(values):
        a=sorted(values)
        def q(f):
            n=(len(a)-1)*f;i=int(n);return a[i]+(a[min(i+1,len(a)-1)]-a[i])*(n-i)
        return dict(samples=len(a),mean_ms=statistics.mean(a),p50_ms=q(.5),p95_ms=q(.95))
    save('quality-details.json',details);save('synthetic-sources.json',[asdict(s) for s in catalog])
    save('metrics.json',dict(status='PASS',documents=len(catalog),source_cases=len(gold['cases']),detection=prf(detection),end_to_end_relationships=prf(relationships),
        resolution=dict(correct=correct,all_gold_occurrences=gold_occurrences,accuracy=correct/gold_occurrences,
            conditional_correct=recognized_correct,recognized_gold_occurrences=recognized_gold,conditional_accuracy=recognized_correct/recognized_gold),
        graph_counts=graph_counts,private_issue_status_counts=issue_counts,ambiguous_references=issue_counts.get('ambiguous',0),unresolved_references=issue_counts.get('unresolved',0),
        provenance=dict(grounded=grounded,edges=len(edges),fraction=grounded/len(edges)),unauthorized_inspection_events=unauthorized,
        inspection_attempts=inspection_attempts,authorized_visible_results=visible,weak_components_before=components(structural),weak_components_after=components(structural+[(e.source_id,e.target_id) for e in edges]),
        construction_latency=timings(construction),persistence_latency=timings(persistence),guards=guards,additional_model_api_calls=0,
        gold_review='Independent human adjudication pending; no real-world or retrieval-quality claim.'))
finally:
    try:next(generator)
    except StopIteration:pass
print(json.dumps(dict(status='PASS',detection=prf(detection),relationships=prf(relationships),unauthorized_events=unauthorized)))
