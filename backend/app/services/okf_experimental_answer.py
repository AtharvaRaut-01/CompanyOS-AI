"""Transient, deterministic context/answer boundary. Never writes to chat history."""
from dataclasses import asdict, dataclass, field
import json
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.models import User
from app.services.benchmark_runner import mock_generation
from app.services.grounded_vector_evidence import (
    INSUFFICIENT_EVIDENCE_RESPONSE, cited_vector_evidence, prepare_vector_evidence,
    vector_citation_payload,
)
from app.services.okf_rank_fusion import Dependency
from app.services.retrieval_contracts import RetrievalRequest
from app.services.retrieval_revalidation import RetrievalAuthorizationError

MAX_EVIDENCE_CHARACTERS = 16_000


def bounded_context(ranking):
    """Same whole-passage prefix and escaped JSON budget for control and experiment."""
    usable, prompt = prepare_vector_evidence(ranking.final.evidence)
    size = 2  # JSON list brackets
    count = 0
    for item in prompt[:5]:
        encoded = json.dumps(asdict(item), ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e")
        next_size = size + (2 if count else 0) + len(encoded)
        if next_size > MAX_EVIDENCE_CHARACTERS:
            break
        count += 1
        size = next_size
    return usable[:count], prompt[:count], size


@dataclass(frozen=True)
class ResponseProvenance:
    retrieved: tuple[str, ...]
    supplied: tuple[str, ...]
    cited: tuple[str, ...]
    dependencies: tuple[Dependency, ...] = field(repr=False)


@dataclass(frozen=True)
class OfflineAnswer:
    answer: str
    citations: tuple[dict, ...]
    provenance: ResponseProvenance | None = field(default=None, repr=False)

    def public(self):
        return {"answer": self.answer, "citations": list(self.citations)}


def run_offline_answer(factory, experiment, *, user_id: UUID, auth_version: int, top_k=5):
    """Caller supplies a fresh-session factory and an already authenticated identity.

    Three *owned* read transactions. Each closes before the next stage. The only
    generator here is the existing offline mock. No history, persistence or route.
    """
    abstain = OfflineAnswer(INSUFFICIENT_EVIDENCE_RESPONSE, ())
    def request(session):
        user = session.get(User, user_id)
        if user is None or user.auth_version != auth_version:
            raise RetrievalAuthorizationError("Experimental response unavailable")
        return RetrievalRequest(query=experiment.query.query, user=user, top_k=top_k)

    try:
        with factory() as session:
            ranked = experiment.retrieve(session, request=request(session))
        with factory() as session:
            ready = experiment.refresh(session, request=request(session), previous=ranked)
            supplied, prompt, _ = bounded_context(ready.ranking)
        if not prompt:
            return abstain
        generated = mock_generation(experiment.query.query, prompt)
        if not isinstance(generated.answer, str) or not generated.answer.strip():
            return abstain
        with factory() as session:
            checked = experiment.refresh(session, request=request(session), previous=ready)
            if checked.ranking != ready.ranking:
                return abstain
            cited = cited_vector_evidence(supplied, generated.citation_ids)
            if not cited:
                return abstain
            proof = ResponseProvenance(tuple(e.evidence_id for e in checked.ranking.final.evidence),
                                       tuple(e.evidence_id for e in supplied),
                                       tuple(e.evidence_id for e in cited), checked.ranking.paths)
            return OfflineAnswer(generated.answer, tuple(vector_citation_payload(e) for e in cited), proof)
    except (RetrievalAuthorizationError, SQLAlchemyError):
        return abstain
