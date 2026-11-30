# Retrieval contract (Phase 1.1)

The new internal definitions live in `backend/app/services/retrieval_contracts.py`.
No strategy implementation, API route, dependency injection, registry or factory
is added. The existing chat route and `DocumentRetrievalService` remain unchanged.
The existing service does not yet implement the new Protocol; adaptation is a
separate phase.

## Contract

- `RetrievalRequest(query, user, top_k=5)` requires a server-resolved ORM User.
  Identity cannot be omitted or represented by a caller-supplied role dictionary.
  Dataclass validation does not establish authentication: the caller must use
  the existing authentication/password-change dependencies. User state can change
  after construction and must still be refreshed at security boundaries.
- `RetrievalStrategy.retrieve(session, *, request)` returns
  `StrategyRetrievalResult(strategy_id, evidence, metadata=None)`.
  Strategy-specific validated settings belong on each implementation's constructor;
  no unrestricted per-request configuration map or authorization override exists.
- `RetrievedEvidence` carries stable ID, text, contiguous one-based rank,
  optional `RetrievalScore`, and one or more `SourcePassage` records.
- Each `SourcePassage` retains original text and the existing `RetrievalSource`,
  including document/version/chunk IDs and location metadata. A derived concept
  can retain multiple original passages without pretending to be a single chunk.
  This is provenance capacity only, not an OKF representation or implementation.
- Scores declare type and direction. They are finite, optional and not orderable
  through this data type. Cosine distance, lexical and fusion scores are not
  implicitly normalized or comparable; model/configuration also affect meaning.
- Metadata is optional internal diagnostic data. Frozen dataclasses are shallow:
  existing ORM identity and source metadata are not immutable authorization proofs.

## Example future consumer

```python
def retrieve_candidates(session, authenticated_user, query, strategy: RetrievalStrategy):
    request = RetrievalRequest(query=query, user=authenticated_user, top_k=5)
    return strategy.retrieve(session, request=request)
```

No production implementation of that call is wired in Phase 1.1. When adapting
an existing vector result, preserve its text and source, use `str(source.chunk_id)`
as evidence ID, enumerate the existing SQL order starting at one, and label its
score `cosine_distance` / `lower_is_better`. Do not sort or change retrieval SQL.

## Security and generation boundaries

Every future implementation must filter authorization and lifecycle state inside
candidate SQL before ranking/LIMIT, using the current role classifications,
soft-deletion, active versions, extraction/embedding readiness and model/dimension
compatibility. Each supporting passage of derived evidence must pass independently.
Unknown roles must fail closed. A Protocol cannot verify SQL policy enforcement;
each implementation needs PostgreSQL role/lifecycle integration coverage.

Returned candidates are not automatically supplied to the model. The existing
`GroundedEvidence` remains the generation input. A future adapter must explicitly
select supplied passages, retain dependency IDs and validate citations against
the supplied set. Derived evidence IDs alone must never become authorized chunk
citations. All original supporting passages must participate in post-generation
authorization/version revalidation and access-sensitive history redaction.

Current citation validation, revalidation before commit, and history redaction
remain in `backend/app/routes/chat.py`. No bypass or new retrieval query is added.
Top-K result limits and strategy semantics are implementation obligations, while
the shared dataclasses validate identity shape, limits, score semantics, nonempty
provenance, duplicate IDs and result rank ordering.
