"""Synthetic contract tests; no providers or canonical evaluation questions."""
from dataclasses import replace
import pytest
from app.services.okf_traversal import TraversalConfig, expand_graph, Expansion


@pytest.mark.parametrize('field,value',[
    ('depth',0),('depth',3),('max_seeds',True),('neighbours',51),('max_nodes',101),
    ('max_queries',0),('max_edges',2001),('timeout_ms',5001),('max_chunks',101),
    ('max_provenance',10001),('max_frontier',101),('max_documents',129),
    ('max_concepts',2001),('semantic',True),('contains','semantic'),
    ('references','automatic'),('enabled',1)])
def test_excessive_or_invalid_configuration_rejected(field,value):
    with pytest.raises(ValueError):replace(TraversalConfig(),**{field:value})


def test_disabled_and_empty_do_not_connect():
    class NoDB:
        def connection(self):raise AssertionError('unexpected_database_call')
    assert expand_graph(NoDB(),user=None,originals=(),catalog=(),config=TraversalConfig(enabled=False)).state=='disabled'
    assert expand_graph(NoDB(),user=None,originals=(),catalog=()).state=='empty'
    assert Expansion('empty').fusion_candidates()==()


def test_invalid_input_is_a_safe_programming_error():
    with pytest.raises(ValueError):expand_graph(None,user=None,originals='raw',catalog=())
