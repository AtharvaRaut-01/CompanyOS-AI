"""Source-grounded dedicated representations, independent from frozen pooling.

No network, persistence hooks or generated summaries. Offsets refer to the exact
extracted Unicode source. A cached vector is not evidence or an authorization.
"""
from dataclasses import asdict, dataclass, field
import re

from app.services.okf_concepts import ConceptError, text_digest, verify_concept
from app.services.okf_graph import construct_graph
from app.services.okf_references import digest
from app.services.okf_semantic import EmbeddingSpec, ConceptVector, float32, normalize, make_embedding, vector_hash

REPRESENTATION_VERSION = '2.0.0'
MAX_INPUT_BYTES = 4096


@dataclass(frozen=True)
class DedicatedSpec(EmbeddingSpec):
    representation_version: str = REPRESENTATION_VERSION
    source_config: dict = field(default_factory=dict)

    def __post_init__(self):
        super().__post_init__()
        if self.representation_version != REPRESENTATION_VERSION:
            raise ConceptError('unsupported_dedicated_representation')
        try:
            source = EmbeddingSpec(**self.source_config)
        except (TypeError, ValueError):
            raise ConceptError('invalid_dedicated_source_config') from None
        if source.model != self.model or source.provider != self.provider:
            raise ConceptError('incompatible_dedicated_source_config')


@dataclass(frozen=True)
class PreparedConcept:
    concept_key: str
    document_id: str
    version_id: str
    concept_hash: str
    provenance_hash: str
    input_hash: str
    text: str
    spans: tuple[tuple[int, int], ...]
    chunk_ids: tuple[str, ...]
    representation_version: str = REPRESENTATION_VERSION


@dataclass(frozen=True)
class DedicatedEmbedding:
    concept_key: str
    provenance_hash: str
    input_hash: str
    config_hash: str
    vector: tuple[float, ...]
    spec: DedicatedSpec


def _paragraphs(text):
    start = None
    offset = 0
    for line in text.splitlines(keepends=True):
        if line.strip() and start is None:
            start = offset
        if not line.strip() and start is not None:
            yield start, offset
            start = None
        offset += len(line)
    if start is not None:
        yield start, len(text)


def _sentences(text, start, end):
    cursor = start
    for boundary in re.finditer(r'(?<=[.!?])[ \t]+|\r?\n', text[start:end]):
        finish = start + boundary.start()
        if text[cursor:finish].strip():
            yield cursor, finish
        cursor = start + boundary.end()
    if text[cursor:end].strip():
        yield cursor, end


def _hierarchy(source, concept, graph):
    bykey = {c.concept_id: c for c in graph.concepts}
    parents = {e.target: e.source for e in graph.edges}
    paths = []
    for mention in concept.mentions:
        headings = [(m.start, c) for c in graph.concepts if c.kind == 'Section' for m in c.mentions if m.start <= mention.start]
        if not headings:
            continue
        candidate = max(headings, key=lambda x: x[0])[1]
        if len(candidate.mentions) != 1:
            continue  # Duplicate headings have no unambiguous verified ancestry.
        labels = []
        while candidate is not None:
            anchor = candidate.mentions[0]
            line = source.text[anchor.context_start:anchor.context_end]
            marker = re.match(r'^ {0,3}(#{1,6})\s+', line)
            if not marker:
                labels = []
                break
            labels.append(candidate.label)
            parent = parents.get(candidate.concept_id)
            if parent is None:
                if len(marker[1]) != 1:
                    labels = []
                break
            candidate = bykey[parent]
        if labels and tuple(reversed(labels)) not in paths:
            paths.append(tuple(reversed(labels)))
    return paths


def prepare_concept(source, concept, *, role):
    verify_concept(concept, source, role=role)
    if not source.chunks or any(not mention.chunk_ids for mention in concept.mentions):
        raise ConceptError('missing_concept_chunk_provenance')
    paragraphs = list(_paragraphs(source.text))
    spans = []
    for mention in concept.mentions:
        start, end = next(((a,b) for a,b in paragraphs if a <= mention.start < mention.end <= b), (mention.context_start, mention.context_end))
        units = list(_sentences(source.text, start, end))
        matching = [i for i,(a,b) in enumerate(units) if a < mention.end and mention.start < b]
        if not matching:
            raise ConceptError('unverifiable_dedicated_passage')
        for index in matching:
            # The preceding original sentence preserves the decision clause that
            # synthetic policy IDs commonly follow; no inferred text is added.
            spans.extend(units[max(0,index-1):index+1])
        if concept.kind == 'Section':
            spans.extend(units[matching[0]+1:matching[0]+2])
            following = next(((a,b) for a,b in paragraphs if a >= mention.context_end and source.text[a:b].strip()), None)
            if following and not re.match(r'\s*(?:#{1,6}\s|SECTION\s)', source.text[following[0]:following[1]]):
                spans.extend(list(_sentences(source.text, *following))[:1])
    merged = []
    for a,b in sorted(set(spans)):
        while a < b and source.text[a].isspace():
            a += 1
        while b > a and source.text[b-1].isspace():
            b -= 1
        if a == b:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b,merged[-1][1]))
        else:
            merged.append((a,b))
    selected_chunks = set()
    passages = []
    seen = set()
    for a,b in merged:
        cursor = a
        for chunk in sorted(source.chunks, key=lambda c:(c.start,c.end,c.chunk_id)):
            if chunk.start >= b or chunk.end <= a:
                continue
            if cursor < chunk.start and source.text[cursor:min(b,chunk.start)].strip():
                raise ConceptError('uncovered_dedicated_source_span')
            cursor = max(cursor,chunk.end)
            selected_chunks.add(chunk.chunk_id)
        if cursor < b and source.text[cursor:b].strip():
            raise ConceptError('uncovered_dedicated_source_span')
        passage = source.text[a:b]
        if passage not in seen:
            passages.append(passage)
            seen.add(passage)
    graph = construct_graph(source, role=role)
    paths = _hierarchy(source,concept,graph)
    title = source.title if source.title in source.text.splitlines() else 'unavailable'
    body = ('Document context: ' + title + '\nVerified section context: ' + ('; '.join(' > '.join(p) for p in paths) if paths else 'unavailable') + '\nOriginal source passages:\n' + '\n\n'.join(passages))
    text = 'title: ' + concept.label + ' | text: ' + body
    if len(text.encode('utf-8')) > MAX_INPUT_BYTES:
        raise ConceptError('dedicated_input_too_long')  # Never silently truncate policy clauses.
    concept_hash = digest(asdict(concept))
    provenance = digest([REPRESENTATION_VERSION, concept_hash, source.text_sha256, merged, sorted(selected_chunks), paths, title])
    return PreparedConcept(concept.concept_id, source.document_id, source.version_id, concept_hash, provenance, text_digest(text), text, tuple(merged), tuple(sorted(selected_chunks)))


def cache_config(prepared, spec):
    spec = DedicatedSpec(**asdict(spec))
    if prepared.representation_version != spec.representation_version or text_digest(prepared.text) != prepared.input_hash:
        raise ConceptError('invalid_dedicated_prepared_input')
    return dict(provider=spec.provider, model=spec.model, model_epoch=spec.revision, dimensions=spec.dimensions, task_type=spec.task_type, stage=spec.stage, input_format=spec.input_format, representation='dedicated-concept', representation_version=spec.representation_version, input_sha256=prepared.input_hash, max_input_utf8_bytes=MAX_INPUT_BYTES, provider_parameters=dict(output_dimensionality=spec.dimensions, vertexai=False, api_version='v1beta'))


def make_dedicated_embedding(prepared, vector, spec):
    cache_config(prepared,spec)
    return DedicatedEmbedding(prepared.concept_key,prepared.provenance_hash,prepared.input_hash,digest(cache_config(prepared,spec)),float32(vector),spec)


def dedicated_vector(source, concept, receipts, *, spec):
    prepared = prepare_concept(source,concept,role='admin')
    receipt = receipts.get(concept.concept_id)
    if not isinstance(receipt,DedicatedEmbedding):
        raise ConceptError('missing_dedicated_embedding')
    config=cache_config(prepared,spec)
    if (receipt.spec != spec or receipt.concept_key != concept.concept_id or receipt.provenance_hash != prepared.provenance_hash or receipt.input_hash != prepared.input_hash or receipt.config_hash != digest(config)):
        raise ConceptError('incompatible_dedicated_embedding')
    dependencies = []
    source_spec = EmbeddingSpec(**spec.source_config)
    for anchor in source.chunks:
        if anchor.chunk_id not in prepared.chunk_ids:
            continue
        chunk = receipts.get(anchor.chunk_id)
        if chunk is None:
            raise ConceptError('missing_source_embedding')
        expected = make_embedding(source,anchor,chunk.vector,source_spec)
        if chunk != expected:
            raise ConceptError('incompatible_source_embedding')
        dependencies.append(dict(chunk_id=anchor.chunk_id,start=anchor.start,end=anchor.end,input_hash=chunk.input_hash,content_hash=anchor.text_sha256,vector_hash=vector_hash(chunk.vector),weight=1,prepared_input_hash=prepared.input_hash,concept_hash=prepared.concept_hash,provenance_hash=prepared.provenance_hash,representation_version=REPRESENTATION_VERSION,dedicated_config=config,dedicated_config_hash=receipt.config_hash))
    vector = float32(normalize(receipt.vector))
    fingerprint = digest([REPRESENTATION_VERSION,prepared.concept_hash,prepared.provenance_hash,asdict(spec),dependencies,vector])
    return ConceptVector(concept.concept_id,vector,fingerprint,'dedicated',tuple(dependencies),())
