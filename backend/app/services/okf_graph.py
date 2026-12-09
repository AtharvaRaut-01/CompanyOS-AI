"""Pure structural construction. Only explicit Markdown hierarchy is asserted."""
from dataclasses import dataclass, asdict
import hashlib
import json
import re
from app.services.okf_concepts import Concept, ConceptError, SourceSnapshot, extract_concepts

BUILDER_VERSION = '1.0.0'


@dataclass(frozen=True)
class StructuralEdge:
    source: str
    target: str
    relationship_type: str
    parent_start: int
    child_start: int
    parent_level: int
    child_level: int


@dataclass(frozen=True)
class StructuralGraph:
    fingerprint: str
    concepts: tuple[Concept, ...]
    edges: tuple[StructuralEdge, ...]
    builder_version: str = BUILDER_VERSION


def validate_edges(concepts, edges):
    ids = {c.concept_id for c in concepts}
    adjacency = {key: set() for key in ids}
    seen = set()
    for edge in edges:
        key = (edge.source, edge.target, edge.relationship_type)
        if (edge.relationship_type != 'CONTAINS' or edge.source not in ids or edge.target not in ids
                or edge.source == edge.target or key in seen
                or edge.child_level != edge.parent_level + 1):
            raise ConceptError('invalid_structural_edge')
        seen.add(key)
        adjacency[edge.source].add(edge.target)
    # Iterative DFS: bounded by the extractor's concept limit, no recursion limit issue.
    done = set()
    for root in ids:
        stack = [(root, False)]
        active = set()
        while stack:
            node, leaving = stack.pop()
            if leaving:
                active.remove(node); done.add(node)
            elif node in active:
                raise ConceptError('containment_cycle')
            elif node not in done:
                active.add(node); stack.append((node, True))
                stack.extend((child, False) for child in adjacency[node])


def construct_graph(source: SourceSnapshot, *, role: str) -> StructuralGraph:
    concepts = extract_concepts(source, role=role)
    headings = []
    for concept in concepts:
        if concept.kind != 'Section':
            continue
        for mention in concept.mentions:
            line = source.text[mention.context_start:mention.context_end]
            marker = re.match(r'^ {0,3}(#{1,6})\s+', line)
            headings.append((mention.start, len(marker[1]) if marker else None, concept, mention))
    stack = []
    edges = []
    for start, level, concept, mention in sorted(headings, key=lambda h: h[0]):
        if level is None or len(concept.mentions) != 1:
            stack.clear()  # Unreliable hierarchy or deduplicated occurrence: do not guess.
            continue
        while stack and stack[-1][0] >= level:
            stack.pop()
        if stack and stack[-1][0] + 1 == level:
            parent_level, parent, parent_mention = stack[-1]
            edges.append(StructuralEdge(parent.concept_id, concept.concept_id, 'CONTAINS',
                         parent_mention.start, mention.start, parent_level, level))
        elif level != 1:
            stack.clear()
        stack.append((level, concept, mention))
    edges = tuple(sorted(edges, key=lambda e: (e.source, e.target)))
    validate_edges(concepts, edges)
    payload = dict(builder_version=BUILDER_VERSION, source=asdict(source),
                   concepts=[asdict(c) for c in concepts], edges=[asdict(e) for e in edges])
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                             separators=(',', ':')).encode('utf-8')).hexdigest()
    return StructuralGraph(fingerprint, concepts, edges)
