# Stateless benchmark executor (Phase 1.4)

`backend/app/services/benchmark_executor.py` executes one independent, internal
query. It is not an HTTP endpoint or a batch runner. It does not load conversation
history, rewrite the query, create messages, write benchmark rows, or commit or
roll back the caller's transaction.

## Construction and result

The caller injects a permission-filtered `RetrievalStrategy` and, for generation,
a callable with the existing `generate_grounded_response(question, evidence)`
signature. Only `VectorRetrievalStrategy` is integrated and verified in this
phase. The caller must obtain `User` through server authentication and provide
a database session without pending writes. Dataclass validation does not
authenticate a user. The executor propagates retrieval and provider exceptions
without returning a partial result.

`BenchmarkExecutionRequest` contains an independent query, trusted User, Top-K,
and either `retrieval_only` or `retrieval_and_generation`. The returned
`BenchmarkExecutionResult` contains the strategy ID, original query, status,
ordered retrieved candidates, prompt evidence actually supplied, optional
answer, validated original-source citations, optional abstention outcome, and
durations. Retrieval-only returns `None` for answer, abstention, preparation
duration, and generation duration. Empty evidence in generation mode produces
the existing insufficient-evidence answer without a provider call; its
generation duration is `None`. Invalid or empty model citations also produce
the existing abstention answer.

```python
executor = BenchmarkExecutor(
    VectorRetrievalStrategy(embedding_service=synthetic_provider),
    generate=mocked_grounded_generation,
)
retrieved = executor.execute(session, request=BenchmarkExecutionRequest(
    query="Independent synthetic question", user=authenticated_user,
    mode="retrieval_only", top_k=5,
))
grounded = executor.execute(session, request=BenchmarkExecutionRequest(
    query="Independent synthetic question", user=authenticated_user,
    mode="retrieval_and_generation", top_k=5,
))
# The caller owns session transaction cleanup and any approved result storage.
```

## Evidence and security

The executor uses the existing `RetrievalRequest` and strategy exactly once.
The vector strategy delegates embedding and exact cosine SQL retrieval to
`DocumentRetrievalService`. Shared pure functions in
`grounded_vector_evidence.py` map each single-source vector candidate to
`GroundedEvidence`, exclude blank candidates from the prompt, and validate
model citation IDs against supplied original chunk IDs. Chat uses the same
functions. The result retains all retrieved candidates separately from prompt
evidence. No context trimming is added outside the existing generation function.

Before passing evidence to generation, the executor refreshes the active,
verified user and checks every retrieved source against its current document,
version, chunk, lifecycle, and role policy. It locks document rows in the
caller's transaction. It repeats this check after generation and before
returning results. A changed account or source raises
`BenchmarkAuthorizationError` and releases no result. The caller must end the
transaction promptly after consuming the result so the locks can be released.
The service never derives identity or visibility from a benchmark request body.
Raw benchmark artifacts must use approved synthetic data or evaluation data
explicitly authorized for that purpose.

## Timings

Durations use `perf_counter_ns` and are nonnegative wall-clock intervals:

- `retrieval_ns`: from immediately before the one strategy call through its
  return. It includes query embedding and SQL work, so it is not database-only
  latency.
- `preparation_ns`: vector evidence mapping after retrieval, when generation
  mode is requested. It excludes the pre-generation authorization check.
- `generation_ns`: the model callable only, when called. It excludes citation
  validation and authorization checks.
- `total_ns`: from executor entry through final authorization revalidation and
  result construction. It includes preparation, validation, and generation.

No token use, cost, benchmark persistence, or quality scoring is inferred.

## Limits and future work

The current mapping accepts one original passage per vector candidate. It does
not define citation rules for multi-source OKF concepts, nor does it implement
Hybrid or OKF retrieval. The injected strategy's candidate SQL must enforce
authorization before ranking; this service's final revalidation is a second
boundary, not a replacement for query filtering. Results from deterministic
embeddings and mocked answers do not measure live-model semantic quality.
