# Deterministic RAG evaluation

The JSON files in this directory are a small fictional fixture, not company policy. The retrieval integration test writes them to an isolated schema in a disposable PostgreSQL database, supplies deterministic feature-hash vectors, and exercises the current `DocumentRetrievalService` SQL query and RBAC filters. It does not call Gemini.

The current fixture contains 24 questions across direct facts, paraphrases, multi-chunk queries, unsupported questions, contradictory sources, role boundaries, and document revisions. Eighteen answerable cases are used for retrieval metrics; six unsupported or inaccessible cases are reported separately because they have no eligible gold chunks. The PostgreSQL ingestion integration test separately uploads a synthetic TXT file through the API and executes the real worker with a deterministic embedding provider.

From `backend/`, run the metric and answer-quality unit cases with:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_rag_evaluation.py -q
```

The PostgreSQL retrieval baseline also runs when `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` points to a disposable database with the `vector` extension installed. The test creates and removes a unique schema inside that database. Do not point it at a database where schema creation and cleanup are not allowed.

Retrieval output includes Recall@K, Precision@K, MRR@K, retrieval success rate, and the service-call latency mean and median for K=1, 3, and 5. Precision uses K as its denominator, including when fewer than K results exist. Latency includes deterministic fixture embedding and the local PostgreSQL query, but excludes Gemini API/network latency.

Answer-quality checks use fixed mocked-answer cases for required fact presence, known unsupported claims, citation IDs, expected abstention, and a reported contradiction. They are explicit regression scenarios, not a general semantic faithfulness score. Real Gemini evaluation is intentionally separate and is not part of normal tests.

Reference run (isolated local PostgreSQL/pgvector, deterministic feature hashing, 24 questions):

| K | Recall | Precision | MRR | Hit rate | Mean / median latency |
|---|---:|---:|---:|---:|---:|
| 1 | 0.806 | 0.889 | 0.889 | 0.889 | 5.03 / 4.75 ms |
| 3 | 0.889 | 0.352 | 0.889 | 0.889 | 5.03 / 4.75 ms |
| 5 | 1.000 | 0.233 | 0.917 | 1.000 | 5.03 / 4.75 ms |

All 6 no-support/inaccessible cases returned one or more candidates. This fixture demonstrates that vector retrieval is not itself an abstention mechanism. Latencies are local synthetic benchmark timings, not production or Gemini latency.

## Phase 2 reproduction

Run from backend with the repository venv active. Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL to the Step 3 loopback companyos_test URL. Supply blank application DATABASE_URL and GEMINI_API_KEY for offline runs. The benchmark uses one transaction with a generated schema and rolls it back. The retrieval tests create and clean up their own qualified schemas.

```powershell
python -m pytest -qs tests/test_rag_evaluation.py
python -m pytest -qs tests/test_chat.py -k labeled_answerability
python -m evaluation.benchmark
python -m pytest -q tests/test_smoke_protocol.py
```

The original 24 questions keep their original corpus. challenge_questions.json adds 36 questions evaluated against both corpora, giving 60 questions across the two runs. Each challenge label records role, answerability, acceptable source chunk IDs, expected facts, abstention, and any explicit forbidden facts/chunks. All case text is fictional. The ranker runner uses the role, active version and chunk labels. Expected facts and forbidden facts are review annotations. Grounded-answer outcomes are measured separately on six scripted API cases.

For each answerable query, recall is distinct relevant hits divided by eligible gold chunks, precision is hits/K, reciprocal rank is 1/first relevant rank or zero, and hit rate is the fraction with a hit. Results are macro averages. Negatives contribute only to candidate and exposure diagnostics. Latency p50 is the median, p95 is nearest rank. Slicing a single top-five result gives each K the same measured service latency. Fixture identifiers are unique. Binary gold labels have no graded nDCG metric. Challenge threshold and lexical fusion are exploratory, with no independent tuning split. Benchmark hashing time and whitespace word counts are local proxies.

The API challenge uses independently specified answerability and support labels. Abstention precision divides correct abstentions by all abstentions. Recall divides by all unanswerable cases. Support and unsupported-claim rates use returned claims as denominator. Literal-number mismatches flag passages for human review. See the Phase 2 report for results.

### Approved live smoke

Run only with an explicitly designated test key in the process environment and the isolated PostgreSQL URL. From backend run `python -m evaluation.live_smoke --approved-four-calls`. The smoke uses a fresh transactional schema, restricts HTTP requests to Google's Gemini endpoint and shares one capped client across adapters. It embeds one fictional document and one query, reuses the document vector for a private distractor, tests employee retrieval and submits two questions with the authorized evidence. Check both printed synthetic answers, the cited fact and abstention. On provider failure stop and check attempts before any rerun. The approved budget applies cumulatively. An offline protocol test covers the same SDK code using local mock responses.

Configured client is google-genai 2.34.0. Standard paid prices listed by Google are $0.10 per million embedding input tokens and $0.30/$2.50 per million generation input/output tokens. Account-specific charges and quota can differ. See [Google pricing](https://ai.google.dev/gemini-api/docs/pricing) and [embedding documentation](https://ai.google.dev/gemini-api/docs/embeddings).
