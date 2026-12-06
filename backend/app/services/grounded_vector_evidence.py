"""Pure, single-source vector evidence mapping shared by chat and benchmarks."""

from __future__ import annotations

from collections.abc import Sequence

from app.services.document_retrieval import RetrievalSource
from app.services.llm_service import GroundedEvidence
from app.services.retrieval_contracts import RetrievedEvidence


INSUFFICIENT_EVIDENCE_RESPONSE = (
    "I couldn't find relevant information in documents you are authorized "
    "to access, so I can't answer this from company documents."
)


def vector_source(result: RetrievedEvidence) -> RetrievalSource:
    """Current vector evidence must identify exactly one original source chunk."""
    (passage,) = result.passages
    source = passage.source
    if result.evidence_id != str(source.chunk_id):
        raise ValueError("Vector evidence ID must identify its source chunk.")
    return source


def prepare_vector_evidence(
    candidates: Sequence[RetrievedEvidence],
) -> tuple[tuple[RetrievedEvidence, ...], tuple[GroundedEvidence, ...]]:
    """Return supplied candidates and the exact prompt evidence, in rank order."""
    supplied: list[RetrievedEvidence] = []
    prompt: list[GroundedEvidence] = []
    for result in candidates:
        source = vector_source(result)
        if not result.text.strip():
            continue
        supplied.append(result)
        prompt.append(GroundedEvidence(
            source_id=str(source.chunk_id),
            document_title=source.document_title,
            text=result.passages[0].text,
            page_number=source.page_number,
            paragraph_number=source.paragraph_number,
            heading=source.heading,
        ))
    return tuple(supplied), tuple(prompt)


def cited_vector_evidence(
    supplied: Sequence[RetrievedEvidence], citation_ids: Sequence[str],
) -> tuple[RetrievedEvidence, ...]:
    """Reject the entire answer for an unknown ID or an empty citation list."""
    by_id = {str(vector_source(result).chunk_id): result for result in supplied}
    if not citation_ids or not set(citation_ids).issubset(by_id):
        return ()
    return tuple(by_id[source_id] for source_id in dict.fromkeys(citation_ids))


def vector_citation_payload(result: RetrievedEvidence) -> dict[str, object]:
    source = vector_source(result)
    return {
        "document_id": str(source.document_id),
        "document_version_id": str(source.document_version_id),
        "chunk_id": str(source.chunk_id),
        "document_title": source.document_title,
        "page_number": source.page_number,
        "paragraph_number": source.paragraph_number,
        "heading": source.heading,
    }
