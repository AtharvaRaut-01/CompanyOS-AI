"""Pure fusion of already-authorized original chunk rankings.

This function is NOT an authorization boundary. Callers must enforce SQL access
and lifecycle predicates in every candidate retriever and revalidate sources
before supplying evidence or releasing generated answers.
"""

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from uuid import UUID

from app.services.document_retrieval import DEFAULT_TOP_K, MAX_TOP_K
from app.services.retrieval_contracts import (
    RetrievedEvidence, RetrievalScore, StrategyRetrievalResult,
)


RRF_STRATEGY_ID = "reciprocal_rank_fusion"
DEFAULT_RRF_K = 60


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[RetrievedEvidence]],
    *,
    k: int = DEFAULT_RRF_K,
    top_k: int = DEFAULT_TOP_K,
) -> StrategyRetrievalResult:
    """Fuse independent ordered lists using equal weights and 1/(k + rank).

    Pass strategy results as ``[vector.evidence, lexical.evidence]``. Only
    original single-passage chunks are supported. Ranks must equal one-based
    positions; malformed candidates, within-list duplicates and conflicting
    text/provenance raise ValueError, including candidates below final top_k.
    Raw component scores never enter fusion. Exact rational accumulation makes
    mathematical ties independent of list order; UUID ascending breaks ties.
    Output passages are copied so mutable source metadata is not shared with
    inputs. Component scores/ranks remain available on the untouched inputs.
    """
    if type(k) is not int or k <= 0:
        raise ValueError("k must be a positive integer")
    if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f"top_k must be an integer between 1 and {MAX_TOP_K}")
    if not isinstance(rankings, Sequence) or isinstance(rankings, (str, bytes)):
        raise ValueError("rankings must be a sequence of ordered evidence lists")

    originals: dict[UUID, RetrievedEvidence] = {}
    scores: dict[UUID, Fraction] = {}
    for ranking in rankings:
        if not isinstance(ranking, Sequence) or isinstance(ranking, (str, bytes)):
            raise ValueError("each ranking must be an ordered evidence sequence")
        seen: set[UUID] = set()
        for position, candidate in enumerate(ranking, 1):
            if not isinstance(candidate, RetrievedEvidence):
                raise ValueError("rankings must contain RetrievedEvidence")
            if type(candidate.rank) is not int or candidate.rank != position:
                raise ValueError("candidate ranks must match one-based positions")
            if len(candidate.passages) != 1:
                raise ValueError("fusion requires original single-passage chunks")
            passage = candidate.passages[0]
            source = passage.source
            if not all(isinstance(value, UUID) for value in (
                source.chunk_id, source.document_id, source.document_version_id,
            )):
                raise ValueError("source identities must be UUIDs")
            try:
                identity = UUID(candidate.evidence_id)
            except (ValueError, TypeError, AttributeError):
                raise ValueError("evidence_id must be the original chunk UUID") from None
            if identity != source.chunk_id or candidate.text != passage.text:
                raise ValueError("evidence must preserve original chunk identity and text")
            if identity in seen:
                raise ValueError("duplicate chunk UUID within a ranking")
            seen.add(identity)
            original = originals.get(identity)
            if original is not None and (
                original.text != candidate.text or original.passages != candidate.passages
            ):
                raise ValueError("conflicting text or provenance for chunk UUID")
            originals.setdefault(identity, candidate)
            scores[identity] = scores.get(identity, Fraction()) + Fraction(1, k + position)

    ordered = sorted(scores, key=lambda identity: (-scores[identity], identity))[:top_k]
    return StrategyRetrievalResult(
        strategy_id=RRF_STRATEGY_ID,
        evidence=tuple(
            replace(
                deepcopy(originals[identity]),
                evidence_id=str(identity),
                rank=rank,
                score=RetrievalScore(
                    value=float(scores[identity]), score_type="rrf",
                    direction="higher_is_better",
                ),
            )
            for rank, identity in enumerate(ordered, 1)
        ),
        metadata={"k": k, "weighting": "equal", "ranking_count": len(rankings)},
    )
