"""Synthetic construction tests; no manifest, provider or database access."""
from dataclasses import replace
import pytest
from app.services.okf_concepts import SourceSnapshot, text_digest, ConceptError
from app.services.okf_graph import construct_graph, validate_edges, StructuralEdge

def snapshot(text='# Policy\n## Annual Leave\nAPI\n### Approval\n## Unpaid Leave\n'):
    return SourceSnapshot('doc','v1','Policy','COMPANY',text,text_digest(text))

def test_deterministic_nested_headings_and_disconnected_concepts():
    s=snapshot();g=construct_graph(s,role='employee')
    assert g==construct_graph(s,role='employee')
    titles={c.concept_id:c.label for c in g.concepts}
    assert {(titles[e.source],titles[e.target]) for e in g.edges}=={('Policy','Annual Leave'),('Annual Leave','Approval'),('Policy','Unpaid Leave')}
    assert all(titles[e.source]!='API' and titles[e.target]!='API' for e in g.edges)

@pytest.mark.parametrize('text',[
    'plain prose API', '1.1 Policy\n1.2 Leave', '# Repeated\n## Child\n# Repeated\n## Other',
    '# Root\n### Gap', '```\n# Fake\n## Fake Child\n```',
])
def test_no_guessed_or_ambiguous_structure(text):
    assert construct_graph(snapshot(text),role='employee').edges==()

@pytest.mark.parametrize('change',[
    lambda e:replace(e,target=e.source),lambda e:replace(e,target='absent'),
    lambda e:replace(e,relationship_type='SIMILAR'),lambda e:replace(e,child_level=6),
])
def test_rejects_invalid_edges(change):
    g=construct_graph(snapshot(),role='employee')
    with pytest.raises(ConceptError):validate_edges(g.concepts,(change(g.edges[0]),))

def test_duplicate_edges_and_cycles():
    g=construct_graph(snapshot(),role='employee');e=g.edges[0]
    with pytest.raises(ConceptError):validate_edges(g.concepts,(e,e))
    back=StructuralEdge(e.target,e.source,'CONTAINS',1,2,1,2)
    with pytest.raises(ConceptError,match='cycle'):validate_edges(g.concepts,(e,back))

def test_version_isolation_malicious_markdown_and_authorization():
    s=snapshot('# <script>alert(1)</script>\n## [[Private]]\n')
    a=construct_graph(s,role='employee');b=construct_graph(replace(s,version_id='v2'),role='employee')
    assert a.fingerprint!=b.fingerprint and len(a.edges)==1
    with pytest.raises(ConceptError):construct_graph(replace(s,visibility='HR_ONLY'),role='employee')

def test_no_public_graph_route_or_ingestion_integration():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/'app'
    assert not any('okf_graph' in p.read_text(encoding='utf-8') for d in ('routes','workers') for p in (root/d).glob('*.py'))
