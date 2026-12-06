"""Non-semantic source alignment; coverage is provenance, never relevance credit."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from app.services.benchmark_dataset import SourcePassageAnnotation


class MappingError(ValueError):
    pass


def normalized(text: str) -> str:
    """Whitespace-only canonicalization; case, punctuation and wording stay exact."""
    return ' '.join(text.split())


def matches(body: str, passage: str) -> list[tuple[int, int]]:
    if not passage:
        return []
    return [(m.start(), m.start() + len(passage))
            for m in re.finditer('(?=' + re.escape(passage) + ')', body)]


@dataclass(frozen=True)
class AlignedSpan:
    status: str
    start: int | None
    end: int | None
    candidate_count: int


def align(body: str, passage: str) -> AlignedSpan:
    candidates = matches(body, normalized(passage))
    if len(candidates) != 1:
        return AlignedSpan('ambiguous' if candidates else 'unmapped', None, None, len(candidates))
    return AlignedSpan('mapped', *candidates[0], 1)


def map_document(*, document_id: str, version: str, original: str, extracted: str,
                 sources: list[SourcePassageAnnotation], chunks: list[dict]) -> dict:
    body = normalized(extracted)
    # TXT-only v1 runner: extraction must be lossless modulo whitespace.
    if body != normalized(original):
        raise MappingError('extraction_alignment_mismatch')
    aligned = {}
    for source in sources:
        if source.document_id != document_id or source.document_version != version or source.provenance != 'synthetic':
            raise MappingError('invalid_source_identity')
        passage = source.text
        if source.span is not None:
            passage = original[source.span.start:source.span.end]
            if source.text is not None and passage != source.text:
                raise MappingError('invalid_source_span')
            # A declared original span disambiguates repetition only after verifying
            # the normalized prefix position and corresponding extracted substring.
            start = len(normalized(original[:source.span.start]))
            if start and original[:source.span.start][-1:].isspace():
                start += 1
            end = start + len(normalized(passage))
            if body[start:end] != normalized(passage):
                raise MappingError('source_span_alignment_mismatch')
            span = AlignedSpan('mapped', start, end, 1)
        else:
            span = align(body, passage or '')
        aligned[source.source_id] = asdict(span)
    records = []
    intervals = {sid: [] for sid in aligned}
    for chunk in chunks:
        span = align(body, chunk['text'])
        overlaps = []
        if span.status == 'mapped':
            for sid, source in aligned.items():
                if source['status'] != 'mapped':
                    continue
                start, end = max(span.start, source['start']), min(span.end, source['end'])
                if end <= start:
                    continue
                size = source['end'] - source['start']
                overlaps.append(dict(source_id=sid, overlap_start=start, overlap_end=end,
                                     overlap_characters=end-start, source_characters=size,
                                     source_coverage=(end-start)/size,
                                     complete_source_coverage=start == source['start'] and end == source['end']))
                intervals[sid].append((start, end))
        records.append({k: v for k, v in chunk.items() if k != 'text'} |
                       dict(dataset_document_id=document_id, dataset_version=version,
                            alignment=asdict(span), source_overlaps=overlaps))
    for sid, source in aligned.items():
        covered, last = 0, -1
        for start, end in sorted(intervals[sid]):
            covered += max(0, end - max(start, last))
            last = max(last, end)
        size = source['end'] - source['start'] if source['status'] == 'mapped' else None
        source.update(covered_characters=covered, source_characters=size,
                      corpus_coverage=covered/size if size else None,
                      complete_corpus_coverage=bool(size and covered == size))
    return dict(dataset_document_id=document_id, dataset_version=version,
                coordinate_system='whitespace-normalized-extracted-text-character-offsets-v1',
                sources=aligned, chunks=records)
