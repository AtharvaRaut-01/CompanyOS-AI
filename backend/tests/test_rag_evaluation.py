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
    def test_synthetic_question_set_covers_requested_rag_cases(self):
        self.assertGreaterEqual(len(QUESTIONS), 20)
        self.assertTrue(all("answerable" in question for question in QUESTIONS))
        self.assertTrue(all("expected_facts" in question for question in QUESTIONS))
        categories = {question["category"] for question in QUESTIONS}
        self.assertTrue(
            {
                "direct_fact",
                "multi_chunk",
                "paraphrase",
                "no_support",
                "contradiction",
                "document_revision",
                "cross_role",
            }.issubset(categories)
        )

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
        self.connection.execution_options(schema_translate_map={None: self.schema})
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
        self._evaluate(CORPUS["documents"], QUESTIONS, historical=True)

    def test_challenge_retrieval(self):
        docs = json.loads((EVALUATION_DIR / "challenge_corpus.json").read_text())["documents"]
        cases = json.loads((EVALUATION_DIR / "challenge_questions.json").read_text())["questions"]
        self._evaluate(CORPUS["documents"] + docs, cases, historical=False)

    def _evaluate(self, documents, questions, *, historical):
        from statistics import mean
        from app.services.document_retrieval import _retrieval_conditions
        from sqlalchemy import func, literal_column
        users = {name: self._user(name) for name in ("employee", "hr", "admin")}
        chunk_ids: dict[str, uuid.UUID] = {}
        chunk_visibility: dict[str, str] = {}
        active_chunk_ids: set[str] = set()
        for doc in documents:
            owner = users["hr"] if doc["visibility"] == "HR_ONLY" else users["employee"]
            document = Document(owner=owner, title=doc["title"], original_filename=f"{doc['id']}.txt", visibility=doc["visibility"])
            version_payloads = [
                *doc.get("previous_versions", []),
                {"chunks": doc["chunks"]},
            ]
            active_version = None
            for version_number, payload in enumerate(version_payloads, start=1):
                is_active_version = version_number == len(version_payloads)
                version = DocumentVersion(
                    id=uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        f"evaluation-version:{doc['id']}:{version_number}",
                    ),
                    document=document,
                    version_number=version_number,
                    content_hash=hashlib.sha256(
                        f"{doc['id']}:{version_number}".encode()
                    ).hexdigest(),
                    storage_key=f"evaluation/{doc['id']}/v{version_number}",
                    file_size=1,
                    extraction_status="complete",
                    embedding_status="complete",
                    embedding_model="deterministic-fixture",
                    embedding_dimensions=EMBEDDING_DIMENSIONS,
                )
                for index, chunk in enumerate(payload["chunks"]):
                    chunk_id = uuid.uuid5(uuid.NAMESPACE_URL, chunk["id"])
                    chunk_ids[chunk["id"]] = chunk_id
                    chunk_visibility[chunk["id"]] = doc["visibility"]
                    if is_active_version:
                        active_chunk_ids.add(chunk["id"])
                    version.chunks.append(
                        DocumentChunk(
                            id=chunk_id,
                            ordinal=index,
                            text=chunk["text"],
                            page_number=chunk["page"],
                            heading=chunk["heading"],
                            embedding=_deterministic_vector(chunk["text"]),
                        )
                    )
                active_version = version
            document.active_version = active_version
            self.session.add(document)
        self.session.commit()

        outcomes: dict[str, RetrievalCaseResult] = {}
        service = DocumentRetrievalService(
            _FixtureEmbeddings(),
            top_k=5,
            embedding_model="deterministic-fixture",
        )
        variants = {"cosine <= 0.85": [], "lexical fusion": []}
        context_words = {1: [], 3: [], 5: []}
        for case in questions:
            started = perf_counter()
            results = service.retrieve(self.session, query=case["query"], user=users[case["role"]])
            elapsed_ms = (perf_counter() - started) * 1000
            retrieved_ids = tuple(
                next(key for key, value in chunk_ids.items() if value == item.source.chunk_id)
                for item in results
            )
            self.assertTrue(
                set(retrieved_ids).issubset(active_chunk_ids),
                f"{case['id']} returned a chunk from an inactive document version",
            )
            allowed_visibilities = {
                "employee": {"COMPANY"},
                "hr": {"COMPANY", "HR_ONLY"},
                "admin": {"COMPANY", "HR_ONLY", "PRIVATE"},
            }[case["role"]]
            self.assertTrue(
                all(chunk_visibility[chunk_id] in allowed_visibilities for chunk_id in retrieved_ids),
                f"{case['id']} returned content outside the role's visibility",
            )
            self.assertTrue(
                set(retrieved_ids).isdisjoint(case.get("forbidden_chunks", [])),
                f"{case['id']} returned an explicitly forbidden chunk",
            )
            for k in context_words:
                context_words[k].append(sum(len(item.text.split()) for item in results[:k]))
            if not historical:
                # Candidate fusion experiment, using the same authorization predicates as retrieval.
                config = literal_column("'english'::regconfig")
                vector = func.to_tsvector(config, DocumentChunk.text)
                query = func.plainto_tsquery(config, case["query"])
                statement = (select(DocumentChunk.id).join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
                    .join(Document, Document.id == DocumentVersion.document_id)
                    .where(*_retrieval_conditions(users[case["role"]], "deterministic-fixture"), vector.op("@@")(query))
                    .order_by(func.ts_rank(vector, query).desc(), DocumentChunk.id).limit(5))
                lookup = {value: key for key, value in chunk_ids.items()}
                lexical = [lookup[key] for key in self.session.scalars(statement)]
                scores = {}
                for ranking in (retrieved_ids, lexical):
                    for rank, item in enumerate(ranking, 1):
                        scores[item] = scores.get(item, 0) + 1 / (60 + rank)
                compared = {"lexical fusion": sorted(scores, key=scores.get, reverse=True)[:5],
                            "cosine <= 0.85": [name for name, item in zip(retrieved_ids, results) if item.cosine_distance <= 0.85]}
                for name, ranking in compared.items():
                    self.assertTrue(all(item in active_chunk_ids and chunk_visibility[item] in allowed_visibilities for item in ranking))
                    variants[name].append(RetrievalCaseResult(case["id"], tuple(ranking), frozenset(case["relevant_chunks"]), 0))
            outcomes[case["id"]] = RetrievalCaseResult(
                query_id=case["id"],
                retrieved_ids=retrieved_ids,
                relevant_ids=frozenset(case["relevant_chunks"]),
                latency_ms=elapsed_ms,
            )
        answerable_outcomes = [
            outcomes[case["id"]] for case in questions if case["answerable"]
        ]
        unanswerable_outcomes = [
            outcomes[case["id"]] for case in questions if not case["answerable"]
        ]
        metrics = {
            f"@{k}": retrieval_metrics(answerable_outcomes, k=k)
            for k in (1, 3, 5)
        }
        misses_at_1 = [
            {"query": item.query_id, "retrieved_first": item.retrieved_ids[0] if item.retrieved_ids else None}
            for item in answerable_outcomes
            if not item.retrieved_ids or item.retrieved_ids[0] not in item.relevant_ids
        ]
        no_support_candidates = sum(bool(item.retrieved_ids) for item in unanswerable_outcomes)
        print(
            "RAG_EVALUATION_BASELINE="
            + json.dumps(
                {
                    "dataset_size": len(questions),
                    "answerable_count": len(answerable_outcomes),
                    "unanswerable_count": len(unanswerable_outcomes),
                    "unanswerable_queries_with_retrieval_candidates": no_support_candidates,
                    "metrics_answerable_only": metrics,
                    "misses_at_1": misses_at_1,
                    "access_and_active_version_checks": "passed",
                },
                sort_keys=True,
            )
        )
        self.assertEqual(int(metrics["@5"]["query_count"]), len(answerable_outcomes))
        print("MEAN_CONTEXT_WORDS", {k: round(mean(v), 1) for k, v in context_words.items()})
        if historical:
            self.assertGreaterEqual(metrics["@5"]["retrieval_success_rate"], 0.8)
        else:
            for name, rows in variants.items():
                positive = [row for row in rows if row.relevant_ids]
                metric = retrieval_metrics(positive, k=5)
                print(name, "recall/mrr", metric["recall_at_k"], metric["mrr_at_k"],
                      "negative queries with candidates", sum(bool(row.retrieved_ids) for row in rows if not row.relevant_ids))

