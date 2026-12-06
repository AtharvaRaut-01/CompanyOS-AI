# CompanyOS Phase 2 engineering report

**Status — Phase 2 functionally complete, 21 November 2026.** The local engineering and regression work passed. The developer reports manual verification of the functional flows. Automated live Gemini smoke verification is deferred technical debt, not a passed test: preflight found `GEMINI_API_KEY` and `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` absent, so it was not started. External Gemini requests: zero; the approved four-call budget remains unused. The designated test key must be set locally in the process environment and the database variable pointed at the disposable loopback pgvector test database before a future run of the existing workflow. No credentials belong in this report, progress log, or source control.

## Architecture and changes

The browser calls FastAPI. PostgreSQL applies role, active-version and embedding compatibility predicates before pgvector ranks chunks. Grounded generation receives eligible evidence and bounded history. The API validates citation IDs, rechecks authorization before committing, and stores provenance for history redaction. Admin uploads enter private storage and a leased ingestion queue. The worker extracts, chunks, embeds and activates completed versions. The progress log maps the individual stages and settings.

| Area | Finding and implemented change |
|---|---|
| Citation integrity | A mixture of allowed and unknown IDs previously retained the entire answer. The route now returns insufficient evidence for that mixture. Repeated allowed IDs still collapse to one citation. The private-ID regression uses an actual restricted fixture. |
| Revision activation | A late job could replace a newer active version with an older one. Finalization now locks the document and compares version numbers. Superseded jobs can complete and record a distinct audit event. A regression exercises this completion order. |
| Gemini reliability | HTTP transport failures escaped the adapters. Both generation modes now translate them to a safe provider error. Embedding retries transient failures within the existing backoff budget. Clients use 30-second timeouts and one SDK attempt per application attempt. Generation rejects extra structured fields. The grounded prompt explicitly requests conflict reporting, clarification, and checks of dates and numbers. |
| Diagnostics | Chat records opaque request IDs, retrieval counts, latency and generation outcome. The worker records processing duration and categorized failures. The changed RAG exception logs omit tracebacks that could include SQL values. Counts can be aggregated from logs. Provider token/cost telemetry and a central alerting service remain open. |
| Test isolation | Two PostgreSQL suites now explicitly qualify ORM tables in their generated schemas. This avoids accidental resolution to visible public tables. |
| Frontend | Existing presentation handled abstention and provider throttling. Added a Chrome journey checking the message, absence of sources, real API 429, and rendered error. |

## Retrieval experiments

All measurements use the production authorized cosine query, deterministic 768-dimensional feature hashing, and local PostgreSQL. Historical cases run against the original eight documents. Challenge cases include four additional documents. Cross-role and stale-version assertions passed on every query. Each table entry lists K=1 / 3 / 5. Final timings come from the full regression run.

| Dataset | Recall | Precision | MRR | Hit rate | Retrieval p50 / p95 |
|---|---|---|---|---|---|
| Original, 18 answerable of 24 | .806 / .889 / 1.000 | .889 / .352 / .233 | .889 / .889 / .917 | .889 / .889 / 1.000 | 3.58 / 6.28 ms |
| Challenge, 24 answerable of 36 | .625 / .792 / .875 | .750 / .333 / .225 | .750 / .826 / .835 | .750 / .917 / .958 | 4.83 / 6.05 ms |

The original ranking reproduced Phase 1 before and after implementation. On the same challenge examples, baseline and final Recall@5 were both .875. A distance cutoff of .85 reduced Recall@5 to .750 and MRR@5 from .835 to .771. It still supplied candidates on 8/12 unanswerable queries. Reciprocal rank fusion of exact vector and authorized PostgreSQL English full-text results yielded .875/.835. Full-text AND matching is restrictive for natural-language questions. Evidence did not justify shipping either experiment. No tuning or independent live-model validation took place. All 12 challenge negatives and all six original negatives had candidates under the retained policy.

Mean challenge context grew from 19.7 to 59.6 to 100.1 whitespace words across K. Choosing K=3 would lose relevant evidence. Examples missed at rank one involved near-identical shipment codes and a question requiring both HR and hiring evidence. Gold labels are binary. nDCG with graded labels and real tokenizer budgets remain unmeasured.

## Answerability and citation support

Six scripted single-claim responses ran through the real chat route against a persisted fixture. The set deliberately includes over-answering, over-abstention, a mixed citation list and a valid ID attached to a wrong claim. It tests the application boundary. It cannot estimate the frequency of these outputs from Gemini.

| Measure | Count | Result |
|---|---:|---:|
| Correct answer/abstain decision | 4/6 | 66.7% |
| Abstention precision / recall | 2/3 for each | 66.7% / 66.7% |
| Valid returned citation | 3/3 | 100% |
| Cited claims supported by fixture labels | 2/3 | 66.7% |
| Unsupported claims among returned claims | 1/3 | 33.3% |

The incorrect answer said “47 credits” and cited a return date. The offline numeric review flag detected it. That check compares literal numbers and cannot judge negation, units, arithmetic or semantic equivalence. Model behavior on conflicting sources, ambiguity and instructions in evidence still needs independent review. The untrusted evidence delimiters and the database permission predicate are exercised separately.

## Performance

Local Windows AMD64 host, 16 logical processors, Docker PostgreSQL 18.7, pgvector 0.8.7. Single synchronous client, 768-dimensional fixture vectors, ten chunks/document, 25% private documents (approximately at the smallest size), employee query, K=5. Thirty timed warm requests per size after one warmup. Times include local query embedding, database and ORM work. Storage includes the chunk table, TOAST and associated indexes.

| Documents / chunks | Chunk storage | Service p50 / p95 | Fixture embedding p50 | Returned words (last sample) |
|---|---:|---:|---:|---:|
| 10 / 100 | 540,672 B | 4.08 / 5.24 ms | .151 ms | 40 |
| 100 / 1,000 | 4,538,368 B | 5.76 / 6.31 ms | .120 ms | 40 |
| 500 / 5,000 | 22,052,864 B | 19.67 / 21.61 ms | .127 ms | 40 |

Actual query plans included Limit, Sort, Nested Loop, Hash Join, sequential scans and an index scan. Retrieval used exact vector ordering. No approximate-index latency or recall claim is available. Revisit indexing with real corpus sizes, concurrency, role selectivity and a latency target. Browser timings include test actions and setup. Live end-to-end answer latency remains unmeasured.

## Verification and readiness

- Full pytest run against the isolated pgvector cluster: **186 passed, 69 subtests passed, 0 failed, 0 skipped**, 18.62 seconds. Includes a four-request SDK protocol test using an in-memory HTTP transport.
- Frontend lint, TypeScript and Vite production build passed. Main JS bundle 1,125.17 kB minified, 374.24 kB gzip.
- Chrome E2E: **7 passed, 0 failed, 0 skipped**, 29.6 seconds. Isolated database migrated from empty to `c31a7e5b9d20`, then removed. Post-run inventory contained only `postgres` and `companyos_test`.
- Existing suites cover employee/HR/admin visibility, conversation ownership, revocation, deletion, active versions and final authorization checks. Worker tests cover PDF/DOCX/TXT, malformed uploads, OCR-required pages, leases, retry and partial embedding reuse. Simulated lease expiry exercises recovery. No operating-system process-kill or concurrent production load test was performed.
- **Verified Functional MVP; Phase 2 closed as functionally complete.** The developer reports manual verification. Ready for local development and a labeled synthetic portfolio demo. A customer beta with live documents needs provider verification, review of real answer quality, monitoring and recovery evidence.
- **P0:** No open confirmed release-stopping defect in the tested local flows. **P1:** Automated live Gemini smoke (deferred technical debt; unverified), semantic support and abstention under real models, production session/secret/TLS controls and restore drills. **P2:** Multi-client retrieval benchmark, OCR according to corpus demand, and bundle reduction if measured load times justify it.

## Phase 3 handoff

The stable interfaces are document/version/chunk IDs, role-filtered active evidence, grounded answer plus citation IDs, and stored evidence dependencies. A future knowledge layer must preserve those checks at retrieval, response commit and history read. Carry forward both fixed retrieval suites and the answer-boundary fixtures when comparing changes. Automated live Gemini verification remains deferred; evaluate real-model responses on a separately labeled set before setting quality targets.
