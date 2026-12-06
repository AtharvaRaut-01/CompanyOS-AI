from copy import deepcopy
from dataclasses import replace
from uuid import UUID

import pytest

from app.services.document_retrieval import RetrievalSource
from app.services.reciprocal_rank_fusion import reciprocal_rank_fusion
from app.services.retrieval_contracts import (
    RetrievedEvidence, RetrievalScore, SourcePassage, StrategyRetrievalResult,
)


def chunk(identity, rank=1, score=None):
    text = f"Original chunk {identity}\nwith punctuation."
    source = RetrievalSource(
        document_id=UUID(int=100 + identity), document_title="Policy",
        original_filename="policy.txt", document_version_id=UUID(int=200 + identity),
        version_number=3, chunk_id=UUID(int=identity), chunk_ordinal=identity,
        page_number=2, paragraph_number=7, heading="Original heading",
        structural_metadata={"offsets": [10, 50]},
    )
    return RetrievedEvidence(
        evidence_id=str(source.chunk_id), text=text, rank=rank,
        passages=(SourcePassage(source=source, text=text),), score=score,
    )


def ranking(*ids):
    return tuple(chunk(identity, rank) for rank, identity in enumerate(ids, 1))


def ids(result):
    return [UUID(e.evidence_id).int for e in result.evidence]


def test_calculation_shared_and_unique_candidates():
    result = reciprocal_rank_fusion([ranking(1, 2), ranking(2, 3)])
    assert ids(result) == [2, 1, 3]
    assert [e.score.value for e in result.evidence] == pytest.approx([
        1 / 62 + 1 / 61, 1 / 61, 1 / 62,
    ])
    assert result.strategy_id == "reciprocal_rank_fusion"
    assert result.metadata == {"k": 60, "weighting": "equal", "ranking_count": 2}
    assert all(e.score.score_type == "rrf" and e.score.direction == "higher_is_better"
               for e in result.evidence)


@pytest.mark.parametrize("first,second,expected,values", [
    ((1, 2), (1, 2), [1, 2], [2 / 61, 2 / 62]),
    ((2, 1), (1, 2), [1, 2], [1 / 61 + 1 / 62] * 2),
    ((3, 4), (1, 2), [1, 3, 2, 4], [1 / 61, 1 / 61, 1 / 62, 1 / 62]),
    ((), (), [], []),
    ((), (2, 1), [2, 1], [1 / 61, 1 / 62]),
    ((2, 1), (), [2, 1], [1 / 61, 1 / 62]),
])
def test_rankings(first, second, expected, values):
    result = reciprocal_rank_fusion([ranking(*first), ranking(*second)])
    assert ids(result) == expected
    assert [e.score.value for e in result.evidence] == pytest.approx(values)
    assert [e.rank for e in result.evidence] == list(range(1, len(expected) + 1))


def test_no_rankings_and_custom_configuration():
    assert reciprocal_rank_fusion([]).evidence == ()
    result = reciprocal_rank_fusion([ranking(2, 1), ranking(1, 2)], k=1, top_k=1)
    assert ids(result) == [1]
    assert result.evidence[0].score.value == pytest.approx(1 / 2 + 1 / 3)


def test_limit_after_fusion_can_promote_lower_component_candidate():
    result = reciprocal_rank_fusion([ranking(1, 3), ranking(2, 3)], top_k=1)
    assert ids(result) == [3]
    assert result.evidence[0].score.value == pytest.approx(2 / 62)


def test_ties_and_component_permutations_are_deterministic():
    lists = [ranking(3, 2, 1), ranking(1, 2, 3), ranking(2, 3, 1)]
    assert reciprocal_rank_fusion(lists) == reciprocal_rank_fusion(list(reversed(lists)))
    assert ids(reciprocal_rank_fusion([ranking(2, 1), ranking(1, 2)])) == [1, 2]


def test_provenance_and_input_immutability():
    lists = [list(ranking(1, 2)), list(ranking(2, 1))]
    before = deepcopy(lists)
    result = reciprocal_rank_fusion(lists)
    assert lists == before
    for e in result.evidence:
        original = before[0][UUID(e.evidence_id).int - 1]
        assert e.text == original.text and e.passages == original.passages
    result.evidence[0].passages[0].source.structural_metadata["offsets"].append(999)
    assert lists == before
    assert isinstance(result, StrategyRetrievalResult)


def test_raw_score_scales_and_directions_do_not_affect_fusion():
    cosine = RetrievalScore(value=0.00001, score_type="cosine_distance", direction="lower_is_better")
    lexical = RetrievalScore(value=999999, score_type="ts_rank", direction="higher_is_better")
    plain = [ranking(1, 2), ranking(2, 1)]
    scored = [[replace(e, score=s) for e in items] for items, s in zip(plain, (cosine, lexical))]
    assert reciprocal_rank_fusion(scored) == reciprocal_rank_fusion(plain)


@pytest.mark.parametrize("value", [0, -1, True, False, 1.5, "60", None])
def test_invalid_k(value):
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], k=value)


@pytest.mark.parametrize("value", [0, 101, -1, True, 1.5, "5", None])
def test_invalid_top_k(value):
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], top_k=value)


@pytest.mark.parametrize("rankings", [None, "text", [None], ["text"], [[None]], [[chunk(1, 2)]]])
def test_malformed_rankings(rankings):
    with pytest.raises(ValueError):
        reciprocal_rank_fusion(rankings)


def test_duplicate_within_list_rejected_even_below_limit():
    with pytest.raises(ValueError, match="duplicate"):
        reciprocal_rank_fusion([ranking(1, 2, 2)], top_k=1)


@pytest.mark.parametrize("field,value", [
    ("document_id", UUID(int=999)), ("document_version_id", UUID(int=999)),
    ("document_title", "Changed"), ("original_filename", "changed.txt"),
    ("version_number", 4), ("chunk_ordinal", 9), ("page_number", 9),
    ("paragraph_number", 9), ("heading", "Changed"),
    ("structural_metadata", {"offsets": [9]}),
])
def test_conflicting_provenance_rejected(field, value):
    original = chunk(1)
    passage = original.passages[0]
    changed = replace(original, passages=(replace(passage, source=replace(passage.source, **{field: value})),))
    with pytest.raises(ValueError, match="conflicting"):
        reciprocal_rank_fusion([[original], [changed]])


def test_conflicting_original_text_rejected():
    original = chunk(1)
    changed = replace(original, text="Changed", passages=(replace(original.passages[0], text="Changed"),))
    with pytest.raises(ValueError, match="conflicting"):
        reciprocal_rank_fusion([[original], [changed]])


@pytest.mark.parametrize("change", [
    {"evidence_id": "concept:1"}, {"evidence_id": str(UUID(int=2))},
    {"text": "Reconstructed text"},
    {"passages": (chunk(1).passages[0], chunk(2).passages[0])},
])
def test_nonoriginal_candidates_rejected(change):
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([[replace(chunk(1), **change)]])
