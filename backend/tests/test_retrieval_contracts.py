from dataclasses import replace
import uuid

import pytest

from app.models import Role, User
from app.services.document_retrieval import RetrievalSource
from app.services.retrieval_contracts import (
    RetrievedEvidence,
    RetrievalRequest,
    RetrievalScore,
    SourcePassage,
    StrategyRetrievalResult,
)


@pytest.fixture
def user():
    return User(id=uuid.uuid4(), role=Role(name="employee"), is_active=True, is_verified=True)


@pytest.fixture
def passage():
    return SourcePassage(
        source=RetrievalSource(
            document_id=uuid.uuid4(), document_title="Synthetic policy",
            original_filename="policy.txt", document_version_id=uuid.uuid4(),
            version_number=1, chunk_id=uuid.uuid4(), chunk_ordinal=0,
            page_number=None, paragraph_number=2, heading="Leave",
            structural_metadata={"section": "leave"},
        ),
        text="Synthetic employees receive 18 days of leave.",
    )


def evidence(passage, **kwargs):
    return RetrievedEvidence(
        evidence_id=kwargs.pop("evidence_id", str(passage.source.chunk_id)),
        text=passage.text, rank=kwargs.pop("rank", 1), passages=(passage,), **kwargs,
    )


@pytest.mark.parametrize("top_k", [0, 101, True, 1.5])
def test_request_rejects_invalid_candidate_limits(user, top_k):
    with pytest.raises(ValueError):
        RetrievalRequest(query="leave", user=user, top_k=top_k)


def test_request_requires_identity_and_nonblank_query(user):
    for invalid_user in (None, {"role": "admin"}, User()):
        with pytest.raises(ValueError):
            RetrievalRequest(query="leave", user=invalid_user)
    with pytest.raises(ValueError):
        RetrievalRequest(query="  ", user=user)
    request = RetrievalRequest(query=" leave ", user=user)
    assert request.user is user
    assert request.query == " leave "  # No rewriting changes ranking inputs.
    assert request.top_k == 5


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), True])
def test_score_rejects_invalid_numeric_values(value):
    with pytest.raises(ValueError):
        RetrievalScore(value=value, score_type="cosine_distance", direction="lower_is_better")


def test_score_semantics_are_explicit_and_not_orderable():
    cosine = RetrievalScore(value=0.2, score_type="cosine_distance", direction="lower_is_better")
    lexical = RetrievalScore(value=0.2, score_type="ts_rank", direction="higher_is_better")
    assert cosine != lexical
    with pytest.raises(TypeError):
        cosine < lexical
    with pytest.raises(ValueError):
        replace(cosine, direction="unknown")
    with pytest.raises(ValueError):
        replace(cosine, score_type="")


def test_derived_evidence_preserves_multiple_original_passages(passage):
    other = replace(passage, source=replace(
        passage.source, document_id=uuid.uuid4(), document_version_id=uuid.uuid4(),
        chunk_id=uuid.uuid4(), paragraph_number=7,
    ), text="A second original passage.")
    item = RetrievedEvidence(
        evidence_id="concept:synthetic-v1", text="Derived candidate text",
        rank=1, passages=(passage, other),
    )
    assert item.passages[0].source.chunk_id == passage.source.chunk_id
    assert item.passages[1].source.document_version_id == other.source.document_version_id
    assert item.passages[1].source.paragraph_number == 7
    assert item.passages[1].text == "A second original passage."
    assert item.score is None


def test_evidence_cannot_omit_or_duplicate_provenance(passage):
    item = evidence(passage)
    with pytest.raises(ValueError):
        replace(item, passages=())
    with pytest.raises(ValueError):
        replace(item, passages=(passage, passage))
    assert replace(passage, text=" ").text == " "  # Retrieved but not supplied by chat.
    with pytest.raises(ValueError):
        replace(item, rank=0)


def test_result_requires_unique_evidence_and_explicit_rank_order(passage):
    first = evidence(passage)
    second = replace(first, evidence_id="derived:second", rank=2)
    result = StrategyRetrievalResult(strategy_id="synthetic", evidence=(first, second))
    assert result.evidence == (first, second)
    assert result.metadata is None
    for items in ((second, first), (replace(first, rank=2),), (first, replace(second, evidence_id=first.evidence_id))):
        with pytest.raises(ValueError):
            replace(result, evidence=items)
    assert StrategyRetrievalResult(strategy_id="synthetic", evidence=()).evidence == ()


def test_retrieved_candidates_do_not_claim_generation_supply(passage):
    result = StrategyRetrievalResult(strategy_id="synthetic", evidence=(evidence(passage),))
    # Generation still requires an explicit selection/conversion to GroundedEvidence.
    assert not hasattr(result.evidence[0], "was_supplied")
    assert not hasattr(result.evidence[0], "citation_ids")
