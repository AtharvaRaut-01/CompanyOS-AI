# Deterministic RAG evaluation

The JSON files in this directory are a small fictional fixture, not company policy. The retrieval integration test writes them to an isolated schema in a disposable PostgreSQL database, supplies deterministic feature-hash vectors, and exercises the current `DocumentRetrievalService` SQL query and RBAC filters. It does not call Gemini.

From `backend/`, run the metric and answer-quality unit cases with:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_rag_evaluation.py -q
```

The PostgreSQL retrieval baseline also runs when `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` points to a disposable database with the `vector` extension installed. The test creates and removes a unique schema inside that database. Do not point it at a database where schema creation and cleanup are not allowed.

Retrieval output includes Recall@K, Precision@K, MRR@K, retrieval success rate, and the service-call latency mean and median for K=1, 3, and 5. Precision uses K as its denominator, including when fewer than K results exist. Latency includes deterministic fixture embedding and the local PostgreSQL query, but excludes Gemini API/network latency.

Answer-quality checks use fixed mocked-answer cases for required fact presence, known unsupported claims, citation IDs, expected abstention, and a reported contradiction. They are explicit regression scenarios, not a general semantic faithfulness score. Real Gemini evaluation is intentionally separate and is not part of normal tests.
