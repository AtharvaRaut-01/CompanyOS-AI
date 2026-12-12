"""Capture EXPLAIN for actual traversal SQL, not only illustrative point lookups."""
import json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
from sqlalchemy import event
from sqlalchemy.orm import Session
from app.services.okf_traversal import expand_graph,TraversalConfig
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db
from test_okf_traversal_postgres import fixture

def test_actual_queries(reference_db):
    engine,_=reference_db
    with Session(engine) as s,s.begin():
        u,cat=fixture(s);captured=[]
        def capture(conn,cursor,statement,parameters,context,many):
            if statement.lstrip().startswith('SELECT') and 'FROM okf_' in statement:
                captured.append((statement,parameters))
        event.listen(engine,'before_cursor_execute',capture)
        try:result=expand_graph(s,user=u,originals=[cat[0].chunks[0].chunk_id],catalog=cat,config=TraversalConfig(depth=2))
        finally:event.remove(engine,'before_cursor_execute',capture)
        assert result.state=='complete'
        plans=[]
        for statement,parameters in captured:
            value=s.connection().exec_driver_sql('EXPLAIN (FORMAT JSON) '+statement,parameters).scalar()
            plans.append(dict(sql=statement,plan=value))
        assert any('FROM okf_references' in x['sql'] for x in plans)
        assert any('FROM okf_concept_sources' in x['sql'] for x in plans)
        value=dict(status='PASS_EXACT_TRAVERSAL_SQL_PLANS',documents=3,query_shapes=len(plans),plans=plans,
            note='Actual batched validation and frontier SQL captured from final service. No ANALYZE or provider, no source passages/credential parameters serialized.')
    with (OUT/'actual-query-plans.json').open('x',encoding='utf-8',newline='\n') as f:json.dump(value,f,indent=2);f.write('\n')
