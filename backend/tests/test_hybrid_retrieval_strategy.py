from copy import deepcopy
from dataclasses import replace
from unittest.mock import Mock, patch
from uuid import UUID

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services.embedding_service import EmbeddingServiceError
from app.services.hybrid_retrieval_strategy import HybridConfig, HybridRetrievalStrategy
from app.services.retrieval_contracts import RetrievalRequest, StrategyRetrievalResult
from test_reciprocal_rank_fusion import ranking


@pytest.fixture
def setup():
    strategy = HybridRetrievalStrategy(config=HybridConfig(vector_depth=3, lexical_depth=2))
    request = RetrievalRequest(user=User(id=UUID(int=99)), query=" Exact Query ", top_k=1)
    with Session() as session, patch("app.services.hybrid_retrieval_strategy.current_retrieval_user",
                                     return_value=request.user), patch(
            "app.services.hybrid_retrieval_strategy.revalidate_sources") as validate, patch.object(
            session, "scalar", return_value=Role(name="employee")):
        yield strategy, session, request, validate


@pytest.mark.parametrize("vector,lexical,expected", [
    ((1, 3), (2, 3), (3,)), ((2,), (1,), (1,)), ((), (), ()),
    ((2,), (), (2,)), ((), (3,), (3,)),
])
def test_orchestrates(setup, vector, lexical, expected):
    strategy, session, request, validate = setup
    calls = []
    inputs = []
    for child, pool in ((strategy.vector, vector), (strategy.lexical, lexical)):
        result = StrategyRetrievalResult(strategy_id=child.strategy_id, evidence=ranking(*pool))
        inputs.append(result)
        def retrieve(db, *, request, result=result):
            calls.append((db, request, result.strategy_id))
            return result
        child.retrieve = retrieve
    before = deepcopy(inputs)
    output = strategy.retrieve(session, request=request)
    assert output.strategy_id == "hybrid_vector_lexical_rrf"
    assert [(r.top_k, name) for _, r, name in calls] == [
        (3, strategy.vector.strategy_id), (2, strategy.lexical.strategy_id)]
    assert all(db is session and r.user is request.user and r.query == request.query for db, r, _ in calls)
    assert tuple(UUID(e.evidence_id).int for e in output.evidence) == expected
    for rank, item in enumerate(output.evidence, 1):
        assert item.rank == rank and item.score.direction == "higher_is_better"
        original = next(e for result in before for e in result.evidence if e.evidence_id == item.evidence_id)
        assert item.passages == original.passages and item.text == original.text
    assert inputs == before
    validate.assert_called_once()


def test_depth_expands_to_final_limit(setup):
    strategy, session, request, _ = setup
    for child in (strategy.vector, strategy.lexical):
        child.retrieve = Mock(return_value=StrategyRetrievalResult(strategy_id=child.strategy_id, evidence=()))
    strategy.retrieve(session, request=replace(request, top_k=100))
    for child in (strategy.vector, strategy.lexical):
        assert child.retrieve.call_args.kwargs["request"].top_k == 100


@pytest.mark.parametrize("options", [dict(vector_depth=0), dict(lexical_depth=101),
                                    dict(lexical_depth=True), dict(k=0), dict(k=1.5)])
def test_invalid_config(options):
    with pytest.raises(ValueError):
        HybridConfig(**options)


def test_failures_propagate(setup):
    strategy, session, request, _ = setup
    strategy.vector.retrieve = Mock(side_effect=EmbeddingServiceError("error", "failed", retriable=False))
    strategy.lexical.retrieve = Mock(side_effect=OperationalError("select", {}, Exception()))
    with pytest.raises(EmbeddingServiceError):
        strategy.retrieve(session, request=request)
    strategy.lexical.retrieve.assert_not_called()
    strategy.vector.retrieve = Mock(return_value=StrategyRetrievalResult(strategy_id=strategy.vector.strategy_id, evidence=()))
    with pytest.raises(OperationalError):
        strategy.retrieve(session, request=request)


@pytest.mark.parametrize("bad", [None, StrategyRetrievalResult(strategy_id="wrong", evidence=()),
                                 StrategyRetrievalResult(strategy_id="exact_pgvector_cosine", evidence=ranking(1,2,3,4))])
def test_bad_result(setup, bad):
    strategy, session, request, _ = setup
    strategy.vector.retrieve = Mock(return_value=bad)
    with pytest.raises(ValueError, match="invalid child"):
        strategy.retrieve(session, request=request)


def test_conflicting_provenance(setup):
    strategy, session, request, _ = setup
    first, = ranking(1)
    passage, = first.passages
    changed = replace(first, passages=(replace(passage, source=replace(passage.source, heading="Other")),))
    for child, candidate in ((strategy.vector, first), (strategy.lexical, changed)):
        child.retrieve = Mock(return_value=StrategyRetrievalResult(strategy_id=child.strategy_id, evidence=(candidate,)))
    with pytest.raises(ValueError, match="conflicting"):
        strategy.retrieve(session, request=request)
