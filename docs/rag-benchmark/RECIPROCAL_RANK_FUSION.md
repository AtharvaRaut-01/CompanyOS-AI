# Phase 3.2: reciprocal rank fusion

`app.services.reciprocal_rank_fusion.reciprocal_rank_fusion(rankings, *, k=60,
top_k=5)` accepts a sequence of ordered `RetrievedEvidence` sequences, such as
`[vector_result.evidence, lexical_result.evidence]`. It returns the existing
`StrategyRetrievalResult`, with strategy ID `reciprocal_rank_fusion`.
No Hybrid strategy or production chat integration is introduced.

For each original chunk UUID, the score is `sum(1 / (k + rank))` over lists
containing that chunk. Contributions have equal weight; absence contributes
zero. Ranks are one-based positions and must match candidate rank fields.
`k` must be a positive Python integer (excluding bool). `top_k` follows the
request contract's integer range 1 through 100. No parameter tuning occurred.

For lists `[A, B]` and `[B, C]`, B scores `1/62 + 1/61` (approximately
0.032522475), A scores `1/61` (0.016393443), and C scores `1/62`
(0.016129032). The final order is B, A, C. Only after all lists are validated
and fused is final top_k applied. Equal exact sums sort by ascending chunk UUID.
Exact rational accumulation avoids floating-point addition order affecting
ties; exposed scores are floats with type `rrf` and direction `higher_is_better`.
Raw cosine distances and lexical relevance scores never affect the calculation.
Result metadata records k, equal weighting and the number of input rankings.
Component ranks and scores remain on the original input results.

This component supports original single-passage chunks only. Each evidence ID
must parse to its source chunk UUID, and evidence text must equal passage text.
All source identity fields must be UUIDs. Duplicate UUIDs within a list are
rejected, preventing repeated contribution. Across lists, original text and all
passage/source metadata must agree, including document/version, location,
heading and structural metadata. Conflicts and malformed inputs raise
ValueError even below the final cutoff. Empty rankings are allowed. Inputs are
never changed, and output passages copy mutable metadata to prevent aliasing.

Fusion trusts the caller to provide already-authorized candidates. It performs
no database queries or provider calls and grants no citation or access rights.
Future Hybrid integration must authorize both candidate SQL queries before
ranking/limiting, preserve lifecycle/model predicates and retain existing source
revalidation before evidence supply and answer release. Candidates must come
from the same query, user and corpus snapshot; this pure component cannot verify
that context. Repeated lists supplied as independent inputs each contribute;
the future caller owns selection of independent component strategies.

The implementation sorts the union of the candidate pools. Fraction arithmetic
and deep copies favor correctness for small pools over throughput at very large
pool counts. No benchmark, held-out evaluation, fusion tuning, schema expansion,
database index or migration is part of this phase.
