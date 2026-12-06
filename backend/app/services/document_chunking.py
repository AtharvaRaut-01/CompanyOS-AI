from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.config import Settings, get_settings
from app.services.document_extraction import ExtractedLocation, ExtractionResult


TokenCounter = Callable[[str], int]
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class DocumentChunkData:
    ordinal: int
    text: str
    token_count: int
    page_number: int | None
    paragraph_number: int | None
    heading: str | None
    structural_metadata: dict[str, object]


@dataclass(frozen=True)
class _Atom:
    text: str
    token_count: int
    location: ExtractedLocation
    join_without_space: bool = False


@dataclass(frozen=True)
class _ChunkSpan:
    start: int
    end: int
    text: str
    token_count: int
    prefix_atoms: tuple[_Atom, ...] = ()


def chunk_extraction(
    result: ExtractionResult,
    token_counter: TokenCounter,
    *,
    settings: Settings | None = None,
) -> list[DocumentChunkData]:
    current_settings = settings or get_settings()
    if result.status != "complete" or not result.text.strip():
        return []

    locations: Sequence[ExtractedLocation] = result.locations or (
        ExtractedLocation(text=result.text),
    )
    atom_limit = min(
        current_settings.DOCUMENT_CHUNK_MAX_TOKENS,
        current_settings.DOCUMENT_CHUNK_TARGET_TOKENS,
    )
    atoms: list[_Atom] = []
    for location in locations:
        atoms.extend(
            _location_atoms(
                location,
                token_counter,
                maximum_tokens=atom_limit,
            )
        )

    if not atoms:
        return []

    spans = _build_spans(atoms, token_counter, current_settings)
    if len(spans) > 1 and spans[-1].token_count < current_settings.DOCUMENT_CHUNK_MIN_TOKENS:
        previous_span = spans[-2]
        merged_text = _join_atoms(
            (
                *previous_span.prefix_atoms,
                *atoms[previous_span.start : spans[-1].end],
            )
        )
        merged_token_count = token_counter(merged_text)
        if merged_token_count <= current_settings.DOCUMENT_CHUNK_MAX_TOKENS:
            spans[-2:] = [
                _ChunkSpan(
                    start=previous_span.start,
                    end=spans[-1].end,
                    text=merged_text,
                    token_count=merged_token_count,
                    prefix_atoms=previous_span.prefix_atoms,
                )
            ]

    chunks: list[DocumentChunkData] = []
    for ordinal, span in enumerate(spans):
        source_atoms = [
            *span.prefix_atoms,
            *atoms[span.start : span.end],
        ]
        source_locations = _unique_source_locations(source_atoms)
        headings = {atom.location.heading for atom in source_atoms}
        chunk_heading = (
            next(iter(headings))
            if len(headings) == 1 and None not in headings
            else None
        )
        first_location = source_atoms[0].location
        chunks.append(
            DocumentChunkData(
                ordinal=ordinal,
                text=span.text,
                token_count=span.token_count,
                page_number=first_location.page_number,
                paragraph_number=first_location.paragraph_number,
                heading=chunk_heading,
                structural_metadata={
                    "source_locations": source_locations,
                },
            )
        )
    return chunks


def _location_atoms(
    location: ExtractedLocation,
    token_counter: TokenCounter,
    *,
    maximum_tokens: int,
) -> list[_Atom]:
    text = location.text.strip()
    if not text:
        return []

    atoms: list[_Atom] = []
    for sentence in _SENTENCE_BOUNDARY.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        sentence_tokens = token_counter(sentence)
        if sentence_tokens <= maximum_tokens:
            atoms.append(_Atom(sentence, sentence_tokens, location))
            continue
        atoms.extend(
            _split_oversized_text(
                sentence,
                location,
                token_counter,
                maximum_tokens,
            )
        )
    return atoms


def _split_oversized_text(
    text: str,
    location: ExtractedLocation,
    token_counter: TokenCounter,
    maximum_tokens: int,
) -> list[_Atom]:
    words = text.split()
    if not words:
        return []

    atoms: list[_Atom] = []
    word_start = 0
    while word_start < len(words):
        low = word_start + 1
        high = len(words)
        best_end = word_start
        while low <= high:
            middle = (low + high) // 2
            candidate = " ".join(words[word_start:middle])
            if token_counter(candidate) <= maximum_tokens:
                best_end = middle
                low = middle + 1
            else:
                high = middle - 1

        if best_end == word_start:
            word = words[word_start]
            left = 0
            while left < len(word):
                low = left + 1
                high = len(word)
                best_end_character = left
                while low <= high:
                    middle = (low + high) // 2
                    if token_counter(word[left:middle]) <= maximum_tokens:
                        best_end_character = middle
                        low = middle + 1
                    else:
                        high = middle - 1
                if best_end_character == left:
                    raise ValueError(
                        "A single character exceeds the configured token limit."
                    )
                fragment = word[left:best_end_character]
                atoms.append(
                    _Atom(
                        fragment,
                        token_counter(fragment),
                        location,
                        join_without_space=left > 0,
                    )
                )
                left = best_end_character
            word_start += 1
            continue

        fragment = " ".join(words[word_start:best_end])
        atoms.append(_Atom(fragment, token_counter(fragment), location))
        word_start = best_end
    return atoms


def _build_spans(
    atoms: Sequence[_Atom],
    token_counter: TokenCounter,
    settings: Settings,
) -> list[_ChunkSpan]:
    spans: list[_ChunkSpan] = []
    start = 0
    prefix_atoms: tuple[_Atom, ...] = ()
    while start < len(atoms):
        end = start
        estimated_tokens = (
            token_counter(_join_atoms(prefix_atoms)) if prefix_atoms else 0
        )
        while end < len(atoms):
            next_tokens = estimated_tokens + atoms[end].token_count
            if end > start and (
                next_tokens > settings.DOCUMENT_CHUNK_TARGET_TOKENS
                and estimated_tokens >= settings.DOCUMENT_CHUNK_MIN_TOKENS
            ):
                break
            if next_tokens > settings.DOCUMENT_CHUNK_MAX_TOKENS and end > start:
                break
            estimated_tokens = next_tokens
            end += 1
            if estimated_tokens >= settings.DOCUMENT_CHUNK_TARGET_TOKENS:
                break
        if end == start:
            raise ValueError("Chunking could not advance past the current source segment.")

        spans.extend(
            _validated_spans(
                atoms,
                start,
                end,
                token_counter,
                settings.DOCUMENT_CHUNK_MAX_TOKENS,
                prefix_atoms=prefix_atoms,
            )
        )
        if end == len(atoms):
            break

        last_span = spans[-1]
        previous_atoms = (
            *last_span.prefix_atoms,
            *atoms[last_span.start : last_span.end],
        )
        prefix_atoms = _select_overlap_suffix(
            previous_atoms,
            atoms[end],
            token_counter,
            settings.DOCUMENT_CHUNK_OVERLAP_TOKENS,
            settings.DOCUMENT_CHUNK_MAX_TOKENS,
        )
        start = end
    return spans


def _select_overlap_suffix(
    source_atoms: Sequence[_Atom],
    next_atom: _Atom,
    token_counter: TokenCounter,
    overlap_limit: int,
    maximum_tokens: int,
) -> tuple[_Atom, ...]:
    if overlap_limit <= 0 or not source_atoms:
        return ()

    selected: list[_Atom] = []
    for atom in reversed(source_atoms):
        candidate = [atom, *selected]
        if _overlap_fits(candidate, next_atom, token_counter, overlap_limit, maximum_tokens):
            selected = candidate
            continue

        partial = _largest_fitting_atom_suffix(
            atom,
            selected,
            next_atom,
            token_counter,
            overlap_limit,
            maximum_tokens,
        )
        if partial is not None:
            selected.insert(0, partial)
        break

    return tuple(selected)


def _largest_fitting_atom_suffix(
    atom: _Atom,
    selected: Sequence[_Atom],
    next_atom: _Atom,
    token_counter: TokenCounter,
    overlap_limit: int,
    maximum_tokens: int,
) -> _Atom | None:
    words = atom.text.split()
    if not words:
        return None

    low = 1
    high = len(words)
    best: _Atom | None = None
    while low <= high:
        word_count = (low + high) // 2
        suffix = _Atom(
            text=" ".join(words[-word_count:]),
            token_count=0,
            location=atom.location,
        )
        if _overlap_fits(
            [suffix, *selected],
            next_atom,
            token_counter,
            overlap_limit,
            maximum_tokens,
        ):
            best = suffix
            low = word_count + 1
        else:
            high = word_count - 1

    if best is not None or len(words) > 1:
        return best

    word = words[0]
    low = 1
    high = len(word)
    while low <= high:
        character_count = (low + high) // 2
        suffix = _Atom(
            text=word[-character_count:],
            token_count=0,
            location=atom.location,
        )
        if _overlap_fits(
            [suffix, *selected],
            next_atom,
            token_counter,
            overlap_limit,
            maximum_tokens,
        ):
            best = suffix
            low = character_count + 1
        else:
            high = character_count - 1
    return best


def _overlap_fits(
    overlap_atoms: Sequence[_Atom],
    next_atom: _Atom,
    token_counter: TokenCounter,
    overlap_limit: int,
    maximum_tokens: int,
) -> bool:
    overlap_text = _join_atoms(overlap_atoms)
    if token_counter(overlap_text) > overlap_limit:
        return False
    return (
        token_counter(_join_atoms((*overlap_atoms, next_atom)))
        <= maximum_tokens
    )


def _validated_spans(
    atoms: Sequence[_Atom],
    start: int,
    end: int,
    token_counter: TokenCounter,
    maximum_tokens: int,
    *,
    prefix_atoms: Sequence[_Atom] = (),
) -> list[_ChunkSpan]:
    text = _join_atoms((*prefix_atoms, *atoms[start:end]))
    token_count = token_counter(text)
    if token_count <= maximum_tokens:
        return [
            _ChunkSpan(
                start,
                end,
                text,
                token_count,
                prefix_atoms=tuple(prefix_atoms),
            )
        ]
    if end - start <= 1:
        raise ValueError("A source segment exceeds the configured token limit.")
    middle = start + (end - start) // 2
    return _validated_spans(
        atoms,
        start,
        middle,
        token_counter,
        maximum_tokens,
        prefix_atoms=prefix_atoms,
    ) + _validated_spans(
        atoms,
        middle,
        end,
        token_counter,
        maximum_tokens,
    )


def _join_atoms(atoms: Sequence[_Atom]) -> str:
    pieces: list[str] = []
    previous_location: ExtractedLocation | None = None
    for atom in atoms:
        separator = (
            ""
            if atom.join_without_space
            else " "
            if previous_location == atom.location
            else "\n\n"
        )
        if pieces:
            pieces.append(separator)
        pieces.append(atom.text)
        previous_location = atom.location
    return "".join(pieces)


def _unique_source_locations(atoms: Sequence[_Atom]) -> list[dict[str, object]]:
    source_locations: list[dict[str, object]] = []
    for atom in atoms:
        location = atom.location
        source: dict[str, object] = {
            "page_number": location.page_number,
            "paragraph_number": location.paragraph_number,
            "heading": location.heading,
            "structural_metadata": location.structural_metadata,
        }
        if source not in source_locations:
            source_locations.append(source)
    return source_locations
