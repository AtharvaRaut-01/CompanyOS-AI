"""Small, deterministic RAG evaluation helpers; not used in production requests."""

from __future__ import annotations

from dataclasses import dataclass
import re
from math import ceil
from statistics import fmean, median
from typing import Sequence


@dataclass(frozen=True)
class RetrievalCaseResult:
    query_id: str
    retrieved_ids: tuple[str, ...]
    relevant_ids: frozenset[str]
    latency_ms: float


def retrieval_metrics(cases: Sequence[RetrievalCaseResult], *, k: int) -> dict[str, float | int]:
    if k < 1:
        raise ValueError("k must be positive")
    if not cases:
        raise ValueError("at least one evaluation case is required")
    recalls: list[float] = []
    precisions: list[float] = []
    reciprocal_ranks: list[float] = []
    successes: list[float] = []
    for case in cases:
        top = case.retrieved_ids[:k]
        hits = sum(item in case.relevant_ids for item in top)
        recalls.append(hits / len(case.relevant_ids) if case.relevant_ids else 0.0)
        precisions.append(hits / k)
        rank = next(
            (index for index, item in enumerate(top, 1) if item in case.relevant_ids),
            None,
        )
        reciprocal_ranks.append(1 / rank if rank else 0.0)
        successes.append(float(hits > 0))
    latencies = [case.latency_ms for case in cases]
    return {
        "query_count": len(cases),
        "recall_at_k": fmean(recalls),
        "precision_at_k": fmean(precisions),
        "mrr_at_k": fmean(reciprocal_ranks),
        "retrieval_success_rate": fmean(successes),
        "mean_latency_ms": fmean(latencies),
        "median_latency_ms": median(latencies),
        "p95_latency_ms": sorted(latencies)[ceil(0.95 * len(latencies)) - 1],
    }


def unsupported_numbers(answer: str, cited_texts: Sequence[str]) -> set[str]:
    """Offline review flag for literal numeric claims. Units and entailment require review."""
    pattern = r"(?<!\w)\d+(?:[.,]\d+)*(?!\w)"
    evidence_numbers = set(re.findall(pattern, " ".join(cited_texts)))
    return set(re.findall(pattern, answer)) - evidence_numbers


@dataclass(frozen=True)
class AnswerCase:
    answer: str
    cited_ids: tuple[str, ...]
    relevant_ids: frozenset[str]
    required_facts: tuple[str, ...] = ()
    unsupported_markers: tuple[str, ...] = ()
    should_abstain: bool = False
    did_abstain: bool = False
    should_report_conflict: bool = False


def evaluate_answer(case: AnswerCase) -> dict[str, bool | float]:
    """Evaluate explicit fixture expectations, not open-ended semantic truth."""
    answer = case.answer.casefold()
    citation_hits = sum(item in case.relevant_ids for item in case.cited_ids)
    citation_precision = citation_hits / len(case.cited_ids) if case.cited_ids else 0.0
    citation_recall = citation_hits / len(case.relevant_ids) if case.relevant_ids else 0.0
    return {
        "required_facts_present": all(
            fact.casefold() in answer for fact in case.required_facts
        ),
        "unsupported_markers_absent": all(
            marker.casefold() not in answer for marker in case.unsupported_markers
        ),
        "citations_correct": (
            bool(case.cited_ids)
            and citation_hits == len(case.cited_ids)
            and citation_recall == 1.0
        ),
        "abstention_correct": case.should_abstain == case.did_abstain,
        "conflict_reported": not case.should_report_conflict or "conflict" in answer or "differ" in answer,
        "citation_precision": citation_precision,
        "citation_recall": citation_recall,
    }
