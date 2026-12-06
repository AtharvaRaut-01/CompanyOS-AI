"""Internal retrieval contracts; these are not API request/response schemas.

Only trusted server code may construct requests with a freshly authenticated User.
Dataclass validation does not authenticate that user or authorize any evidence.
No strategy implementation or query execution is introduced here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import User
from app.services.document_retrieval import DEFAULT_TOP_K, MAX_TOP_K, RetrievalSource


@dataclass(frozen=True, kw_only=True)
class RetrievalRequest:
    """The user must come from server authentication, never client role/ID input.

    Strategy-specific validated configuration belongs on the strategy instance;
    it must never override this user or the authorization/lifecycle predicates.
    """

    query: str
    user: User
    top_k: int = DEFAULT_TOP_K

    def __post_init__(self) -> None:
        if not isinstance(self.query, str) or not self.query.strip():
            raise ValueError("query must contain text")
        if not isinstance(self.user, User) or not isinstance(self.user.id, UUID):
            raise ValueError("user must be a server-resolved User with an identity")
        if type(self.top_k) is not int or not 1 <= self.top_k <= MAX_TOP_K:
            raise ValueError(f"top_k must be an integer between 1 and {MAX_TOP_K}")


@dataclass(frozen=True, kw_only=True)
class RetrievalScore:
    """A strategy-local score, never implicitly comparable across score types.

    Even matching types may require matching model/configuration for comparison.
    No ordering or automatic score normalization is defined by this contract.
    """

    value: float
    score_type: str
    direction: Literal["higher_is_better", "lower_is_better"]

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, (int, float)) or not isfinite(self.value):
            raise ValueError("score must be a finite number")
        if not self.score_type.strip():
            raise ValueError("score_type must be explicit")
        if self.direction not in ("higher_is_better", "lower_is_better"):
            raise ValueError("score direction must be explicit")


@dataclass(frozen=True, kw_only=True)
class SourcePassage:
    """Original passage text and existing chunk-level provenance, not a citation grant."""

    source: RetrievalSource
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.source, RetrievalSource):
            raise ValueError("source must identify an original document passage")
        if not isinstance(self.text, str):
            raise ValueError("source passage text must be a string")


@dataclass(frozen=True, kw_only=True)
class RetrievedEvidence:
    """Candidate evidence backed by one or more independently authorized passages.

    For a chunk, evidence_id is its chunk UUID string. Derived evidence must use
    a stable, namespaced ID tied to its source versions and retain ALL supporting
    passages. Its own ID does not substitute for chunk provenance or authorize a
    citation. Every passage must pass candidate-query filtering before emission.
    """

    evidence_id: str
    text: str
    rank: int
    passages: tuple[SourcePassage, ...]
    score: RetrievalScore | None = None

    def __post_init__(self) -> None:
        if not self.evidence_id.strip() or not isinstance(self.text, str):
            raise ValueError("evidence must have an ID and text string")
        if type(self.rank) is not int or self.rank < 1:
            raise ValueError("rank must be a positive one-based integer")
        if not isinstance(self.passages, tuple) or not self.passages or not all(isinstance(p, SourcePassage) for p in self.passages):
            raise ValueError("evidence requires a tuple of original source passages")
        ids = [p.source.chunk_id for p in self.passages]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate source passage IDs")


@dataclass(frozen=True, kw_only=True)
class StrategyRetrievalResult:
    """Ranked retrieved candidates, NOT evidence supplied to a generation model.

    Consumers separately select supplied evidence and record its original source
    dependencies, validate citations, and revalidate authorization before commit.
    Metadata is optional diagnostic data, never an authorization decision.
    """

    strategy_id: str
    evidence: tuple[RetrievedEvidence, ...]
    metadata: Mapping[str, object] | None = None

    def __post_init__(self) -> None:
        if not self.strategy_id.strip():
            raise ValueError("strategy_id must not be empty")
        if not isinstance(self.evidence, tuple):
            raise ValueError("evidence must be a ranked tuple")
        if tuple(item.rank for item in self.evidence) != tuple(range(1, len(self.evidence) + 1)):
            raise ValueError("evidence must be ordered with contiguous one-based ranks")
        ids = [item.evidence_id for item in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence IDs")


class RetrievalStrategy(Protocol):
    """Structural interface for future trusted, permission-filtered strategies.

    Implementations must apply role, soft-deletion, active-version, extraction
    and embedding readiness/model compatibility predicates INSIDE candidate
    selection queries before ranking/LIMIT, including every supporting passage.
    Return at most request.top_k candidates with deterministic tie handling.
    Instance configuration must be server-validated. This Protocol cannot prove
    SQL authorization: each implementation needs security integration tests.
    """

    def retrieve(
        self, session: Session, *, request: RetrievalRequest
    ) -> StrategyRetrievalResult: ...
