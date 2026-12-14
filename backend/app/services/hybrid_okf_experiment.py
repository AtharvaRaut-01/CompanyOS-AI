"""Internal offline Hybrid OR + verified graph retrieval. No public selector."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from math import isfinite, hypot
from time import perf_counter
from uuid import UUID

from sqlalchemy import event, select, text

from app.models import Document, DocumentChunk, DocumentVersion
from app.services.document_retrieval import _retrieval_conditions
from app.services.embedding_service import EMBEDDING_DIMENSIONS
from app.services.hybrid_retrieval_strategy import OrHybridRetrievalStrategy
from app.services.okf_experimental_catalog import DevelopmentCatalog, CatalogUnavailable, bind_dependencies
from app.services.okf_rank_fusion import STRATEGY_ID, Ranking, fuse
from app.services.okf_traversal import TraversalConfig, _Run, expand_graph, revalidate_expansion
from app.services.retrieval_revalidation import RetrievalAuthorizationError, current_retrieval_user


@dataclass(frozen=True)
class OfflineQuery:
    """One original prepared query vector, reusable only for its exact query."""
    query: str
    vector: tuple[float, ...] = field(repr=False)
    model: str = "gemini-embedding-2"

    def __post_init__(self):
        if (self.model != "gemini-embedding-2" or not isinstance(self.query, str)
                or not self.query.strip() or not isinstance(self.vector, tuple)
                or len(self.vector) != EMBEDDING_DIMENSIONS
                or not all(type(x) in (int, float) and isfinite(x) for x in self.vector)
                or not 0 < hypot(*self.vector) < float("inf")):
            raise ValueError("Invalid offline query representation")

    def embed_texts(self, texts, *, document_title):
        if texts != [self.query] or document_title != "":
            raise ValueError("Offline query mismatch")
        return [list(self.vector)]


@dataclass(frozen=True)
class ExperimentConfig:
    traversal: TraversalConfig = TraversalConfig(contains="none", references="outgoing")
    seed_passages: int = 5
    graph_weight: str = "half"

    def __post_init__(self):
        if (type(self.traversal) is not TraversalConfig or type(self.seed_passages) is not int
                or not 1 <= self.seed_passages <= 5 or self.graph_weight not in ("half", "equal")):
            raise ValueError("Invalid experimental configuration")


@dataclass(frozen=True)
class Selection:
    """Internal only. Timing and path metadata must never enter public responses."""
    ranking: Ranking
    user_id: UUID
    auth_version: int
    state: str
    experiment: object = field(repr=False)
    work: dict = field(repr=False, compare=False)


def _verify_locked_passages(session, user, model, baseline):
    """Read the selected values again under Hybrid OR's full-union row locks."""
    if not baseline.evidence:
        return
    ids = [UUID(item.evidence_id) for item in baseline.evidence]
    rows = session.execute(select(DocumentChunk, Document, DocumentVersion)
        .join(DocumentVersion, DocumentChunk.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(DocumentChunk.id.in_(ids), *_retrieval_conditions(user, model))
        .execution_options(populate_existing=True))
    actual = {str(row[0].id): (row[0].text, _Run.source(row)) for row in rows}
    for item in baseline.evidence:
        passage, = item.passages
        if item.text != passage.text or actual.get(item.evidence_id) != (item.text, passage.source):
            raise RetrievalAuthorizationError("Experimental evidence unavailable")


@contextmanager
def _graph_read(session, timeout_ms):
    """Rollback optional SQL on error and preserve caller's local settings on success."""
    with session.begin_nested():
        old = session.execute(text("SELECT current_setting('statement_timeout'), "
                                   "current_setting('lock_timeout')")).one()
        stmt = text("SELECT set_config('statement_timeout', :s, true), "
                    "set_config('lock_timeout', :l, true)")
        session.execute(stmt, {"s": str(timeout_ms), "l": "100ms"})
        yield
        session.execute(stmt, {"s": old[0], "l": old[1]})


@contextmanager
def _request_envelope(session, config, passes):
    """One conventional read and a fixed number of bounded graph passes."""
    if session.new or session.dirty or session.deleted:
        raise ValueError("Experimental retrieval needs a clean transaction")
    connection = session.connection()
    deadline = perf_counter() + 2 + passes * config.timeout_ms / 1000
    maximum = 40 + passes * (config.max_queries + 24)
    count = 0

    def guard(conn, cursor, statement, parameters, context, many):
        nonlocal count
        if statement.split(None, 1)[0].upper() in ("SAVEPOINT", "RELEASE", "ROLLBACK"):
            return
        count += 1
        if count > maximum or perf_counter() >= deadline:
            raise RetrievalAuthorizationError("Experimental retrieval budget exhausted")

    # The short PostgreSQL lock timeout also bounds the initial principal and
    # Hybrid OR reads. Savepoints preserve caller-owned transaction settings.
    with _graph_read(session, 2000):
        event.listen(connection, "before_cursor_execute", guard)
        try:
            yield
            if perf_counter() >= deadline:
                raise RetrievalAuthorizationError("Experimental retrieval budget exhausted")
        finally:
            event.remove(connection, "before_cursor_execute", guard)


class HybridOkfExperiment:
    strategy_id = STRATEGY_ID

    def __init__(self, query: OfflineQuery, catalog: DevelopmentCatalog | None, *,
                 experimental: bool, config: ExperimentConfig = ExperimentConfig()):
        if (experimental is not True or type(query) is not OfflineQuery
                or (catalog is not None and type(catalog) is not DevelopmentCatalog)
                or type(config) is not ExperimentConfig):
            raise ValueError("Explicit offline experiment required")
        self.query, self.catalog, self.config = query, catalog, config
        self._baseline = OrHybridRetrievalStrategy(query, embedding_model=query.model)
        self._scope = object()

    def retrieve(self, session, *, request):
        with _request_envelope(session, self.config.traversal, 2):
            return self._select(session, request, None)

    def refresh(self, session, *, request, previous: Selection):
        """Reauthorize an earlier result at a new use boundary, without path substitution."""
        with _request_envelope(session, self.config.traversal, 1):
            if previous.experiment is not self._scope or previous.user_id != request.user.id:
                raise RetrievalAuthorizationError("Experimental evidence unavailable")
            return self._select(session, request, previous)

    def _select(self, session, request, previous):
        if request.query != self.query.query or not 1 <= request.top_k <= 5:
            raise ValueError("Invalid offline retrieval request")
        version = previous.auth_version if previous is not None else request.user.auth_version
        started = perf_counter()
        user = current_retrieval_user(session, request.user.id)
        if user.auth_version != version:
            raise RetrievalAuthorizationError("Experimental evidence unavailable")
        baseline = self._baseline.retrieve(session, request=request)
        _verify_locked_passages(session, user, self.query.model, baseline)
        work = {"baseline_ms": (perf_counter() - started) * 1000, "passes": []}

        def result(ranking, state):
            work["total_ms"] = (perf_counter() - started) * 1000
            return Selection(ranking, user.id, version, state, self._scope, work)

        plain = Ranking(baseline, baseline)
        if previous is not None and (not previous.ranking.paths or previous.ranking.baseline != baseline):
            return result(plain, "baseline")
        config = self.config.traversal
        if not config.enabled or not baseline.evidence:
            return result(plain, "baseline")
        if self.catalog is None:
            return result(plain, "unavailable")
        seeds = tuple(item.passages[0] for item in baseline.evidence[:self.config.seed_passages])
        # A first selection gets at most two graph passes. Each later use boundary
        # gets one. Compare paths and source/build stamps, never just target IDs.
        try:
            first = previous is None
            functions = (expand_graph, revalidate_expansion) if first else (revalidate_expansion,)
            expected = previous.ranking if previous is not None else None
            for run in functions:
                step = perf_counter()
                with _graph_read(session, config.timeout_ms):
                    view = self.catalog.admit(session, user, config, self.query.model)
                    admitted = perf_counter()
                    expansion = run(session, user=user, originals=seeds, catalog=view.sources,
                                    config=config, embedding_model=self.query.model)
                    record = dict(expansion.diagnostics, state=expansion.state,
                                  catalog_ms=(admitted - step) * 1000, documents=len(view.sources))
                    work["passes"].append(record)
                    if expansion.state not in ("complete", "empty"):
                        return result(plain, expansion.state)
                    paths = bind_dependencies(session, expansion, seeds, view)
                    before_fusion = perf_counter()
                    candidate = fuse(baseline, paths, top_k=request.top_k, weight=self.config.graph_weight)
                    record["fusion_ms"] = (perf_counter() - before_fusion) * 1000
                    record["pass_ms"] = (perf_counter() - step) * 1000
                    if record["pass_ms"] >= config.timeout_ms:
                        raise CatalogUnavailable()
                    if expected is not None and expected != candidate:
                        return result(plain, "invalidated")
                    if not candidate.paths:
                        return result(plain, "empty")
                    expected = candidate
            return result(expected, "expanded")
        except Exception:
            # Only the optional graph savepoint is caught. The baseline just
            # passed the current Hybrid OR full-union check in the same outer
            # transaction. A lost connection or invalid transaction cannot attest it.
            if not session.is_active or session.connection().invalidated:
                raise RetrievalAuthorizationError("Experimental evidence unavailable") from None
            return result(plain, "unavailable")
