"""Bounded internal graph expansion. No provider, ingestion hook or strategy.

Caller supplies a trusted bounded source catalog and owns the transaction. Flush
pending writes first. Returned paths are authorization dependencies, not facts.
Revalidate this entire expansion again before future fusion/context/persistence.
"""
from dataclasses import asdict, dataclass, field
from copy import deepcopy
import time
import uuid

from sqlalchemy import event, select, text, or_
from sqlalchemy.exc import SQLAlchemyError

from app.models import Document, DocumentVersion, DocumentChunk, Role
from app.models.okf_graph import GraphBuild, GraphConcept, GraphSource, GraphEdge
from app.models.okf_reference import ReferenceBatch, ReferenceEdge
from app.services.document_retrieval import RetrievalSource, _retrieval_conditions
from app.services.retrieval_contracts import RetrievedEvidence, SourcePassage
from app.services.retrieval_revalidation import current_retrieval_user, revalidate_sources, RetrievalAuthorizationError
from app.services.okf_concepts import ConceptError, SourceSnapshot, text_digest
from app.services.okf_graph import construct_graph
from app.services.okf_graph_store import _id
from app.services.okf_references import Reference, resolve_reference


@dataclass(frozen=True)
class TraversalConfig:
    enabled: bool = True
    max_seeds: int = 5
    depth: int = 1
    neighbours: int = 10
    max_nodes: int = 30
    max_edges: int = 300
    max_queries: int = 120
    max_chunks: int = 20
    max_provenance: int = 2000
    max_frontier: int = 30
    max_documents: int = 64
    max_concepts: int = 512
    timeout_ms: int = 1000
    contains: str = 'outgoing'
    references: str = 'outgoing'
    semantic: bool = False

    def __post_init__(self):
        caps = dict(max_seeds=20, depth=2, neighbours=50, max_nodes=100,
                    max_edges=2000, max_queries=300, max_chunks=100,
                    max_provenance=10000, max_frontier=100, max_documents=128,
                    max_concepts=2000, timeout_ms=5000)
        for name, cap in caps.items():
            if type(getattr(self, name)) is not int or not 1 <= getattr(self, name) <= cap:
                raise ValueError('invalid_traversal_configuration')
        if (type(self.enabled) is not bool or type(self.semantic) is not bool or self.semantic
                or self.contains not in ('none', 'outgoing', 'incoming', 'both')
                or self.references not in ('none', 'outgoing', 'incoming', 'both')):
            raise ValueError('unsupported_traversal_policy')


@dataclass(frozen=True)
class GraphPath:
    seed_rank: int
    concepts: tuple[str, ...]
    relationships: tuple[str, ...]
    edge_ids: tuple[str, ...]
    dependency_chunk_ids: tuple[str, ...]


@dataclass(frozen=True)
class GraphEvidence:
    evidence: RetrievedEvidence
    path: GraphPath
    concept_key: str


@dataclass(frozen=True)
class Expansion:
    state: str
    evidence: tuple[GraphEvidence, ...] = ()
    paths: tuple[GraphPath, ...] = ()
    # Trusted internal operational data only: never expose as a public response.
    diagnostics: dict = field(default_factory=dict, repr=False)

    def fusion_candidates(self):
        """Original chunk identities, contiguous ranks, no fabricated vector score."""
        return tuple(item.evidence for item in self.evidence)


class _Budget(Exception):
    pass


class _Run:
    def __init__(self, session, user, catalog, config, model, clock):
        self.session, self.user, self.catalog, self.c, self.model = session, user, catalog, config, model
        self.clock = clock
        self.started = clock()
        self.queries = self.examined = 0
        self.active = True
        self.nodes = {}
        self.chunks = {}
        self.snapshots = {}
        self.builds = {}
        self.witnesses = {}
        self.structural = {}
        self.timings = {}

    def check(self):
        if (self.clock() - self.started) * 1000 >= self.c.timeout_ms:
            raise _Budget()

    def sql_guard(self, connection, cursor, statement, parameters, context, many):
        if not self.active or statement.split()[0].upper() in ('SAVEPOINT', 'RELEASE', 'ROLLBACK'):
            return
        self.check()
        if self.queries >= self.c.max_queries:
            raise _Budget()
        self.queries += 1

    def bounded(self, statement, limit):
        self.check()
        rows = self.session.execute(statement.limit(limit + 1)).all()
        if len(rows) > limit:
            raise _Budget()
        return rows

    def load(self):
        self.user = current_retrieval_user(self.session, self.user.id)
        self.session.scalar(select(Role).where(Role.id == self.user.role_id).with_for_update(read=True))
        ids = [uuid.UUID(s.document_id) for s in self.catalog]
        rows = self.bounded(select(DocumentChunk, Document, DocumentVersion)
            .join(DocumentVersion, DocumentChunk.document_version_id == DocumentVersion.id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(Document.id.in_(ids), *_retrieval_conditions(self.user, self.model))
            .order_by(Document.id, DocumentChunk.id)
            .with_for_update(read=True, of=(Document, DocumentVersion, DocumentChunk))
            .execution_options(populate_existing=True), self.c.max_provenance)
        docs = {str(d.id): (d, v) for ch, d, v in rows}
        if len(docs) > self.c.max_documents:
            raise _Budget()
        eligible = {str(ch.id): (ch, d, v) for ch, d, v in rows}
        sources = {}
        graphs = {}
        size = 0
        catalog_by_document = {s.document_id:s for s in self.catalog}
        for did in sorted(docs):
            source = catalog_by_document[did]
            self.check()
            pair = docs.get(source.document_id)
            if not pair:
                continue
            d, v = pair
            if (source.version_id != str(v.id) or source.text != v.extracted_text
                    or source.title != d.title or source.visibility != d.visibility
                    or not source.chunks or any(a.chunk_id not in eligible
                        or eligible[a.chunk_id][0].text != source.text[a.start:a.end]
                        or eligible[a.chunk_id][0].document_version_id != v.id for a in source.chunks)):
                continue
            size += len(source.text)
            if size > 4_000_000:
                raise _Budget()
            graph = construct_graph(source, role=self.user.role.name.casefold())
            graphs[source.version_id] = graph
            sources[source.version_id] = source
        versions = [uuid.UUID(v) for v in sources]
        builds = self.bounded(select(GraphBuild).where(GraphBuild.document_version_id.in_(versions),
            GraphBuild.status == 'published').order_by(GraphBuild.id).with_for_update(read=True), self.c.max_documents)
        valid = {}
        for (build,) in builds:
            source = sources[str(build.document_version_id)]
            graph = graphs[source.version_id]
            if (build.fingerprint == graph.fingerprint and build.source_hash == source.text_sha256
                    and build.visibility == source.visibility and build.expected_nodes == len(graph.concepts)
                    and build.expected_edges == len(graph.edges)):
                valid[build.id] = (build, source, graph)
        if sum(len(g.concepts) for _, _, g in valid.values()) > self.c.max_concepts:
            raise _Budget()
        nodes = self.bounded(select(GraphConcept).where(GraphConcept.build_id.in_(valid))
            .order_by(GraphConcept.id), self.c.max_concepts)
        mappings = self.bounded(select(GraphSource).where(GraphSource.build_id.in_(valid))
            .order_by(GraphSource.id), self.c.max_provenance)
        for bid, (build, source, graph) in valid.items():
            actual = {n.concept_key: n for (n,) in nodes if n.build_id == bid}
            expected = {c.concept_id: c for c in graph.concepts}
            if set(actual) != set(expected) or any(actual[k].id != _id(bid,k)
                    or actual[k].title != c.label or actual[k].concept_type != c.kind for k,c in expected.items()):
                continue
            wanted = {}
            evidence = {}
            for c in graph.concepts:
                for mention in c.mentions:
                    for chunk_id in mention.chunk_ids:
                        sid = _id(actual[c.concept_id].id, f'{chunk_id}:{mention.start}:{mention.end}')
                        anchor = next(a for a in source.chunks if a.chunk_id == chunk_id)
                        wanted[sid] = (actual[c.concept_id].id, uuid.UUID(chunk_id), mention.start,
                            mention.end, text_digest(mention.quote), dict(line=mention.line_number,
                            chunk_start=anchor.start, chunk_end=anchor.end,
                            locations=[asdict(source.locations[i]) for i in mention.location_indices]))
                        evidence.setdefault((c.concept_id,mention.start),sid)
            present = {m.id:m for (m,) in mappings if m.build_id == bid}
            if set(wanted) != set(present) or any((m.concept_id,m.chunk_id,m.span_start,m.span_end,
                    m.quote_hash,m.location) != wanted[key] for key,m in present.items()):
                continue
            self.builds[bid] = build
            self.snapshots[source.version_id] = source
            self.chunks.update({a.chunk_id:eligible[a.chunk_id] for a in source.chunks})
            for k, node in actual.items():
                witnesses = tuple(m for m in present.values() if m.concept_id == node.id)
                self.nodes[node.id] = (node, expected[k], witnesses)
            self.witnesses.update(present)
            for e in graph.edges:
                self.structural[_id(bid,e.source+':'+e.target+':CONTAINS')] = (
                    asdict(e), evidence[e.source,e.parent_start], evidence[e.target,e.child_start])

    def seeds(self, originals):
        ranks = {}
        for rank, original in enumerate(originals,1):
            supplied = original.source if hasattr(original,'source') else original
            cid = supplied.chunk_id if isinstance(supplied,RetrievalSource) else supplied
            try:cid = str(uuid.UUID(str(cid)))
            except (ValueError,TypeError,AttributeError):continue
            current = self.chunks.get(cid)
            if current is None:
                continue
            if isinstance(supplied,RetrievalSource) and supplied != self.source(current):
                continue
            if hasattr(original,'text') and original.text != current[0].text:
                continue
            ranks.setdefault(cid,rank)
        choices = []
        for nid, (node, concept, mappings) in self.nodes.items():
            candidates = [(ranks[str(m.chunk_id)], -(m.span_end-m.span_start), node.concept_key)
                          for m in mappings if str(m.chunk_id) in ranks]
            if candidates:
                choices.append((min(candidates),nid))
        chosen = sorted(choices,key=lambda x:x[0])[:min(self.c.max_seeds,self.c.max_frontier)]
        return [(nid,GraphPath(order[0],(self.nodes[nid][0].concept_key,),(),(),
                    tuple(sorted({str(m.chunk_id) for m in self.nodes[nid][2]})))) for order,nid in chosen], set(ranks)

    def edges(self, frontier, remaining):
        allowed = tuple(self.nodes)
        found = []
        for model, policy in ((GraphEdge,self.c.contains),(ReferenceEdge,self.c.references)):
            if policy == 'none':
                continue
            near = []
            if policy in ('outgoing','both'):near.append(model.source_id.in_(frontier))
            if policy in ('incoming','both'):near.append(model.target_id.in_(frontier))
            stmt = select(model).where(model.source_id.in_(allowed),model.target_id.in_(allowed),or_(*near))
            if model is GraphEdge:
                stmt = stmt.where(model.status=='accepted',model.method=='structural',model.relationship_type=='CONTAINS')
            else:
                stmt = stmt.join(ReferenceBatch,ReferenceBatch.id==model.batch_id).where(ReferenceBatch.status=='published')
            rows = self.session.scalars(stmt.order_by(model.source_id,model.target_id,model.id).limit(remaining+1)).all()
            for edge in rows:
                self.check()
                if self.examined >= self.c.max_edges:
                    return found, True
                self.examined += 1
                if not self.valid_edge(edge):
                    continue
                if edge.source_id in frontier and policy in ('outgoing','both'):
                    found.append((edge.source_id,edge.target_id,edge))
                if edge.target_id in frontier and policy in ('incoming','both'):
                    found.append((edge.target_id,edge.source_id,edge))
        return found,False

    def valid_edge(self, e):
        source = self.nodes[e.source_id][0]
        target = self.nodes[e.target_id][0]
        if isinstance(e,GraphEdge):
            expected = self.structural.get(e.id)
            return bool(expected and e.build_id == source.build_id == target.build_id
                and (e.evidence,e.source_evidence_id,e.target_evidence_id)==expected)
        try:
            src = self.snapshots[str(e.source_version_id)]
            dst = self.snapshots[str(e.target_version_id)]
            ref = Reference(**e.evidence['reference'])
            result = resolve_reference(src,ref,tuple({s.document_id:s for s in (src,dst)}.values()))
            anchors = sorted((a for a in src.chunks if a.start<=ref.start and ref.end<=a.end),key=lambda a:a.chunk_id)
            a = anchors[0]
            sw,tw = self.witnesses[e.source_evidence_id],self.witnesses[e.target_evidence_id]
            return (result.status=='resolved' and result.source_key==source.concept_key
                and result.target_key==target.concept_key and result.target_document==dst.document_id
                and source.build_id==e.source_build_id and target.build_id==e.target_build_id
                and sw.concept_id==source.id and tw.concept_id==target.id
                and str(e.reference_chunk_id)==a.chunk_id and e.span_start==ref.start and e.span_end==ref.end
                and e.quote_hash==text_digest(ref.quote) and e.resolution_method==result.method
                and e.evidence.get('source_hash')==src.text_sha256 and e.evidence.get('target_hash')==dst.text_sha256
                and e.evidence.get('reference')==asdict(ref))
        except (ConceptError,KeyError,TypeError,IndexError,ValueError):
            return False

    @staticmethod
    def source(row):
        ch,d,v = row
        return RetrievalSource(d.id,d.title,d.original_filename,v.id,v.version_number,ch.id,ch.ordinal,
            ch.page_number,ch.paragraph_number,ch.heading,deepcopy(ch.structural_metadata))

    def resolve(self, found, originals):
        evidence = []
        seen = set(originals)
        for nid,path in found:
            for mapping in sorted(self.nodes[nid][2],key=lambda m:(m.span_start,str(m.chunk_id))):
                cid = str(mapping.chunk_id)
                if cid in seen:
                    continue
                if len(evidence) >= self.c.max_chunks:
                    return tuple(evidence)
                self.check()
                row = self.chunks[cid]
                seen.add(cid)
                item = RetrievedEvidence(evidence_id=cid,text=row[0].text,rank=len(evidence)+1,
                    passages=(SourcePassage(source=self.source(row),text=row[0].text),),score=None)
                evidence.append(GraphEvidence(item,path,self.nodes[nid][0].concept_key))
        return tuple(evidence)

    def run(self, originals):
        self.load()
        seeds, original_ids = self.seeds(originals)
        self.timings['seed_mapping_ms'] = (self.clock()-self.started)*1000
        if not seeds:
            return Expansion('empty')
        visited = {nid for nid,p in seeds}
        paths = dict(seeds)
        frontier = dict(seeds)
        found = []
        truncated = False
        frontier_sizes = [len(frontier)]
        path_records = sum(len(p.dependency_chunk_ids) for p in frontier.values())
        start = self.clock()
        for _ in range(self.c.depth):
            edges, stop = self.edges(frontier,self.c.max_edges-self.examined)
            truncated |= stop
            next_frontier = {}
            degree = {}
            edges.sort(key=lambda r:(frontier[r[0]].seed_rank,len(frontier[r[0]].relationships),
                r[2].relationship_type,self.nodes[r[1]][0].concept_key,
                self.nodes[r[0]][0].concept_key))
            for origin,target,edge in edges:
                self.check()
                if target in visited or degree.get(origin,0)>=self.c.neighbours:
                    continue
                if len(found)>=self.c.max_nodes or len(next_frontier)>=self.c.max_frontier:
                    truncated = True
                    break
                degree[origin] = degree.get(origin,0)+1
                previous = frontier[origin]
                dependencies = set(previous.dependency_chunk_ids)
                dependencies.update(str(m.chunk_id) for m in self.nodes[target][2])
                if isinstance(edge,ReferenceEdge):dependencies.add(str(edge.reference_chunk_id))
                if path_records + len(dependencies) > self.c.max_provenance:
                    truncated = True
                    break
                path_records += len(dependencies)
                # Reference batch UUIDs include a global catalog fingerprint.
                # Never expose that hidden-corpus-dependent identity in paths.
                link_id = str(uuid.uuid5(uuid.NAMESPACE_URL,'traversal:'+str(edge.source_id)
                    +':'+str(edge.target_id)+':'+edge.relationship_type))
                p = GraphPath(previous.seed_rank,previous.concepts+(self.nodes[target][0].concept_key,),
                    previous.relationships+(edge.relationship_type,),previous.edge_ids+(link_id,),tuple(sorted(dependencies)))
                visited.add(target)
                paths[target] = p
                found.append((target,p))
                next_frontier[target] = p
            frontier = next_frontier
            frontier_sizes.append(len(frontier))
            if not frontier or stop:
                break
        self.timings['traversal_ms'] = (self.clock()-start)*1000
        start = self.clock()
        evidence = self.resolve(found,original_ids)
        eligible_evidence_ids = {str(m.chunk_id) for nid,_ in found for m in self.nodes[nid][2]} - original_ids
        truncated |= len(eligible_evidence_ids) > self.c.max_chunks
        # Every seed/intermediate/reference passage remains a required dependency.
        dependencies = set(cid for _,p in found for cid in p.dependency_chunk_ids)
        checks = tuple(RetrievedEvidence(evidence_id=cid,text=self.chunks[cid][0].text,rank=i+1,
            passages=(SourcePassage(source=self.source(self.chunks[cid]),text=self.chunks[cid][0].text),))
            for i,cid in enumerate(sorted(dependencies)))
        self.user = current_retrieval_user(self.session,self.user.id)
        revalidate_sources(self.session,self.user,checks,embedding_model=self.model)
        self.check()
        self.timings['evidence_resolution_ms'] = (self.clock()-start)*1000
        return Expansion('limited' if truncated else 'complete',evidence,tuple(p for _,p in found),
            dict(self.timings,queries=self.queries,examined_edges=self.examined,seeds=len(seeds),
                mapped_seed_chunks=len(original_ids),expanded_concepts=len(found),frontier_sizes=frontier_sizes,
                returned_chunks=len(evidence),total_ms=(self.clock()-self.started)*1000))


def expand_graph(session, *, user, originals, catalog, config=TraversalConfig(),
                 embedding_model='gemini-embedding-2', clock=time.monotonic):
    """Safe optional expansion; never commits or modifies original evidence.

    Metadata/path objects are trusted internal results, not public diagnostics.
    Caller must retain dependency paths and re-run expansion before final use.
    Only clean sessions are accepted to avoid implicit savepoint autoflush.
    """
    config = TraversalConfig(**asdict(config))
    if not config.enabled:
        return Expansion('disabled')
    if (not isinstance(originals,(tuple,list)) or len(originals)>100
            or not isinstance(catalog,(tuple,list)) or len(catalog)>256
            or not all(isinstance(s,SourceSnapshot) for s in catalog)
            or len({s.document_id for s in catalog})!=len(catalog)):
        raise ValueError('invalid_traversal_inputs')
    if not originals:
        return Expansion('empty')
    if session.new or session.dirty or session.deleted:
        return Expansion('unavailable')
    run = _Run(session,user,catalog,config,embedding_model,clock)
    try:
        connection = session.connection()
    except SQLAlchemyError:
        return Expansion('unavailable')
    event.listen(connection,'before_cursor_execute',run.sql_guard)
    try:
        with session.begin_nested():
            old_timeout = session.scalar(text("SELECT current_setting('statement_timeout')"))
            old_lock = session.scalar(text("SELECT current_setting('lock_timeout')"))
            session.execute(text("SELECT set_config('statement_timeout', :t, true), set_config('lock_timeout','100ms',true)"),{'t':str(config.timeout_ms)})
            result = run.run(originals)
            run.active = False
            session.execute(text("SELECT set_config('statement_timeout',:t,true), set_config('lock_timeout',:l,true)"),{'t':old_timeout,'l':old_lock})
            return result
    except _Budget:
        return Expansion('budget_exhausted')
    except RetrievalAuthorizationError:
        return Expansion('unavailable')
    except SQLAlchemyError as error:
        code = getattr(getattr(error,'orig',None),'sqlstate',None)
        return Expansion('timeout' if code in ('57014','55P03') else 'unavailable')
    except Exception as error:
        # No error body, title, denied count or raw provider/database detail escapes.
        code = getattr(error,'sqlstate',None)
        return Expansion('timeout' if code in ('57014','55P03') else 'unavailable')
    finally:
        run.active = False
        event.remove(connection,'before_cursor_execute',run.sql_guard)


def revalidate_expansion(session, *, user, originals, catalog, config=TraversalConfig(),
                         embedding_model='gemini-embedding-2'):
    """Recompute authorized paths and evidence at a future consumer's use boundary.

    Do not reuse an old projection independently of its GraphEvidence paths.
    This is intentionally a complete bounded expansion, not a cached ACL check.
    Caller still owns context/citation/persistence-time checks and transaction.
    """
    return expand_graph(session,user=user,originals=originals,catalog=catalog,
                        config=config,embedding_model=embedding_model)
