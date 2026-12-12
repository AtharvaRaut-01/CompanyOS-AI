"""Reuse saved development rankings only; no retrieval, questions or providers."""
import hashlib,json,pathlib,sys,uuid,collections
ROOT=pathlib.Path(__file__).resolve().parents[4]
OUT=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from app.models import Document,DocumentVersion,DocumentChunk,User,Role
from app.models.okf_graph import GraphEdge
from app.models.okf_reference import ReferenceEdge
from app.services.document_extraction import extract_document
from app.services.okf_concepts import SourceSnapshot,ChunkAnchor,text_digest
from app.services.okf_graph_store import persist_graph
from app.services.okf_reference_store import publish_references
from app.services.okf_traversal import expand_graph,TraversalConfig
from app.services.benchmark_embedding_cache import EmbeddingCache,embedding_config
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db


def test_saved_development_seeds(reference_db):
    phase=ROOT/'backend/evaluation/results/phase411-semantic-baseline-20261207-v1'
    paths={name:phase/('run-'+name)/'run.json' for name in ('vector','and','or')}
    runs={name:json.loads(p.read_bytes()) for name,p in paths.items()}
    assert all(r['configuration']['split']=='development' and all(q['split']=='development' for q in r['results']) for r in runs.values())
    metadata={p['mapping']['dataset_document_id']:p['runtime_source'] for r in runs.values()
        for q in r['results'] for e in q['retrieved_evidence'] for p in e['passages']}
    assert len(metadata)==30
    snapshot=ROOT/'backend/evaluation/results/phase35-semantic-development-20261204/vectors.sqlite3'
    assert hashlib.sha256(snapshot.read_bytes()).hexdigest()=='b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'
    cache=EmbeddingCache(snapshot,read_only=True)
    engine,_=reference_db;records=[]
    with Session(engine) as s,s.begin():
        roles={n:Role(name=n) for n in ('admin','hr','employee')}
        users={n:User(name=n,email=n+'@frozen-traversal.example.test',password_hash='synthetic',role=r,is_verified=True) for n,r in roles.items()}
        s.add_all(users.values());s.flush();admin=users['admin'];catalog=[];chunk_ids={}
        for mapping in runs['vector']['corpus']['mapping']:
            name=mapping['dataset_document_id'];info=metadata[name]
            body=extract_document(ROOT/'backend/evaluation/datasets/enterprise_v1/documents'/(name+'.txt'),'txt').text
            did,vid=uuid.UUID(mapping['runtime_document_id']),uuid.UUID(mapping['runtime_version_id'])
            d=Document(id=did,owner_id=admin.id,title=info['document_title'],original_filename=name+'.txt',visibility=mapping['visibility'])
            s.add(d);s.flush()
            v=DocumentVersion(id=vid,document_id=did,version_number=int(mapping['dataset_version']),content_hash=text_digest(body),storage_key='synthetic/frozen/'+name,file_size=len(body),extracted_text=body,extraction_status='complete',embedding_status='complete',embedding_model='gemini-embedding-2',embedding_dimensions=768)
            s.add(v);s.flush();d.active_version_id=vid;anchors=[];cursor=0
            for chunk in mapping['chunks']:
                value=chunk['chunk_text'];start=body.find(value,cursor);assert start>=0,(name,'exact_chunk_alignment')
                cursor=start+1;cid=uuid.UUID(chunk['chunk_id'])
                vector=cache.get(embedding_config(value,info['document_title'],'gemini-embedding-2'));assert vector is not None
                s.add(DocumentChunk(id=cid,document_version_id=vid,ordinal=chunk['ordinal'],text=value,embedding=vector))
                anchors.append(ChunkAnchor(str(cid),start,start+len(value),text_digest(value)));chunk_ids[name,chunk['ordinal']]=str(cid)
            s.flush();source=SourceSnapshot(str(did),str(vid),d.title,d.visibility,body,text_digest(body),tuple(anchors))
            persist_graph(s,source,user=admin);catalog.append(source)
        catalog=tuple(catalog)
        for source in catalog:publish_references(s,source,catalog,user=admin)
        s.flush()
        counts={'CONTAINS':s.scalar(select(func.count()).select_from(GraphEdge)),
                'REFERENCES':s.scalar(select(func.count()).select_from(ReferenceEdge))}
        configs=json.loads((ROOT/'backend/tests/fixtures/okf_traversal_v1.json').read_text())['cases']
        for strategy,raw in runs.items():
            selected=[q for q in raw['results'] if q['repetition']==1];assert len(selected)==60
            for name,case in configs.items():
                config=TraversalConfig(**{k:v for k,v in case.items() if k!='expected_additional'})
                for question in selected:
                    seeds=[chunk_ids[p['mapping']['dataset_document_id'],p['mapping']['ordinal']]
                        for e in question['retrieved_evidence'] for p in e['passages']]
                    result=expand_graph(s,user=users[question['role']],originals=seeds,catalog=catalog,config=config)
                    records.append(dict(strategy=strategy,configuration=name,question_id=question['question_id'],state=result.state,
                        input_chunks=len(seeds),additional_chunks=len(result.evidence),unique_evidence_before=len(set(seeds)),
                        unique_evidence_after=len(set(seeds)|{e.evidence.evidence_id for e in result.evidence}),
                        seed_mapping=result.diagnostics.get('mapped_seed_chunks',0),examined_edges=result.diagnostics.get('examined_edges',0),
                        duplicate_evidence=len(result.evidence)-len({e.evidence.evidence_id for e in result.evidence})))
        totals={}
        for strategy in runs:
            for name in configs:
                rows=[r for r in records if r['strategy']==strategy and r['configuration']==name]
                totals[strategy+'/'+name]=dict(questions=len(rows),states=dict(collections.Counter(r['state'] for r in rows)),
                    seed_mapping_coverage=sum(r['seed_mapping'] for r in rows)/sum(r['input_chunks'] for r in rows),
                    additional_chunks=sum(r['additional_chunks'] for r in rows),duplicates=sum(r['duplicate_evidence'] for r in rows))
        report=dict(status='PASS_FROZEN_DEVELOPMENT_SEED_REUSE',documents=30,chunks=60,source_vector_cache_hits=cache.hits,
            graph_edges=counts,summary=totals,records=records,rankings_per_strategy=60,original_retrieval_executions=0,
            provider_calls=0,canonical_question_manifest_reads=0,source_run_sha256={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in paths.items()},
            evaluation='Unchanged first saved repetition; seed order/text/hash/role preserved. Runtime IDs projected through exact native document+ordinal identities across original disposable runs. No retrieval rerun.',
            relevance='No canonical question labels loaded. Newly relevant/irrelevant coverage is undefined if candidates exist; if no expansion occurs, known-source coverage remains exactly the saved baseline. Candidate precision/recall undefined for empty expansions.',
            timing='Coverage evaluation only; concurrent regression host load means no controlled latency claim from these runs.')
    with (OUT/'frozen-development-evaluation.json').open('x',encoding='utf-8',newline='\n') as f:json.dump(report,f,indent=2);f.write('\n')
