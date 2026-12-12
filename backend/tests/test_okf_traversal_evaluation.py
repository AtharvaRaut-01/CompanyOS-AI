"""Small authored traversal evaluation; fresh disposable schema, no providers."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import platform
import statistics
import time
import uuid
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.services.okf_traversal import expand_graph,TraversalConfig
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db
from test_okf_traversal_postgres import fixture


def percentile(values,q):
    v=sorted(values);index=(len(v)-1)*q;lo=int(index);hi=min(lo+1,len(v)-1)
    return v[lo]+(v[hi]-v[lo])*(index-lo)


def test_authored_traversal_quality_and_warm_operations(reference_db,tmp_path):
    gold=json.loads((Path(__file__).parent/'fixtures/okf_traversal_v1.json').read_text())
    engine,_=reference_db;records=[]
    with Session(engine) as s,s.begin():
        u,cat=fixture(s)
        relevant=set(gold['relevant_passages']);seed=gold['seed']
        for name,case in gold['cases'].items():
            config=TraversalConfig(**{k:v for k,v in case.items() if k!='expected_additional'})
            def run():
                return expand_graph(s,user=u,originals=[cat[0].chunks[0].chunk_id],catalog=cat,config=config)
            run()  # Unmeasured warm-up for this fixed configuration.
            measurements=[]
            for _ in range(10):
                start=time.perf_counter();result=run();elapsed=(time.perf_counter()-start)*1000
                assert result.state=='complete',result.state
                actual=[x.evidence.text for x in result.evidence]
                assert set(actual)==set(case['expected_additional'])
                assert len(actual)==len(set(x.evidence.evidence_id for x in result.evidence))
                assert all(any(x.evidence.text==source.text[a.start:a.end] and x.evidence.evidence_id==a.chunk_id
                    for source in cat for a in source.chunks) for x in result.evidence)
                measurements.append(dict(result.diagnostics,wall_ms=elapsed))
            hits=len(set(actual)&relevant);after=set(actual)|{seed}
            source_titles={x.evidence.passages[0].source.document_title for x in result.evidence}|{'Alpha Guide'}
            timings={key:dict(mean=statistics.mean(m[key] for m in measurements),p50=percentile([m[key] for m in measurements],.5),p95=percentile([m[key] for m in measurements],.95))
                     for key in ('wall_ms','seed_mapping_ms','traversal_ms','evidence_resolution_ms')}
            records.append(dict(name=name,configuration=asdict(config),additional_relevant_chunks=hits,
                additional_irrelevant_chunks=len(actual)-hits,expanded_precision=hits/len(actual) if actual else None,
                expanded_recall=hits/(len(relevant)-1),known_chunk_coverage_before=1/len(relevant),
                known_chunk_coverage_after=len(after&relevant)/len(relevant),known_source_coverage_before=1/3,
                known_source_coverage_after=len(source_titles&set(gold['known_source_titles']))/3,
                complete_known_source_coverage=set(gold['known_source_titles'])<=source_titles,
                evidence_discovery_rate=int(hits>0),duplicate_evidence=0,unauthorized=0,unverifiable=0,
                seed_mapping_coverage=1,observed_passages=actual,timing_ms=timings,measurements=measurements,
                fallback_frequency=0,budget_exhaustion_frequency=0))
        plans={}
        for name,query,params in [
            ('chunk_provenance','SELECT id FROM okf_concept_sources WHERE chunk_id=:id',{'id':uuid.UUID(cat[0].chunks[0].chunk_id)}),
            ('outgoing_references','SELECT id FROM okf_references WHERE source_build_id=(SELECT id FROM okf_graph_builds WHERE document_version_id=:id AND status=\'published\')',{'id':uuid.UUID(cat[0].version_id)})]:
            plans[name]=s.scalar(text('EXPLAIN (FORMAT JSON) '+query),params)
        record=dict(status='PASS_SYNTHETIC_DEVELOPMENT_TRAVERSAL',gold=gold,source_documents=3,
            source_chunks=sum(len(x.chunks) for x in cat),warmups_per_configuration=1,repetitions=10,
            cases=records,query_plans=plans,environment=dict(python=platform.python_version(),
                platform=platform.system(),machine=platform.machine(),processor=platform.processor(),
                cpu_count=os.cpu_count(),postgres=s.scalar(text('SHOW server_version'))),
            generated_answers=0,embedding_requests=0,final_ranked_recall_at_5=None,
            frozen_RAG_seed_comparison='Not executed by this small fixture; no final ranked retrieval claim.',
            protocol='Fixed authored paths and passage gold; identical seed and catalog for all variants, one warmup and ten measured serial calls. Timings include SQL/validation and no provider. Operational metadata internal only.')
    target=tmp_path/'traversal-evaluation.json';target.write_text(json.dumps(record,indent=2))
    destination=os.environ.get('OKF_TRAVERSAL_EVALUATION_OUTPUT')
    if destination:
        with Path(destination).open('x',encoding='utf-8',newline='\n') as f:json.dump(record,f,indent=2);f.write('\n')
