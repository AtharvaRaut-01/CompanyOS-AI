from math import log2
import pytest
from app.services.benchmark_metrics import ranking_metrics


def test_perfect_and_late_ranking_by_hand():
    result = ranking_metrics(['a','b'], {'a':3,'b':2}, k=2)
    assert result.precision_at_k == 1 and result.recall_at_k == 1
    assert result.dcg_at_k == (7+3/log2(3)) and result.ndcg_at_k == 1
    late = ranking_metrics(['x','b','a'], {'x':0,'a':3,'b':2}, k=3)
    assert late.reciprocal_rank_at_k == .5 and late.hit_at_k == 1
    assert late.dcg_at_k == 3/log2(3)+7/log2(4)


def test_short_empty_unjudged_and_absent_ground_truth():
    r = ranking_metrics(['u','zero','hit'], {'zero':0,'hit':2}, k=4)
    assert r.precision_at_k == .25 and r.judged_precision_at_k == .5
    assert r.judged_at_k == .5 and r.unjudged_count == 1
    assert r.recall_at_k == 1 and r.reciprocal_rank_at_k == 1/3
    empty = ranking_metrics([], {'a':3}, k=2)
    assert empty.precision_at_k == 0 and empty.judged_precision_at_k is None
    assert empty.recall_at_k == 0 and empty.hit_at_k == 0
    missing = ranking_metrics(['u'], {}, k=1)
    assert missing.recall_at_k is None and missing.ndcg_at_k is None
    assert missing.reciprocal_rank_at_k is None and missing.hit_at_k is None
    assert missing.judged_precision_at_k is None and missing.unjudged_count == 1


@pytest.mark.parametrize('ranked,judgments,k', [(['a','a'],{'a':2},2), (['a'],{'a':4},1),
    (['a'],{'a':True},1), (['a'],{'a':2},0), (['a'],{'a':2},True)])
def test_invalid_inputs(ranked,judgments,k):
    with pytest.raises(ValueError): ranking_metrics(ranked,judgments,k=k)
