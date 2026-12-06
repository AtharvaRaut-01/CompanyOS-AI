"""Pure ranking arithmetic. Unjudged is None, never grade zero."""
from __future__ import annotations

from dataclasses import dataclass
from math import log2
from typing import Mapping, Sequence


@dataclass(frozen=True)
class RankingMetrics:
    precision_at_k: float
    judged_precision_at_k: float | None
    recall_at_k: float | None
    reciprocal_rank_at_k: float | None
    hit_at_k: int | None
    dcg_at_k: float
    ndcg_at_k: float | None
    judged_at_k: float
    unjudged_count: int


def ranking_metrics(ranked: Sequence[str], judgments: Mapping[str, int], *, k: int,
                    threshold: int = 2, relevant_total: int | None = None) -> RankingMetrics:
    """One identifier per rank. Conventional precision uses K as denominator.

    The caller must supply a valid *candidate* ranking or an explicitly labeled
    source ranking. Relevant_total defaults to all known positive judgments.
    """
    if type(k) is not int or k < 1 or type(threshold) is not int or threshold not in (1, 2, 3):
        raise ValueError('invalid cutoff or relevance threshold')
    if len(ranked) != len(set(ranked)) or any(not isinstance(x, str) or not x for x in ranked):
        raise ValueError('duplicate or invalid ranked identifiers')
    if any(not isinstance(s, str) or not s or type(g) is not int or g not in (0, 1, 2, 3)
           for s, g in judgments.items()):
        raise ValueError('invalid relevance judgments')
    known = sum(g >= threshold for g in judgments.values()) if relevant_total is None else relevant_total
    if type(known) is not int or known < 0:
        raise ValueError('invalid known relevant total')
    top = ranked[:k]
    grades = [judgments.get(s) for s in top]
    judged = sum(g is not None for g in grades)
    hits = sum(g is not None and g >= threshold for g in grades)
    first = next((i for i, g in enumerate(grades, 1) if g is not None and g >= threshold), None)
    dcg = sum((2**g - 1)/log2(i+1) for i, g in enumerate(grades, 1) if g is not None)
    ideal = sum((2**g - 1)/log2(i+1) for i, g in enumerate(
        sorted(judgments.values(), reverse=True)[:k], 1))
    return RankingMetrics(
        precision_at_k=hits/k,
        judged_precision_at_k=hits/judged if judged else None,
        recall_at_k=hits/known if known else None,
        reciprocal_rank_at_k=(1/first if first else 0.0) if known else None,
        hit_at_k=int(hits > 0) if known else None,
        dcg_at_k=dcg,
        ndcg_at_k=dcg/ideal if ideal else None,
        judged_at_k=judged/k,
        unjudged_count=len(top)-judged,
    )
