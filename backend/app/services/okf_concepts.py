"""Deterministic source-scoped concept candidates. No DB, network or ingestion hooks.

Caller must supply a trusted, current source snapshot and authenticated role.
This pure role check is defense in depth, not server authentication or a live ACL.
Offsets address exact extracted Unicode text, never raw PDF/DOCX byte positions.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import unicodedata

EXTRACTOR_VERSION = '1.0.0'
MAX_SOURCE_CHARACTERS = 1_000_000
MAX_CONCEPTS = 1000
MAX_MENTIONS = 10000
VISIBILITY = {'employee': frozenset({'COMPANY'}),
              'hr': frozenset({'COMPANY', 'HR_ONLY'}),
              'admin': frozenset({'COMPANY', 'HR_ONLY', 'PRIVATE'})}
_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
_SHA = re.compile(r'[0-9a-f]{64}\Z')
_HEADING = re.compile(r'^ {0,3}#{1,6}\s+(?P<label>.+?)(?:\s+#+)?\s*$')
_NUMBERED = re.compile(r'^(?:SECTION\s+\d+(?:\.\d+)*\s*[:.-]\s*|\d+\.\d+\s+)(?P<label>[A-Z].{1,119})$')
_DEFINED = re.compile(r'"(?P<label>[^"\r\n]{2,100})"\s+(?:means|is defined as)\b', re.IGNORECASE)
_IDENTIFIER = re.compile(r'(?<![\w-])[A-Z][A-Z0-9]{1,11}(?:-[A-Z0-9]{1,12})+(?![\w-])')
_ACRONYM = re.compile(r'(?<![\w-])[A-Z]{2,10}(?![\w-])')
_STOP = frozenset({'AND', 'OR', 'NOT', 'MUST', 'SHALL', 'SHOULD', 'MAY', 'THE', 'TRUE',
                   'FALSE', 'NONE', 'SECTION', 'TABLE', 'NOTE', 'WARNING', 'TODO'})


class ConceptError(ValueError):
    """Safe failure without document content in the error message."""


def text_digest(text: str) -> str:
    try:
        return hashlib.sha256(text.encode('utf-8')).hexdigest()
    except UnicodeEncodeError:
        raise ConceptError('source_must_be_valid_unicode') from None


def canonical_label(label: str) -> str:
    return ' '.join(unicodedata.normalize('NFKC', label).casefold().split())


@dataclass(frozen=True)
class ChunkAnchor:
    chunk_id: str
    start: int
    end: int
    text_sha256: str


@dataclass(frozen=True)
class LocationAnchor:
    start: int
    end: int
    page_number: int | None
    paragraph_number: int | None
    heading: str | None


@dataclass(frozen=True)
class SourceSnapshot:
    document_id: str
    version_id: str
    title: str
    visibility: str
    text: str
    text_sha256: str
    chunks: tuple[ChunkAnchor, ...] = ()
    locations: tuple[LocationAnchor, ...] = ()

    def __post_init__(self):
        if (not isinstance(self.document_id, str) or not _ID.fullmatch(self.document_id)
                or not isinstance(self.version_id, str) or not _ID.fullmatch(self.version_id)
                or not isinstance(self.title, str) or not self.title.strip()
                or not isinstance(self.visibility, str) or self.visibility not in VISIBILITY['admin']
                or not isinstance(self.text, str) or not self.text.strip()
                or len(self.text) > MAX_SOURCE_CHARACTERS
                or any(ord(c) < 32 and c not in '\r\n\t' for c in self.text)
                or not isinstance(self.text_sha256, str) or not _SHA.fullmatch(self.text_sha256)
                or text_digest(self.text) != self.text_sha256):
            raise ConceptError('invalid_source_snapshot')
        if not isinstance(self.chunks, tuple) or not all(isinstance(c, ChunkAnchor) for c in self.chunks):
            raise ConceptError('invalid_chunk_anchors')
        for c in self.chunks:
            if (not isinstance(c.chunk_id, str) or not _ID.fullmatch(c.chunk_id)
                    or type(c.start) is not int or type(c.end) is not int
                    or not 0 <= c.start < c.end <= len(self.text)
                    or text_digest(self.text[c.start:c.end]) != c.text_sha256):
                raise ConceptError('unverifiable_chunk_anchor')
        if len({c.chunk_id for c in self.chunks}) != len(self.chunks):
            raise ConceptError('duplicate_chunk_anchor')
        if not isinstance(self.locations, tuple):
            raise ConceptError('invalid_location_anchors')
        for location in self.locations:
            if (not isinstance(location, LocationAnchor) or type(location.start) is not int
                    or type(location.end) is not int or not 0 <= location.start < location.end <= len(self.text)
                    or any(v is not None and (type(v) is not int or v < 1)
                           for v in (location.page_number, location.paragraph_number))
                    or location.heading is not None and not isinstance(location.heading, str)):
                raise ConceptError('invalid_location_anchor')


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    quote: str
    context_start: int
    context_end: int
    line_number: int
    rule: str
    chunk_ids: tuple[str, ...]
    location_indices: tuple[int, ...] = ()


@dataclass(frozen=True)
class Concept:
    concept_id: str
    kind: str
    label: str
    normalized_label: str
    document_id: str
    version_id: str
    visibility: str
    source_text_sha256: str
    mentions: tuple[Mention, ...]
    extractor_version: str = EXTRACTOR_VERSION


def authorize_source(source: SourceSnapshot, role: str) -> None:
    if not isinstance(source, SourceSnapshot) or not isinstance(role, str) or role not in VISIBILITY or source.visibility not in VISIBILITY[role]:
        raise ConceptError('source_not_authorized')


def extract_concepts(source: SourceSnapshot, *, role: str) -> tuple[Concept, ...]:
    """Extract headings, explicit quoted definitions, technical IDs and acronyms.

    Ignores fenced code. No entity inference, alias inference, graph edges or
    cross-document merging. Limits fail closed; no silent partial result.
    """
    authorize_source(source, role)
    grouped: dict[tuple[str, str], list[Mention]] = {}
    labels: dict[tuple[str, str], str] = {}
    offset = 0
    fence = None
    count = 0
    for line_number, raw in enumerate(source.text.splitlines(keepends=True), 1):
        line = raw.rstrip('\r\n')
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence is not None:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(fence[1]) + r',}\s*', line):
                fence = None
            offset += len(raw)
            continue
        if marker:
            fence = (marker[1][0], len(marker[1]))
            offset += len(raw)
            continue
        candidates = []
        heading = _HEADING.fullmatch(line) or _NUMBERED.fullmatch(line)
        if heading:
            candidates.append(('Section', heading.start('label'), heading.end('label'), 'heading'))
        defined = list(_DEFINED.finditer(line))
        for m in defined:
            candidates.append(('Defined Term', m.start('label'), m.end('label'), 'quoted-definition'))
        for m in _IDENTIFIER.finditer(line):
            candidates.append(('Identifier', m.start(), m.end(), 'technical-identifier'))
        for m in _ACRONYM.finditer(line):
            if m[0] not in _STOP and not any(d.start('label') <= m.start() < d.end('label') for d in defined):
                candidates.append(('Acronym', m.start(), m.end(), 'uppercase-acronym'))
        for kind, start, end, rule in candidates:
            while start < end and line[start].isspace():
                start += 1
            while end > start and line[end-1].isspace():
                end -= 1
            quote = line[start:end]
            if not quote:
                continue
            key = (kind, canonical_label(quote))
            a, b = offset + start, offset + end
            mention = Mention(a, b, quote, offset, offset+len(line), line_number, rule,
                              tuple(sorted(c.chunk_id for c in source.chunks if c.start <= a and b <= c.end)),
                              tuple(i for i, loc in enumerate(source.locations) if loc.start <= a and b <= loc.end))
            grouped.setdefault(key, []).append(mention)
            labels.setdefault(key, quote)
            count += 1
            if len(grouped) > MAX_CONCEPTS or count > MAX_MENTIONS:
                raise ConceptError('extraction_limit_exceeded')
        offset += len(raw)
    result = []
    for (kind, normalized), mentions in sorted(grouped.items()):
        payload = [EXTRACTOR_VERSION, source.document_id, source.version_id, source.visibility,
                   source.text_sha256, kind, normalized]
        cid = hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
        result.append(Concept('concepts/'+cid, kind, labels[kind, normalized], normalized,
                              source.document_id, source.version_id, source.visibility,
                              source.text_sha256, tuple(sorted(set(mentions), key=lambda x: (x.start, x.end, x.rule)))))
    return tuple(result)


def verify_concept(concept: Concept, source: SourceSnapshot, *, role: str) -> None:
    """Recompute from the supplied CURRENT snapshot; stale or altered candidates fail."""
    authorize_source(source, role)
    if not isinstance(concept, Concept) or not any(c == concept for c in extract_concepts(source, role=role)):
        raise ConceptError('concept_provenance_mismatch')


def source_from_extraction(result, *, document_id: str, version_id: str, title: str,
                           visibility: str, chunks: tuple[ChunkAnchor, ...] = ()) -> SourceSnapshot:
    """Explicit adapter; does not invoke extraction, access files or install hooks.

    Location offsets refer to result.text. Sequential exact matches disambiguate
    repeated paragraphs; no whitespace normalization or guessed spans are used.
    """
    from app.services.document_extraction import ExtractionResult, ExtractedLocation
    if (not isinstance(result, ExtractionResult) or result.status != 'complete'
            or not isinstance(result.text, str) or not isinstance(result.locations, tuple)
            or not all(isinstance(loc, ExtractedLocation) and isinstance(loc.text, str) for loc in result.locations)):
        raise ConceptError('complete_extraction_required')
    locations = []
    cursor = 0
    for location in result.locations:
        if not location.text:
            continue
        start = result.text.find(location.text, cursor)
        if start < 0:
            raise ConceptError('extraction_location_not_in_source')
        end = start + len(location.text)
        locations.append(LocationAnchor(start, end, location.page_number,
                                        location.paragraph_number, location.heading))
        cursor = end
    return SourceSnapshot(document_id, version_id, title, visibility, result.text,
                          text_digest(result.text), chunks, tuple(locations))
