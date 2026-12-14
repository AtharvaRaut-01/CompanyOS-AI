"""Internal passage ranking and path dependencies for the offline OKF experiment."""
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from uuid import UUID

from app.services.okf_traversal import GraphEvidence
from app.services.reciprocal_rank_fusion import DEFAULT_RRF_K, reciprocal_rank_fusion
from app.services.retrieval_contracts import RetrievalScore, StrategyRetrievalResult

STRATEGY_ID = "hybrid_or_okf_rrf_v1"


@dataclass(frozen=True)
class SourceBuild:
    document_id: UUID
    version_id: UUID
    build_id: UUID
    fingerprint: str
    publication: datetime


@dataclass(frozen=True)
class Dependency:
    item: GraphEvidence
    seed_chunk: str
    builds: tuple[SourceBuild, ...]
    directions: tuple[str, ...]
    reference_witnesses: tuple[tuple[str, int, int, str], ...] = ()


@dataclass(frozen=True)
class RankOrigin:
    chunk_id: str
    baseline_rank: int | None
    graph_rank: int | None
    graph_contribution: float
    final_rank: int | None


@dataclass(frozen=True)
class Ranking:
    """Private, per-request sidecar includes every graph candidate affecting selection."""
    baseline: StrategyRetrievalResult
    final: StrategyRetrievalResult
    paths: tuple[Dependency, ...] = ()
    origins: tuple[RankOrigin, ...] = ()

    @property
    def dependencies_by_chunk(self) -> dict[str, Dependency]:
        return {p.item.evidence.evidence_id: p for p in self.paths}


def fuse(baseline, paths, *, top_k, weight):
    if weight not in ("half", "equal"):
        raise ValueError("Unsupported graph contribution")
    if not paths:
        return Ranking(baseline, baseline)
    graph = tuple(path.item.evidence for path in paths)
    # Validate both entire lists (also below cutoff), text, provenance and UUIDs
    # with the historical engine. Its equal-weight result is used directly.
    equal = reciprocal_rank_fusion((baseline.evidence, graph), k=DEFAULT_RRF_K, top_k=top_k)
    originals = {e.evidence_id: e for e in (*graph, *baseline.evidence)}
    conventional = {e.evidence_id: e.rank for e in baseline.evidence}
    graph_ranks = {e.evidence_id: e.rank for e in graph}
    scale = Fraction(1, 2) if weight == "half" else Fraction(1)
    bonuses = {key: scale / (DEFAULT_RRF_K + rank) for key, rank in graph_ranks.items()}
    if weight == "equal":
        ranked = equal.evidence
    else:
        scores = {key: bonuses.get(key, 0) + (
            Fraction(1, DEFAULT_RRF_K + conventional[key]) if key in conventional else 0
        ) for key in originals}
        order = sorted(scores, key=lambda key: (-scores[key], UUID(key)))[:top_k]
        ranked = tuple(replace(originals[key], rank=i, score=RetrievalScore(
            value=float(scores[key]), score_type="rrf", direction="higher_is_better"
        )) for i, key in enumerate(order, 1))
    ranks = {item.evidence_id: item.rank for item in ranked}
    origins = tuple(RankOrigin(key, conventional.get(key), graph_ranks.get(key),
                               float(bonuses.get(key, 0)), ranks.get(key))
                    for key in sorted(originals))
    return Ranking(baseline, StrategyRetrievalResult(strategy_id=STRATEGY_ID, evidence=ranked),
                   tuple(paths), origins)
