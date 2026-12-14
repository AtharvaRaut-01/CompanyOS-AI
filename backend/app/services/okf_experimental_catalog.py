"""Development-only source registry. Authorization is resolved anew in PostgreSQL."""
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select, tuple_

from app.models import Document, DocumentChunk, DocumentVersion
from app.models.okf_graph import GraphBuild, GraphConcept
from app.models.okf_reference import ReferenceBatch, ReferenceEdge
from app.services.document_retrieval import _retrieval_conditions
from app.services.okf_concepts import SourceSnapshot
from app.services.okf_rank_fusion import Dependency, SourceBuild
from app.services.okf_references import Reference, resolve_reference


class CatalogUnavailable(ValueError):
    """Safe baseline fallback. Never include source metadata in this exception."""


@dataclass(frozen=True)
class CatalogView:
    sources: tuple[SourceSnapshot, ...]
    builds: dict[str, SourceBuild]


class DevelopmentCatalog:
    """Construct at fixture provisioning time, never from an HTTP request.

    Only IDs are considered before the SQL admission step. No ACL, constructed
    graph or user-dependent view is cached. SourceSnapshot enforces exact hashes.
    """
    def __init__(self, snapshots):
        if not isinstance(snapshots, tuple) or len(snapshots) > 256:
            raise ValueError("Invalid development inventory")
        if not all(isinstance(s, SourceSnapshot) for s in snapshots):
            raise ValueError("Expected trusted source snapshots")
        self._by_id = {UUID(s.document_id): s for s in snapshots}
        if len(self._by_id) != len(snapshots):
            raise ValueError("Duplicate development identity")

    def admit(self, session, user, config, model):
        eligible = select(DocumentChunk.id).where(
            DocumentChunk.document_version_id == DocumentVersion.id,
            *_retrieval_conditions(user, model),
        ).correlate(Document, DocumentVersion).exists()
        rows = session.execute(select(
            Document.id, DocumentVersion.id, GraphBuild.id, GraphBuild.fingerprint,
            GraphBuild.source_hash, GraphBuild.visibility, Document.visibility,
            GraphBuild.created_at, Document.title,
        ).select_from(Document).join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .join(GraphBuild, GraphBuild.document_version_id == DocumentVersion.id)
            .where(Document.id.in_(self._by_id), eligible, GraphBuild.status == "published")
            .order_by(Document.id).limit(config.max_documents + 1)
            .with_for_update(read=True, of=(Document, DocumentVersion, GraphBuild))).all()
        if len(rows) > config.max_documents:
            raise CatalogUnavailable()
        sources, builds = [], {}
        characters = anchors = 0
        for did, vid, bid, fingerprint, digest, build_visibility, visibility, publication, title in rows:
            source = self._by_id[did]
            if (source.version_id != str(vid) or source.text_sha256 != digest
                    or source.visibility != build_visibility or visibility != build_visibility
                    or title != source.title):
                raise CatalogUnavailable()
            characters += len(source.text)
            anchors += len(source.chunks)
            if characters > 4_000_000 or anchors > config.max_provenance:
                raise CatalogUnavailable()
            sources.append(source)
            builds[source.version_id] = SourceBuild(did, vid, bid, fingerprint, publication)
        if builds and config.references != "none":
            # A published batch is immutable. Pin it until the read transaction ends.
            session.execute(select(ReferenceBatch.source_build_id).where(
                ReferenceBatch.source_build_id.in_([b.build_id for b in builds.values()]),
                ReferenceBatch.status == "published",
            ).order_by(ReferenceBatch.source_build_id).with_for_update(read=True)).all()
        return CatalogView(tuple(sources), builds)


def _reference_witnesses(session, pairs, view):
    """Re-resolve every used explicit reference in the whole admitted catalog."""
    if not pairs:
        return {}
    sources = {s.version_id: s for s in view.sources}
    refs = session.scalars(select(ReferenceEdge).join(ReferenceBatch, ReferenceBatch.id == ReferenceEdge.batch_id)
        .where(ReferenceBatch.status == "published", tuple_(ReferenceEdge.source_id, ReferenceEdge.target_id)
               .in_(pairs)).limit(len(pairs) + 1).execution_options(populate_existing=True)).all()
    if len(refs) != len(pairs):
        raise CatalogUnavailable()
    witnesses = {}
    for edge in refs:
        src = sources[str(edge.source_version_id)]
        ref = Reference(**edge.evidence["reference"])
        current = resolve_reference(src, ref, view.sources)
        if (current.status != "resolved" or current.target_version != str(edge.target_version_id)
                or (current.source_key, current.target_key) != pairs[edge.source_id, edge.target_id]):
            raise CatalogUnavailable()
        witnesses[edge.source_id, edge.target_id] = (
            str(edge.reference_chunk_id), edge.span_start, edge.span_end, edge.quote_hash)
    return witnesses


def bind_dependencies(session, expansion, seeds, view):
    """Attach version/build stamps and actual oriented links to each admitted path."""
    if not expansion.evidence:
        return ()
    builds = {b.build_id: b for b in view.builds.values()}
    keys = {key for item in expansion.evidence for key in item.path.concepts}
    nodes = {key: (nid, bid) for key, nid, bid in session.execute(
        select(GraphConcept.concept_key, GraphConcept.id, GraphConcept.build_id).where(
            GraphConcept.build_id.in_(builds), GraphConcept.concept_key.in_(keys)))}
    chunk_build = {a.chunk_id: view.builds[s.version_id] for s in view.sources for a in s.chunks}
    paths = set(expansion.paths)
    pending, references = [], {}
    for item in expansion.evidence:
        path = item.path
        if (path not in paths or item.concept_key != path.concepts[-1]
                or len(path.concepts) != len(path.relationships) + 1
                or len(path.edge_ids) != len(path.relationships)
                or not 1 <= path.seed_rank <= len(seeds) or item.evidence.score is not None):
            raise CatalogUnavailable()
        seed_id = str(seeds[path.seed_rank - 1].source.chunk_id)
        dependencies = set(path.dependency_chunk_ids)
        if seed_id not in dependencies or item.evidence.evidence_id not in dependencies:
            raise CatalogUnavailable()
        stamps = {chunk_build[cid] for cid in dependencies}
        directions, pairs = [], []
        for a, b, kind, edge in zip(path.concepts, path.concepts[1:], path.relationships, path.edge_ids):
            if kind not in ("CONTAINS", "REFERENCES"):
                raise CatalogUnavailable()
            left, right = nodes[a][0], nodes[b][0]
            stamps.update((builds[nodes[a][1]], builds[nodes[b][1]]))
            for source, target, direction in ((left, right, "outgoing"), (right, left, "incoming")):
                if str(uuid5(NAMESPACE_URL, f"traversal:{source}:{target}:{kind}")) == edge:
                    directions.append(direction)
                    if kind == "REFERENCES":
                        pairs.append((source, target))
                        references[source, target] = (a, b) if direction == "outgoing" else (b, a)
                    break
            else:
                raise CatalogUnavailable()
        pending.append((item, seed_id, tuple(sorted(stamps, key=lambda b: b.version_id)),
                        tuple(directions), pairs))
    witnesses = _reference_witnesses(session, references, view)
    bound = []
    for item, seed_id, stamps, directions, pairs in pending:
        quotes = tuple(witnesses[pair] for pair in pairs)
        if any(cid not in item.path.dependency_chunk_ids for cid, _, _, _ in quotes):
            raise CatalogUnavailable()
        bound.append(Dependency(item, seed_id, stamps, directions, quotes))
    return tuple(bound)
