# Phase 3.4.1 authorization and transaction audit

> Phase 3 closure, 6 December 2026: this audit records the historical security
> and concurrency boundaries, including the Phase 3.4.2 lock correction.
> Both frozen hybrid variants retain the shared predicates and full-union
> revalidation. All three final held-out strategies recorded zero forbidden,
> inaccessible or unverifiable emitted evidence events. Component identities
> below final top-k were not serialized, so their safety relies on runtime
> validation and audit tests. See the [final comparison](FINAL_COMPARATIVE_BENCHMARK_REPORT.md)
> and [Phase 3 completion](PHASE_3_COMPLETION.md). The transaction and production
> limitations below remain unresolved; the result is not production approval.

The hybrid caller must supply a user resolved by server authentication.
Authentication validates the JWT and auth_version and selects an active,
verified persisted user. The password-change dependency rejects accounts
requiring a password change. Hybrid refreshes the persisted user before retrieval
and again before return. It is an internal service, not a token validator.

Both vector and lexical SQL reuse _retrieval_conditions, including the shared
readable_document_predicate, before ordering and LIMIT. Employee sees COMPANY,
HR sees COMPANY and HR_ONLY, and admin sees the three supported classifications.
Ownership and legacy grants do not override this matrix. Soft deletion, active
version, complete extraction/embedding, model, dimensions and non-null embedding
are required. The schema restricts non-null dimensions to 768; the audit tests
use the valid NULL transition to verify incompatibility filtering.

Execution is user refresh, vector embedding and SQL, lexical SQL, RRF, user
refresh, and validation of the full union including diagnostic-only IDs.
RRF only selects from supplied pools. Final validation locks eligible document
rows and rejects any missing document/version/chunk dependency. The executor
revalidates before evidence supply and after generation.

## Deterministic database verification

Independent connections commit mutations from hooks at branch boundaries.
Tests use explicit synchronous ordering, a 200 ms lock_timeout and a 3 second
statement_timeout, without sleep-based synchronization.

Tests cover visibility, deletion, replacing the active version with a valid
second version, extraction running, embeddings pending, incompatible model and
NULL dimensions, both between branches and after lexical retrieval. All fail
closed when a previously retrieved dependency loses eligibility. The target
candidate is below final top_k in the after-retrieval cases and remains in
diagnostics, exercising whole-union validation.

The corrected fixture gives UUID 1 an orthogonal embedding and one lexical
occurrence. UUID 2 has the query vector and three occurrences, ranking first
in both branches. Before each mutation, an actual hybrid top-1 request asserts
that UUID 2 wins with 2/61 (approximately 0.032786885), while both component
diagnostics retain UUID 1 at rank two, contributing 2/62 (approximately
0.032258065). The baseline transaction is ended to release document locks
before the independent writer commits. The subsequent request must reject
the now-ineligible UUID 1, including when its stale candidate survives only
in diagnostics. The RRF implementation is unchanged.

Committed user role changes before refresh affect retrieval immediately.
Deactivation before refresh is rejected. Role-definition renaming between
retrieval and final refresh causes rejection. Concurrent role_id reassignment,
deactivation and password_hash updates during embedding are serialized by the
user row lock, as is another retrieval for the same user.

## Locks and ownership

current_retrieval_user executes SELECT ... FOR UPDATE on users. PostgreSQL
acquires a FOR UPDATE tuple lock (exclusive row lock) and a ROW SHARE table
lock. selectinload fetches the role separately without locking that role row.
The tuple lock begins before embedding and lasts to the end of the caller's
transaction. revalidate_sources executes FOR UPDATE OF documents, versions and
chunks, acquiring tuple locks on eligible evidence dependencies. Hybrid locks
the role definition with FOR SHARE before its final check. Ordinary reads
remain possible.

The contention tests execute independent writes and a second FOR UPDATE inside
the mocked embedding call. Each receives PostgreSQL SQLSTATE 55P03 under the
bounded lock timeout. The same contention persists after successful retrieval
and after a synthetic embedding timeout. Ending the owning transaction releases
the lock and the same operation succeeds. The integration fixture owns an outer
connection transaction, so cleanup closes the Session and rolls back that outer
transaction explicitly. Normal get_db uses a Session context manager that closes
and rolls back uncommitted work. Hybrid performs no commit or rollback itself.

This serialization is acceptable for sequential isolated offline verification.
Provider latency holds the user lock and delays same-user retrieval and account
administration. Provider failures leave transaction cleanup to the caller.
Production integration must account for this duration.

## Consistency limits

READ COMMITTED gives each statement its own snapshot. Two candidate lists can
reflect different authorized corpus states and ranks. A new eligible candidate
can be missed. Final checks establish eligibility of observed dependencies,
not a single ranking snapshot.

A Phase 3.4.1 regression demonstrated that after final validation document
reclassification was blocked, while a version embedding-status change could
commit through an independent connection. Phase 3.4.2 closed this confirmed
window by locking eligible document, version and chunk rows during shared
revalidation. Hybrid also acquires a shared row lock on the refreshed role
definition before final validation. These locks last through caller-owned
transaction consumption. They protect serialization in the offline benchmark
runner, which serializes before rolling back that transaction.

The component diagnostic rankings are checked as part of the full candidate
union, including candidates outside the fused final top_k. BenchmarkExecutor
returns only final retrieved evidence. The batch serializer omits hybrid
component metadata and validates each emitted source against the recorded
runtime document/version mapping. A top-1 integration test verifies a
diagnostic-only UUID does not appear in serialized evidence while its chunk row
remains locked. Conflicting and derived candidates are rejected by RRF before
any result is returned. Failures propagate without partial evidence or
diagnostics. The runner records controlled failure classes without exception
messages, which prevents provider text and credentials from entering artifacts.

The batch CLI defaults to the frozen vector control and permits explicit hybrid
selection for offline runs. Shared executor
revalidation now locks version and chunk rows as well as documents for that
control, but its candidate ordering, score, citation mapping, artifact schema,
metrics and reproducibility fields remain unchanged by this phase.

The caller must keep its transaction open until evidence has been consumed or
serialized. Once it ends, later readers need their own authorization check.
READ COMMITTED still does not give both candidate queries one ranking snapshot.
The additional locks can lengthen contention, and the role lock is acquired
after both retrieval branches. Production integration remains deferred pending
a policy for transaction duration, snapshot consistency and downstream use.

No authorization escape was observed at the defined retrieval boundary.
The bounded audit required no runtime correction or lock removal. It adds
regression coverage and documents the demonstrated postvalidation limitation.
