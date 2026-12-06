# Phase 2 implementation log

## WP1 — architecture and starting point

Reviewed Phase 1 baseline and current routes, services, worker, tests and fixtures. React sends the JWT to FastAPI. The grounded chat route checks identity, password-change state and conversation ownership, redacts inaccessible history, builds a contextual query and embeds it. PostgreSQL orders eligible active chunks by cosine distance then chunk ID, with K=5 and no cutoff. Eligibility requires readable visibility, current model, 768 dimensions and complete extraction/embedding. The route supplies nonblank chunks as untrusted JSON evidence, parses an answer and citation IDs, intersects IDs with supplied evidence, rechecks identity and all supplied document/version dependencies, then commits answers and provenance. The UI fetches current source details. History defaults to 24 messages and 2,400 tokens. Generation uses temperature 0.3 and up to 1,000 output tokens.

Admin upload validates extension, MIME, container and size, writes private storage and queues a version. Leased jobs extract PDF pages, DOCX paragraphs/tables or UTF-8 text. Chunk defaults are target 700 tokens, max 800 and up to 100 overlap. Worker persists partial vectors and atomically activates after checking completeness. Image-only pages require OCR. Repeated uploads create separate documents. Public deployment and live provider quality remain open.

## WP2 — provider preflight

Four calls approved. Process key absent. Use only an explicitly supplied secret source. The planned run uses two embeddings at 768 dimensions and two structured generations. No token counting, redirects, tools, history or retries. A dedicated local test transaction rolls back. Verify source IDs and the supported fictional fact, and require abstention on the missing fact. Project tier determines billing. Google documents the model and generation prices at https://ai.google.dev/gemini-api/docs/pricing and supported vector dimensions at https://ai.google.dev/gemini-api/docs/embeddings.

Next: run the fixed historical retrieval benchmark, extend offline labels and compare candidate settings before changing ranking.

## WP3?WP6 ? evaluation and citations

Added 36 challenge questions alongside the frozen 24, plus similar shipment identifiers, calendar dates, an untrusted imported comment and restricted stipend. Qualified temporary schemas in the two older PostgreSQL fixtures to prevent public-table fallback. Both retrieval suites and metric unit cases passed. K=5 retained. A cosine-distance cap of 0.85 lost 0.125 absolute challenge recall. Reciprocal rank fusion with PostgreSQL text search produced no aggregate gain. Mixed unknown and valid citations now cause abstention. The API challenge scores answered/abstained outcomes independently of citation validity. Existing prompt injection separation tests exercise the untrusted document boundary.

## WP7?WP10 ? lifecycle, performance, failures and diagnostics

Fixed activation of stale revisions completing after newer versions. A regression creates two versions and runs the old job. New tests cover network timeouts, bounded embedding retries and extra JSON fields. Focused chat, extraction, embedding and generation tests passed (92 tests). The benchmark used the production retrieval method at 100, 1,000 and 5,000 chunks, isolated in a rolled-back schema. Retained exact search. Logs correlate retrieval and generation using an opaque request ID. Worker durations and failure categories use the job ID. RAG exception logs omit payload-bearing traceback details.

## WP11?WP13 ? final verification

Added an E2E scenario for model abstention and provider quota exhaustion. Next run full pytest, frontend lint/build, Playwright, and repeat evaluation. Commands are in backend/evaluation/README.md.

## Final outcomes

Full regression passed with 186 backend tests, 69 subtests, 7 Chrome journeys, lint and TypeScript/Vite build. See COMPANYOS_PHASE2_REPORT.md for fixed-corpus before/after measurements, challenge variants and query plans. The test cluster has only its two original databases. No migration was necessary. Changed paths are listed below.

- Evaluation: backend/evaluation/{challenge_corpus.json,challenge_questions.json,benchmark.py,live_smoke.py,README.md}, backend/app/services/rag_evaluation.py and backend/tests/{test_rag_evaluation.py,test_document_retrieval_postgres.py,test_smoke_protocol.py}.
- Backend: backend/app/routes/{chat.py,documents.py}, services/{embedding_service.py,llm_service.py,document_service.py} under backend/app, and backend/app/workers/ingest_documents.py. Regressions in backend/tests/{test_chat.py,test_documents.py,test_embedding_service.py,test_llm_service.py}.
- Browser: backend/e2e/run_e2e.py, frontend/e2e/companyos.spec.ts. Reports at repository root.

Deferred technical debt: automated live Gemini verification was approved but not run because no designated process key or isolated test database URL was supplied. Zero external Gemini calls were made. If scheduled separately, use the existing four-call smoke once with the designated credential and isolated database; record actual outcomes and attempt count. This does not change the preserved regression results or Phase 2 functional completion.

## Live smoke preflight — 21 November 2026

Followed the existing `backend/evaluation/README.md` workflow and inspected its smoke entry point. Required designated credential: `GEMINI_API_KEY` in the local process environment. This process has neither that variable nor `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL`, so the smoke was not launched. Result: zero HTTP attempts, zero of the four approved requests consumed; no answer, citation, embedding-dimension, or abstention verification has occurred. No retries or other provider calls were made. This is deferred technical debt, not a passed test.

## Phase 2 closure — 21 November 2026

Phase 2 is closed as functionally complete. The developer reports manual verification of the functional flows. All existing automated regression, frontend build/lint/typecheck, and browser E2E results above remain unchanged. Automated live Gemini verification is explicitly deferred technical debt; it has not passed, and no external requests were made. No Phase 3 or OKF integration work is included in this closure.
