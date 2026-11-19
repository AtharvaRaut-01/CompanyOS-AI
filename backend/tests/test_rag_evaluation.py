from __future__ import annotations

import hashlib
import json
import os
import re
import unittest
import uuid
from pathlib import Path
from time import perf_counter

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Document, DocumentChunk, DocumentVersion, Role, User
from app.services.document_retrieval import DocumentRetrievalService
from app.services.embedding_service import EMBEDDING_DIMENSIONS
from app.services.rag_evaluation import AnswerCase, RetrievalCaseResult, evaluate_answer, retrieval_metrics
from app.services.conversation_memory import (
    ConversationContextMessage,
    build_contextual_retrieval_query,
)
from postgres_test_config import create_postgres_test_schema, validate_postgres_test_url


EVALUATION_DIR = Path(__file__).resolve().parents[1] / "evaluation"
CORPUS = json.loads((EVALUATION_DIR / "rag_corpus.json").read_text(encoding="utf-8"))
QUESTIONS = json.loads((EVALUATION_DIR / "rag_questions.json").read_text(encoding="utf-8"))["questions"]
_PG_URL = os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL")
PG_URL = validate_postgres_test_url(_PG_URL) if _PG_URL else None
_TOKEN = re.compile(r"[a-z0-9]+", re.IGNORECASE)


def _deterministic_vector(value: str) -> list[float]:
    """Stable feature hashing used only for a repeatable retrieval fixture."""
    vector = [0.0] * EMBEDDING_DIMENSIONS
    for token in _TOKEN.findall(value.casefold()):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
        vector[index] += 1.0 if digest[4] & 1 else -1.0
    norm = sum(value * value for value in vector) ** 0.5
    return [value / norm for value in vector] if norm else vector


class _FixtureEmbeddings:
    def embed_texts(self, texts, *, document_title):
        assert document_title == ""
        return [_deterministic_vector(value) for value in texts]


class RetrievalMetricTests(unittest.TestCase):
    def test_metrics_and_empty_relevance_are_defined(self):
        cases = [
            RetrievalCaseResult("a", ("wrong", "right"), frozenset({"right"}), 10),
            RetrievalCaseResult("b", ("other",), frozenset({"missing"}), 20),
        ]
        result = retrieval_metrics(cases, k=2)
        self.assertEqual(result["recall_at_k"], 0.5)
        self.assertEqual(result["precision_at_k"], 0.25)
        self.assertEqual(result["mrr_at_k"], 0.25)
        self.assertEqual(result["retrieval_success_rate"], 0.5)
        self.assertEqual(result["mean_latency_ms"], 15)

    def test_deterministic_answer_quality_fixtures(self):
        faithful = evaluate_answer(AnswerCase(
            answer="Full-time employees receive 18 days of annual leave per calendar year.",
            cited_ids=("leave-annual",), relevant_ids=frozenset({"leave-annual"}),
            required_facts=("18 days",), unsupported_markers=("unlimited leave",),
        ))
        self.assertTrue(faithful["required_facts_present"])
        self.assertTrue(faithful["citations_correct"])
        unsupported = evaluate_answer(AnswerCase(
            answer="Employees receive 30 days of annual leave.", cited_ids=("leave-probation",),
            relevant_ids=frozenset({"leave-annual"}), unsupported_markers=("30 days",),
        ))
        self.assertFalse(unsupported["unsupported_markers_absent"])
        self.assertFalse(unsupported["citations_correct"])
        abstention = evaluate_answer(AnswerCase(
            answer="The available sources are insufficient.", cited_ids=(), relevant_ids=frozenset(),
            should_abstain=True, did_abstain=True,
        ))
        self.assertTrue(abstention["abstention_correct"])
        conflict = evaluate_answer(AnswerCase(
            answer="The two current policies conflict and give different totals.",
            cited_ids=("leave-annual", "leave-amendment-days"),
            relevant_ids=frozenset({"leave-annual", "leave-amendment-days"}),
            should_report_conflict=True,
        ))
        self.assertTrue(conflict["conflict_reported"])
        self.assertTrue(conflict["citations_correct"])

    def test_follow_up_question_keeps_prior_topic_and_cites_probation_evidence(self):
        contextual_query = build_contextual_retrieval_query(
            [ConversationContextMessage(role="user", content="What is the annual leave entitlement?")],
            "What about during probation?",
        )
        self.assertIn("annual leave entitlement", contextual_query)
        self.assertIn("during probation", contextual_query)
        mocked_answer = evaluate_answer(AnswerCase(
            answer="During probation, employees accrue annual leave at the same monthly rate.",
            cited_ids=("leave-probation",),
            relevant_ids=frozenset({"leave-probation"}),
            required_facts=("same monthly rate",),
            unsupported_markers=("leave is unavailable",),
        ))
        self.assertTrue(mocked_answer["required_facts_present"])
        self.assertTrue(mocked_answer["citations_correct"])


@unittest.skipUnless(PG_URL, "Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL to run pgvector evaluation.")
class PostgreSQLRAGEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(PG_URL)
        self.connection = self.engine.connect()
        if not self.connection.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector')")):
            self.skipTest("PostgreSQL vector extension is not installed")
        self.schema = f"rag_eval_{uuid.uuid4().hex}"
        self.connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
        self.connection.commit()
        self.connection.execute(text(f'SET search_path TO "{self.schema}", public'))
        self.connection.commit()
        create_postgres_test_schema(self.connection, Base.metadata)
        self.session = Session(self.connection, expire_on_commit=False)

    def tearDown(self):
        if getattr(self, "session", None):
            self.session.close()
        if getattr(self, "connection", None):
            self.connection.rollback()
            if getattr(self, "schema", None):
                self.connection.execute(text(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
                self.connection.commit()
            self.connection.close()
        if getattr(self, "engine", None):
            self.engine.dispose()

    def _user(self, role_name: str) -> User:
        role = self.session.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            role = Role(name=role_name)
            self.session.add(role)
            self.session.flush()
        user = User(name="RAG Evaluation", email=f"{uuid.uuid4().hex}@eval.invalid", password_hash="not-used", role=role, is_verified=True)
        self.session.add(user)
        self.session.flush()
        return user

    def test_retrieval_baseline_on_representative_synthetic_corpus(self):
        users = {name: self._user(name) for name in ("employee", "hr")}
        chunk_ids: dict[str, uuid.UUID] = {}
        for doc in CORPUS["documents"]:
            owner = users["hr"] if doc["visibility"] == "HR_ONLY" else users["employee"]
            document = Document(owner=owner, title=doc["title"], original_filename=f"{doc['id']}.txt", visibility=doc["visibility"])
            version = DocumentVersion(document=document, version_number=1, content_hash=hashlib.sha256(doc["id"].encode()).hexdigest(), storage_key=f"evaluation/{doc['id']}", file_size=1, extraction_status="complete", embedding_status="complete", embedding_model="deterministic-fixture", embedding_dimensions=EMBEDDING_DIMENSIONS)
            document.active_version = version
            for index, chunk in enumerate(doc["chunks"]):
                chunk_id = uuid.uuid5(uuid.NAMESPACE_URL, chunk["id"])
                chunk_ids[chunk["id"]] = chunk_id
                version.chunks.append(DocumentChunk(id=chunk_id, ordinal=index, text=chunk["text"], page_number=chunk["page"], heading=chunk["heading"], embedding=_deterministic_vector(chunk["text"])))
            self.session.add(document)
        self.session.commit()

        outcomes: list[RetrievalCaseResult] = []
        service = DocumentRetrievalService(
            _FixtureEmbeddings(),
            top_k=5,
            embedding_model="deterministic-fixture",
        )
        for case in QUESTIONS:
            started = perf_counter()
            results = service.retrieve(self.session, query=case["query"], user=users[case["role"]])
            elapsed_ms = (perf_counter() - started) * 1000
            outcomes.append(RetrievalCaseResult(
                query_id=case["id"],
                retrieved_ids=tuple(next(key for key, value in chunk_ids.items() if value == item.source.chunk_id) for item in results),
                relevant_ids=frozenset(case["relevant_chunks"]),
                latency_ms=elapsed_ms,
            ))
        metrics = {f"@{k}": retrieval_metrics(outcomes, k=k) for k in (1, 3, 5)}
        misses_at_1 = [
            {"query": item.query_id, "retrieved_first": item.retrieved_ids[0] if item.retrieved_ids else None}
            for item in outcomes
            if not item.retrieved_ids or item.retrieved_ids[0] not in item.relevant_ids
        ]
        print("RAG_EVALUATION_BASELINE=" + json.dumps({"metrics": metrics, "misses_at_1": misses_at_1}, sort_keys=True))
        self.assertEqual(int(metrics["@5"]["query_count"]), len(QUESTIONS))
        self.assertGreaterEqual(metrics["@5"]["retrieval_success_rate"], 0.8)

