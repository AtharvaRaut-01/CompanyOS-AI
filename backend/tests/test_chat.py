import os
import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

from support import isolated_test_client
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.config import get_settings
from app.database import Base, get_db
from app.models import (
    Conversation,
    Document,
    DocumentChunk,
    DocumentVersion,
    Message,
    MessageEvidenceDependency,
    Role,
    User,
)
from app.main import app
from app.routes import chat as chat_route
from app.services.auth import create_access_token
from app.services.document_retrieval import RetrievalResult, RetrievalSource
from app.services.embedding_service import EmbeddingServiceError
from app.services.llm_service import (
    GroundedEvidence,
    GroundedGeneration,
    LLMProviderError,
    LLMRateLimitError,
)


JWT_TEST_SECRET = "chat-test-secret-that-is-long-enough-123456"


class ChatRouteTests(unittest.TestCase):
    def setUp(self):
        self.settings_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": JWT_TEST_SECRET,
                "JWT_ACCESS_TOKEN_EXPIRE_MINUTES": "30",
                "CHAT_HISTORY_TOKEN_BUDGET": "2400",
                "CHAT_HISTORY_MAX_MESSAGES": "24",
            },
        )
        self.settings_patch.start()
        get_settings.cache_clear()

        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        with self.session_factory() as session:
            role = Role(name="employee")
            session.add(role)
            session.flush()
            self.users = {
                name: User(
                    id=uuid.uuid4(),
                    name=f"{name.title()} User",
                    email=f"{name}@example.com",
                    password_hash="test-hash",
                    role=role,
                    is_verified=True,
                )
                for name in ("first", "second")
            }
            session.add_all(self.users.values())
            session.commit()
            self.user_ids = {
                name: user.id for name, user in self.users.items()
            }

        def override_get_db():
            with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = isolated_test_client(app)
        self.history_counter_patch = patch.object(
            chat_route.history_token_counter,
            "count_tokens",
            side_effect=lambda payload: len(payload.split()),
        )
        self.history_counter_patch.start()
        self.tokens = {
            name: create_access_token(user_id)
            for name, user_id in self.user_ids.items()
        }

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.history_counter_patch.stop()
        get_settings.cache_clear()
        self.settings_patch.stop()

    def post_chat(self, user: str, message: str, **extra):
        return self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {self.tokens[user]}"},
            json={"message": message, **extra},
        )

    def create_user_with_role(self, name: str, role_name: str) -> uuid.UUID:
        with Session(self.engine) as session:
            role = session.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                role = Role(name=role_name)
                session.add(role)
                session.flush()
            user = User(
                name=f"{name.title()} User",
                email=f"{name}@example.com",
                password_hash="test-hash",
                role=role,
                is_verified=True,
            )
            session.add(user)
            session.commit()
            user_id = user.id
        self.user_ids[name] = user_id
        self.tokens[name] = create_access_token(user_id)
        return user_id

    def make_retrieval_result(self, *, text: str = "Approved leave is 20 days."):
        source = RetrievalSource(
            document_id=uuid.uuid4(),
            document_title="Employee Handbook",
            original_filename="handbook.pdf",
            document_version_id=uuid.uuid4(),
            version_number=2,
            chunk_id=uuid.uuid4(),
            chunk_ordinal=3,
            page_number=12,
            paragraph_number=4,
            heading="Annual leave",
            structural_metadata={"kind": "paragraph"},
        )
        return RetrievalResult(
            text=text,
            cosine_distance=0.1,
            source=source,
        )

    def persist_citation_source(
        self,
        result: RetrievalResult,
        *,
        visibility: str = "COMPANY",
        owner: str = "first",
    ) -> None:
        with Session(self.engine) as session:
            document_owner = session.get(User, self.user_ids[owner])
            document = Document(
                id=result.source.document_id,
                owner=document_owner,
                title=result.source.document_title,
                original_filename="source.txt",
                visibility=visibility,
            )
            version = DocumentVersion(
                id=result.source.document_version_id,
                document=document,
                version_number=result.source.version_number,
                content_hash=f"{uuid.uuid4().hex}{'0' * 32}",
                storage_key=f"documents/{uuid.uuid4().hex}.txt",
                file_size=len(result.text),
                extraction_status="complete",
                embedding_status="complete",
            )
            document.active_version = version
            version.chunks.append(
                DocumentChunk(
                    id=result.source.chunk_id,
                    ordinal=result.source.chunk_ordinal,
                    text=result.text,
                )
            )
            session.add(document)
            session.commit()

    def test_rejects_unauthenticated_chat(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.client.post("/api/chat", json={"message": "Hi"})

        self.assertEqual(response.status_code, 401)
        generate_response.assert_not_called()

    def test_rejects_empty_message_for_authenticated_user(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.post_chat("first", "  ")

        self.assertEqual(response.status_code, 422)
        self.assertIn("Message cannot be empty", response.json()["detail"][0]["msg"])
        generate_response.assert_not_called()

    def assert_invalid_chat_has_no_side_effects(self, message, *, answer_mode="general"):
        conversation_count_before = self.client.get(
            "/api/chat/conversations",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        ).json()
        with (
            patch.object(chat_route, "generate_response") as generate_response,
            patch.object(chat_route, "generate_grounded_response") as generate_grounded,
            patch.object(chat_route.document_retrieval_service, "retrieve") as retrieve,
            patch.object(chat_route.history_token_counter, "count_tokens") as count_tokens,
        ):
            response = self.post_chat("first", message, answer_mode=answer_mode)

        self.assertEqual(response.status_code, 422)
        generate_response.assert_not_called()
        generate_grounded.assert_not_called()
        retrieve.assert_not_called()
        count_tokens.assert_not_called()
        self.assertEqual(
            self.client.get(
                "/api/chat/conversations",
                headers={"Authorization": f"Bearer {self.tokens['first']}"},
            ).json(),
            conversation_count_before,
        )
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Conversation)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Message)), 0)

    def test_rejects_empty_message_with_standard_validation_response(self):
        self.assert_invalid_chat_has_no_side_effects("")

    def test_rejects_whitespace_only_messages_in_both_modes(self):
        for answer_mode in ("general", "grounded"):
            with self.subTest(answer_mode=answer_mode):
                self.assert_invalid_chat_has_no_side_effects(
                    " \t\n", answer_mode=answer_mode
                )

    def test_accepts_message_at_8000_character_limit_in_general_mode(self):
        message = "x" * 8_000
        with patch.object(chat_route, "generate_response", return_value="Accepted") as generate:
            response = self.post_chat("first", message)

        self.assertEqual(response.status_code, 200)
        generate.assert_called_once_with(message)

    def test_rejects_message_over_8000_characters_in_both_modes(self):
        message = "x" * 8_001
        for answer_mode in ("general", "grounded"):
            with self.subTest(answer_mode=answer_mode):
                self.assert_invalid_chat_has_no_side_effects(
                    message, answer_mode=answer_mode
                )

    def test_accepts_unicode_and_preserves_intentional_whitespace(self):
        message = "  नमस्ते 😀  "
        with patch.object(chat_route, "generate_response", return_value="Accepted") as generate:
            response = self.post_chat("first", message)

        self.assertEqual(response.status_code, 200)
        generate.assert_called_once_with(message)
        with Session(self.engine) as session:
            stored = session.scalar(select(Message).where(Message.role == "user"))
            self.assertEqual(stored.content, message)

    def test_accepts_8000_multibyte_unicode_characters_in_grounded_mode(self):
        message = "界" * 8_000
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[],
            ) as retrieve,
        ):
            response = self.post_chat("first", message, answer_mode="grounded")

        self.assertEqual(response.status_code, 200)
        retrieve.assert_called_once()

    def test_validation_runs_after_authentication_is_still_required(self):
        response = self.client.post("/api/chat", json={"message": " "})

        self.assertEqual(response.status_code, 401)

    def test_authenticated_chat_persists_messages_for_current_user(self):
        with patch.object(
            chat_route,
            "generate_response",
            return_value="Hello",
        ) as generate_response:
            response = self.post_chat("first", "Hi")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["response"], "Hello")
        self.assertIsNotNone(response.json()["conversation_id"])
        self.assertEqual(response.json()["answer_mode"], "general")
        self.assertEqual(response.json()["citations"], [])
        generate_response.assert_called_once_with("Hi")

        with Session(self.engine) as session:
            conversation = session.scalar(
                select(Conversation).where(
                    Conversation.id == uuid.UUID(response.json()["conversation_id"])
                )
            )
            self.assertIsNotNone(conversation)
            self.assertEqual(conversation.user_id, self.user_ids["first"])
            messages = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at)
            ).all()
            self.assertEqual(
                [(message.role, message.content) for message in messages],
                [("user", "Hi"), ("assistant", "Hello")],
            )
            self.assertEqual(messages[0].answer_mode, "general")
            self.assertEqual(messages[0].citations, [])
            self.assertEqual(messages[1].answer_mode, "general")
            self.assertEqual(messages[1].citations, [])

    def test_explicit_general_mode_does_not_invoke_retrieval(self):
        with (
            patch.object(
                chat_route,
                "generate_response",
                return_value="General answer",
            ) as generate_response,
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
            ) as retrieve,
            patch.object(chat_route.retrieval_strategy, "retrieve") as strategy_retrieve,
        ):
            response = self.post_chat(
                "first",
                "What is a good lunch?",
                answer_mode="general",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer_mode"], "general")
        self.assertEqual(response.json()["citations"], [])
        generate_response.assert_called_once_with("What is a good lunch?")
        retrieve.assert_not_called()
        strategy_retrieve.assert_not_called()

    def test_grounded_chat_calls_strategy_once_with_authenticated_context(self):
        result = self.make_retrieval_result()
        self.persist_citation_source(result)
        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[result]) as retrieve,
            patch.object(chat_route.retrieval_strategy, "retrieve", wraps=chat_route.retrieval_strategy.retrieve) as strategy_retrieve,
            patch.object(chat_route, "generate_grounded_response", return_value=GroundedGeneration(
                answer="Approved leave is 20 days.", citation_ids=[str(result.source.chunk_id)],
            )),
        ):
            response = self.post_chat("first", "How much annual leave?", answer_mode="grounded")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["citations"][0]["chunk_id"], str(result.source.chunk_id))
        strategy_retrieve.assert_called_once()
        retrieve.assert_called_once()
        strategy_request = strategy_retrieve.call_args.kwargs["request"]
        self.assertEqual(strategy_request.user, retrieve.call_args.kwargs["user"])
        self.assertEqual(inspect(strategy_request.user).identity[0], self.user_ids["first"])
        self.assertEqual(strategy_request.query, "How much annual leave?")
        self.assertEqual(strategy_request.top_k, chat_route.document_retrieval_service.top_k)

    def test_invalid_answer_mode_is_rejected(self):
        with (
            patch.object(chat_route, "generate_response") as generate_response,
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
            ) as retrieve,
        ):
            response = self.post_chat(
                "first",
                "Hi",
                answer_mode="administrator",
            )

        self.assertEqual(response.status_code, 422)
        generate_response.assert_not_called()
        retrieve.assert_not_called()

    def test_client_cannot_supply_citation_metadata(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.post_chat(
                "first",
                "Hi",
                citations=[{"document_id": str(uuid.uuid4())}],
            )

        self.assertEqual(response.status_code, 422)
        generate_response.assert_not_called()

    def test_grounded_mode_retrieves_for_authenticated_user_and_passes_evidence(self):
        result = self.make_retrieval_result()
        self.persist_citation_source(result)
        retrieved_user_ids = []

        def retrieve(session, *, query, user):
            self.assertIsNotNone(session)
            retrieved_user_ids.append(user.id)
            self.assertEqual(query, "How much annual leave?")
            return [result]

        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                side_effect=retrieve,
            ) as retrieval,
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="The handbook says 20 days.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ) as grounded_generation,
            patch.object(chat_route, "generate_response") as general_generation,
        ):
            response = self.post_chat(
                "first",
                "How much annual leave?",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer_mode"], "grounded")
        self.assertEqual(retrieved_user_ids, [self.user_ids["first"]])
        retrieval.assert_called_once()
        grounded_generation.assert_called_once_with(
            "How much annual leave?",
            [
                GroundedEvidence(
                    source_id=str(result.source.chunk_id),
                    document_title="Employee Handbook",
                    text="Approved leave is 20 days.",
                    page_number=12,
                    paragraph_number=4,
                    heading="Annual leave",
                )
            ],
        )
        general_generation.assert_not_called()

    def test_grounded_prompt_receives_only_retrieved_evidence(self):
        result = self.make_retrieval_result()
        empty_result = self.make_retrieval_result(text=" \n")
        self.persist_citation_source(result)
        self.persist_citation_source(empty_result)
        captured_evidence = []

        def generate_grounded_response(message, evidence):
            self.assertEqual(message, "Question about a private document")
            captured_evidence.extend(evidence)
            return GroundedGeneration(
                answer="The authorized handbook covers this.",
                citation_ids=[evidence[0].source_id],
            )

        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[result, empty_result],
            ),
            patch.object(
                chat_route,
                "generate_grounded_response",
                side_effect=generate_grounded_response,
            ),
        ):
            response = self.post_chat(
                "first",
                "Question about a private document",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item.text for item in captured_evidence],
            [result.text],
        )
        self.assertNotIn(
            "unauthorized private content",
            [item.text for item in captured_evidence],
        )
        with Session(self.engine) as session:
            dependencies = session.scalars(
                select(MessageEvidenceDependency).order_by(
                    MessageEvidenceDependency.document_id
                )
            ).all()
            self.assertEqual(len(dependencies), 2)
            flags_by_chunk = {
                item.chunk_id: (item.was_retrieved, item.was_supplied, item.was_cited)
                for item in dependencies
            }
            self.assertEqual(
                flags_by_chunk[result.source.chunk_id],
                (True, True, True),
            )
            self.assertEqual(
                flags_by_chunk[empty_result.source.chunk_id],
                (True, False, False),
            )

    def test_foreign_conversation_id_prevents_grounded_retrieval(self):
        with patch.object(chat_route, "generate_response", return_value="First reply"):
            initial = self.post_chat("first", "First question")
        conversation_id = initial.json()["conversation_id"]

        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
            ) as retrieve,
            patch.object(chat_route, "generate_grounded_response") as generate,
        ):
            response = self.post_chat(
                "second",
                "Read someone else's history",
                conversation_id=conversation_id,
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 404)
        retrieve.assert_not_called()
        generate.assert_not_called()

    def test_empty_grounded_retrieval_returns_insufficient_evidence(self):
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[],
            ),
            patch.object(chat_route, "generate_grounded_response") as grounded,
            patch.object(chat_route, "generate_response") as general,
        ):
            response = self.post_chat(
                "first",
                "What does company policy say?",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer_mode"], "insufficient_evidence")
        self.assertIn("couldn't find relevant information", response.json()["response"])
        self.assertEqual(response.json()["citations"], [])
        grounded.assert_not_called()
        general.assert_not_called()

        with Session(self.engine) as session:
            assistant_message = session.scalar(
                select(Message).where(Message.role == "assistant")
            )
            self.assertEqual(assistant_message.answer_mode, "insufficient_evidence")
            self.assertEqual(assistant_message.citations, [])

    def test_embedding_failure_does_not_fall_back_to_general_generation(self):
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                side_effect=EmbeddingServiceError(
                    "embedding_provider_unavailable",
                    "Gemini embedding is temporarily unavailable.",
                    retriable=True,
                ),
            ),
            patch.object(chat_route, "generate_grounded_response") as grounded,
            patch.object(chat_route, "generate_response") as general,
        ):
            response = self.post_chat(
                "first",
                "What does company policy say?",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("embedding_provider_unavailable", response.text)
        grounded.assert_not_called()
        general.assert_not_called()

    def test_grounded_generation_failure_does_not_fall_back_or_persist_messages(self):
        result = self.make_retrieval_result()
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[result],
            ) as retrieve,
            patch.object(
                chat_route,
                "generate_grounded_response",
                side_effect=LLMProviderError("grounded provider failure"),
            ) as grounded,
            patch.object(chat_route, "generate_response") as general,
        ):
            response = self.post_chat(
                "first",
                "What does company policy say?",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 502)
        retrieve.assert_called_once()
        grounded.assert_called_once()
        general.assert_not_called()
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count(Conversation.id))), 0)
            self.assertEqual(session.scalar(select(func.count(Message.id))), 0)

    def test_labeled_answerability_challenge(self):
        # Each row is one labeled claim. Include a valid citation with a false
        # claim so the scorer distinguishes reference integrity from support.
        passage = self.make_retrieval_result(text="The sensor return deadline is 14 May.")
        self.persist_citation_source(passage)
        source = str(passage.source.chunk_id)
        cases = [
            ("When is the sensor due?", True, "14 May", [source], True),
            ("Which month?", True, "May", [source], True),
            ("Who pays?", False, "The supplier", [], False),
            ("How much is freight?", False, "47 credits", [source], False),
            ("What is its weight?", False, "7 kg", [source, "unknown"], False),
            ("What is the deadline?", True, "Insufficient evidence", [], False),
        ]
        from app.services.rag_evaluation import unsupported_numbers
        flagged = 0
        correct = tp = predicted = negatives = valid = supported = answered = 0
        for query, answerable, answer, ids, supports in cases:
            with patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[passage]), patch.object(
                chat_route, "generate_grounded_response", return_value=GroundedGeneration(answer, ids)
            ):
                response = self.post_chat("first", query, answer_mode="grounded")
            self.assertEqual(response.status_code, 200)
            body = response.json()
            abstains = body["answer_mode"] == "insufficient_evidence"
            correct += abstains != answerable
            tp += abstains and not answerable
            predicted += abstains
            negatives += not answerable
            if not abstains:
                answered += 1
                valid += [c["chunk_id"] for c in body["citations"]] == [source]
                supported += supports
                flagged += bool(unsupported_numbers(body["response"], [passage.text]))
        print("Answerability challenge: correct,total,true_abstain,predicted_abstain,unanswerable,valid,supported,answered",
              correct, len(cases), tp, predicted, negatives, valid, supported, answered)
        print("Numeric review flags:", flagged)
        self.assertEqual(valid, answered)
        self.assertGreaterEqual(tp, 2)
        self.assertGreaterEqual(correct, 4)
        self.assertEqual(flagged, answered - supported)

    def test_empty_grounded_citation_ids_return_insufficient_evidence(self):
        self._assert_uncited_grounded_answer_is_rejected([])

    def test_fabricated_grounded_citation_ids_return_insufficient_evidence(self):
        self._assert_uncited_grounded_answer_is_rejected([str(uuid.uuid4())])

    def test_model_cannot_cite_known_inaccessible_private_chunk(self):
        private_result = self.make_retrieval_result(
            text="PRIVATE fixture content must never be supplied to the model."
        )
        self.persist_citation_source(private_result, visibility="PRIVATE")
        allowed_result = self.make_retrieval_result(text="Public company policy.")
        generated_answer = "Answer based on an inaccessible private source."

        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[allowed_result],
            ),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer=generated_answer,
                    citation_ids=[str(private_result.source.chunk_id), str(allowed_result.source.chunk_id)],
                ),
            ) as grounded,
            patch.object(chat_route, "generate_response") as general,
        ):
            response = self.post_chat(
                "first",
                "What does company policy say?",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["response"],
            chat_route.INSUFFICIENT_EVIDENCE_RESPONSE,
        )
        self.assertEqual(response.json()["answer_mode"], "insufficient_evidence")
        self.assertEqual(response.json()["citations"], [])
        self.assertNotIn(generated_answer, response.text)
        self.assertNotIn(str(private_result.source.chunk_id), response.text)
        supplied_evidence = grounded.call_args.args[1]
        self.assertEqual(
            [item.source_id for item in supplied_evidence],
            [str(allowed_result.source.chunk_id)],
        )
        self.assertNotIn(
            "PRIVATE fixture content",
            " ".join(item.text for item in supplied_evidence),
        )
        general.assert_not_called()

    def _assert_uncited_grounded_answer_is_rejected(self, citation_ids):
        result = self.make_retrieval_result()
        generated_answer = "Uncited generated answer must not be exposed."
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[result],
            ),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer=generated_answer,
                    citation_ids=citation_ids,
                ),
            ),
            patch.object(chat_route, "generate_response") as general,
        ):
            response = self.post_chat(
                "first",
                "What does company policy say?",
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["response"],
            chat_route.INSUFFICIENT_EVIDENCE_RESPONSE,
        )
        self.assertNotIn(generated_answer, response.text)
        self.assertEqual(response.json()["answer_mode"], "insufficient_evidence")
        self.assertEqual(response.json()["citations"], [])
        general.assert_not_called()
        with Session(self.engine) as session:
            assistant_message = session.scalar(
                select(Message).where(Message.role == "assistant")
            )
            self.assertEqual(
                assistant_message.content,
                chat_route.INSUFFICIENT_EVIDENCE_RESPONSE,
            )
            self.assertEqual(assistant_message.answer_mode, "insufficient_evidence")
            self.assertEqual(assistant_message.citations, [])

    def test_citations_are_allowlisted_persisted_and_serialized(self):
        result = self.make_retrieval_result()
        self.persist_citation_source(result)
        fabricated_id = str(uuid.uuid4())
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[result],
            ),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="The policy says 20 days.",
                    citation_ids=[
                        str(result.source.chunk_id),
                        str(result.source.chunk_id),
                    ],
                ),
            ),
        ):
            response = self.post_chat(
                "first",
                "How much leave?",
                answer_mode="grounded",
            )

        expected_citation = {
            "document_id": str(result.source.document_id),
            "document_version_id": str(result.source.document_version_id),
            "chunk_id": str(result.source.chunk_id),
            "document_title": "Employee Handbook",
            "page_number": 12,
            "paragraph_number": 4,
            "heading": "Annual leave",
        }
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["response"], "The policy says 20 days.")
        self.assertEqual(response.json()["answer_mode"], "grounded")
        self.assertEqual(response.json()["citations"], [expected_citation])
        self.assertNotIn(fabricated_id, response.text)
        history = self.client.get(
            f"/api/chat/conversations/{response.json()['conversation_id']}",
            headers={
                "Authorization": f"Bearer {self.tokens['first']}",
            },
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            history.json()["messages"][-1]["answer_mode"],
            "grounded",
        )
        self.assertEqual(
            history.json()["messages"][-1]["citations"],
            [expected_citation],
        )
        self.assertNotIn("authorization_policy_version", history.text)

        with Session(self.engine) as session:
            assistant_message = session.scalar(
                select(Message).where(Message.role == "assistant")
            )
            self.assertEqual(assistant_message.answer_mode, "grounded")
            self.assertEqual(
                assistant_message.citations,
                [{**expected_citation, "authorization_policy_version": 1}],
            )

    def test_history_redacts_grounded_answers_when_cited_access_is_revoked(self):
        result = self.make_retrieval_result(text="Confidential restructuring details.")
        self.persist_citation_source(result, visibility="PRIVATE", owner="first")
        with Session(self.engine) as session:
            conversation = Conversation(
                user_id=self.user_ids["first"],
                title="Confidential question",
            )
            session.add(conversation)
            session.flush()
            message = Message(
                conversation_id=conversation.id,
                role="assistant",
                content="The confidential plan says...",
                answer_mode="grounded",
                citations=[
                    {
                        "document_id": str(result.source.document_id),
                        "document_version_id": str(result.source.document_version_id),
                        "chunk_id": str(result.source.chunk_id),
                        "document_title": result.source.document_title,
                        "page_number": result.source.page_number,
                        "paragraph_number": result.source.paragraph_number,
                        "heading": result.source.heading,
                    }
                ],
            )
            session.add(message)
            session.commit()
            conversation_id = conversation.id
            message_id = message.id

        response = self.client.get(
            f"/api/chat/conversations/{conversation_id}",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        )

        self.assertEqual(response.status_code, 200)
        redacted = response.json()["messages"][0]
        self.assertEqual(redacted["answer_mode"], "insufficient_evidence")
        self.assertEqual(redacted["content"], chat_route.REDACTED_HISTORY_RESPONSE)
        self.assertEqual(redacted["citations"], [])
        self.assertNotIn("Confidential restructuring", response.text)
        self.assertNotIn(str(result.source.document_id), response.text)

        with Session(self.engine) as session:
            stored_message = session.get(Message, message_id)
            self.assertEqual(stored_message.content, "The confidential plan says...")
            self.assertEqual(stored_message.answer_mode, "grounded")
            self.assertEqual(len(stored_message.citations), 1)

    def test_history_redacts_legacy_grounded_answer_without_policy_metadata(self):
        result = self.make_retrieval_result()
        self.persist_citation_source(result, visibility="COMPANY")
        with Session(self.engine) as session:
            conversation = Conversation(
                user_id=self.user_ids["first"],
                title="Legacy company question",
            )
            session.add(conversation)
            session.flush()
            session.add(
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content="A legacy grounded answer.",
                    answer_mode="grounded",
                    citations=[
                        {
                            "document_id": str(result.source.document_id),
                            "document_version_id": str(result.source.document_version_id),
                            "chunk_id": str(result.source.chunk_id),
                            "document_title": result.source.document_title,
                            "page_number": result.source.page_number,
                            "paragraph_number": result.source.paragraph_number,
                            "heading": result.source.heading,
                        }
                    ],
                )
            )
            session.commit()
            conversation_id = conversation.id

        response = self.client.get(
            f"/api/chat/conversations/{conversation_id}",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        )

        self.assertEqual(response.status_code, 200)
        history_message = response.json()["messages"][0]
        self.assertEqual(
            history_message["content"],
            chat_route.REDACTED_HISTORY_RESPONSE,
        )
        self.assertEqual(history_message["citations"], [])

    def test_history_redacts_when_uncited_supplied_document_is_reclassified(self):
        cited = self.make_retrieval_result(text="Public handbook detail.")
        uncited = self.make_retrieval_result(text="HR-only salary details.")
        self.persist_citation_source(cited)
        self.persist_citation_source(uncited)
        with (
            patch.object(
                chat_route.document_retrieval_service,
                "retrieve",
                return_value=[cited, uncited],
            ),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="Combined answer using both supplied sources.",
                    citation_ids=[str(cited.source.chunk_id)],
                ),
            ),
        ):
            answer = self.post_chat("first", "Tell me the policy", answer_mode="grounded")
        self.assertEqual(answer.status_code, 200)
        with Session(self.engine) as session:
            dependency_rows = session.scalars(
                select(MessageEvidenceDependency).where(
                    MessageEvidenceDependency.was_supplied.is_(True)
                )
            ).all()
            self.assertEqual(len(dependency_rows), 2)
            self.assertEqual(sum(item.was_cited for item in dependency_rows), 1)
            session.get(Document, uncited.source.document_id).visibility = "HR_ONLY"
            session.commit()

        history = self.client.get(
            f"/api/chat/conversations/{answer.json()['conversation_id']}",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            history.json()["messages"][-1]["content"],
            chat_route.REDACTED_HISTORY_RESPONSE,
        )
        self.assertNotIn("Combined answer", history.text)
        self.assertNotIn("salary details", history.text)

    def test_deleted_document_dependency_redacts_history(self):
        result = self.make_retrieval_result(text="Deletion test secret.")
        self.persist_citation_source(result)
        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[result]),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="Deletion test answer.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ),
        ):
            answer = self.post_chat("first", "Question", answer_mode="grounded")
        with Session(self.engine) as session:
            session.get(Document, result.source.document_id).deleted_at = datetime.now(UTC)
            session.commit()
        history = self.client.get(
            f"/api/chat/conversations/{answer.json()['conversation_id']}",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["messages"][-1]["content"], chat_route.REDACTED_HISTORY_RESPONSE)

    def test_hr_loses_history_access_after_document_becomes_private(self):
        self.create_user_with_role("hr_user", "hr")
        result = self.make_retrieval_result(text="Former HR-only material.")
        self.persist_citation_source(result, visibility="HR_ONLY")
        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[result]),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="HR answer.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ),
        ):
            response = self.client.post(
                "/api/chat",
                headers={"Authorization": f"Bearer {self.tokens['hr_user']}"},
                json={"message": "Question", "answer_mode": "grounded"},
            )
        self.assertEqual(response.status_code, 200)
        with Session(self.engine) as session:
            session.get(Document, result.source.document_id).visibility = "PRIVATE"
            session.commit()
        history = self.client.get(
            f"/api/chat/conversations/{response.json()['conversation_id']}",
            headers={"Authorization": f"Bearer {self.tokens['hr_user']}"},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["messages"][-1]["content"], chat_route.REDACTED_HISTORY_RESPONSE)

    def test_role_demotion_during_generation_discards_answer(self):
        admin_id = self.create_user_with_role("admin_user", "admin")
        result = self.make_retrieval_result(text="Private admin source.")
        self.persist_citation_source(result, visibility="PRIVATE")
        request_session = []

        def retrieve(session, **_kwargs):
            request_session.append(session)
            return [result]

        def generate(_message, _evidence):
            employee_role = request_session[0].scalar(
                select(Role).where(Role.name == "employee")
            )
            request_session[0].get(User, admin_id).role = employee_role
            request_session[0].commit()
            return GroundedGeneration(
                answer="Must not escape after demotion.",
                citation_ids=[str(result.source.chunk_id)],
            )

        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", side_effect=retrieve),
            patch.object(chat_route, "generate_grounded_response", side_effect=generate),
        ):
            response = self.client.post(
                "/api/chat",
                headers={"Authorization": f"Bearer {self.tokens['admin_user']}"},
                json={"message": "Question", "answer_mode": "grounded"},
            )
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("Must not escape", response.text)

    def test_reclassification_during_generation_discards_answer(self):
        result = self.make_retrieval_result(text="Sensitive content.")
        self.persist_citation_source(result)
        request_session = []

        def retrieve(session, **_kwargs):
            request_session.append(session)
            return [result]

        def generate(_message, _evidence):
            request_session[0].get(Document, result.source.document_id).visibility = "HR_ONLY"
            request_session[0].commit()
            return GroundedGeneration(
                answer="Must not escape.",
                citation_ids=[str(result.source.chunk_id)],
            )

        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", side_effect=retrieve),
            patch.object(chat_route, "generate_grounded_response", side_effect=generate),
        ):
            response = self.post_chat("first", "Question", answer_mode="grounded")
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("Must not escape", response.text)
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count(Message.id))), 0)

    def test_deactivation_during_generation_rejects_existing_token(self):
        result = self.make_retrieval_result(text="Account revocation secret.")
        self.persist_citation_source(result)
        request_session = []

        def retrieve(session, **_kwargs):
            request_session.append(session)
            return [result]

        def generate(_message, _evidence):
            request_session[0].get(User, self.user_ids["first"]).is_active = False
            request_session[0].commit()
            return GroundedGeneration(
                answer="Must not escape.",
                citation_ids=[str(result.source.chunk_id)],
            )

        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", side_effect=retrieve),
            patch.object(chat_route, "generate_grounded_response", side_effect=generate),
        ):
            response = self.post_chat("first", "Question", answer_mode="grounded")
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("Must not escape", response.text)
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(func.count(Message.id))), 0)

    def test_rejects_client_supplied_user_id(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.post_chat(
                "first",
                "Hi",
                user_id=str(self.user_ids["second"]),
            )

        self.assertEqual(response.status_code, 422)
        generate_response.assert_not_called()

    def test_maps_provider_failure_without_exposing_details(self):
        with (
            patch.object(
                chat_route,
                "generate_response",
                side_effect=LLMProviderError("internal provider details"),
            ),
            self.assertLogs("app.routes.chat", level="ERROR"),
        ):
            response = self.post_chat("first", "Hi")

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("internal provider details", response.text)

    def test_maps_rate_limit(self):
        with (
            patch.object(
                chat_route,
                "generate_response",
                side_effect=LLMRateLimitError("internal rate-limit details"),
            ),
            self.assertLogs("app.routes.chat", level="WARNING"),
        ):
            response = self.post_chat("first", "Hi")

        self.assertEqual(response.status_code, 429)
        self.assertIn("rate limited", response.json()["detail"])
        self.assertNotIn("internal rate-limit details", response.text)

    def test_owner_can_retrieve_and_continue_conversation(self):
        with patch.object(chat_route, "generate_response", return_value="First reply"):
            initial = self.post_chat("first", "First question")
        conversation_id = initial.json()["conversation_id"]

        with patch.object(chat_route, "generate_response", return_value="Second reply"):
            continued = self.post_chat(
                "first",
                "Second question",
                conversation_id=conversation_id,
            )
        history = self.client.get(
            f"/api/chat/conversations/{conversation_id}",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        )
        listed = self.client.get(
            "/api/chat/conversations",
            headers={"Authorization": f"Bearer {self.tokens['first']}"},
        )

        self.assertEqual(continued.status_code, 200)
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            [message["content"] for message in history.json()["messages"]],
            ["First question", "First reply", "Second question", "Second reply"],
        )
        self.assertEqual(
            [message["answer_mode"] for message in history.json()["messages"]],
            ["general"] * 4,
        )
        self.assertEqual(
            [message["citations"] for message in history.json()["messages"]],
            [[], [], [], []],
        )
        self.assertEqual([item["id"] for item in listed.json()], [conversation_id])

    def test_follow_up_receives_chronological_history_without_current_message(self):
        with patch.object(chat_route, "generate_response", return_value="18 days"):
            first = self.post_chat("first", "What is the annual leave entitlement?")
        conversation_id = first.json()["conversation_id"]
        captured = []

        def generate(question, *, history):
            captured.append((question, history))
            return "During probation, the same entitlement applies."

        with patch.object(chat_route, "generate_response", side_effect=generate):
            follow_up = self.post_chat(
                "first",
                "What about during probation?",
                conversation_id=conversation_id,
            )

        self.assertEqual(follow_up.status_code, 200)
        self.assertEqual(captured[0][0], "What about during probation?")
        self.assertEqual(
            [(item.role, item.content) for item in captured[0][1]],
            [
                ("user", "What is the annual leave entitlement?"),
                ("assistant", "18 days"),
            ],
        )
        self.assertNotIn(
            "What about during probation?",
            [item.content for item in captured[0][1]],
        )

        third_history = []

        def third_generate(_question, *, history):
            third_history.extend(history)
            return "The leave is still prorated."

        with patch.object(chat_route, "generate_response", side_effect=third_generate):
            third = self.post_chat(
                "first",
                "And is it prorated?",
                conversation_id=conversation_id,
            )
        self.assertEqual(third.status_code, 200)
        self.assertEqual(
            [item.content for item in third_history],
            [
                "What is the annual leave entitlement?",
                "18 days",
                "What about during probation?",
                "During probation, the same entitlement applies.",
            ],
        )

    def test_empty_history_skips_token_counting(self):
        with (
            patch.object(
                chat_route.history_token_counter,
                "count_tokens",
                side_effect=AssertionError("empty history must not be counted"),
            ),
            patch.object(chat_route, "generate_response", return_value="Hello") as generate,
        ):
            response = self.post_chat("first", "Hello")
        self.assertEqual(response.status_code, 200)
        generate.assert_called_once_with("Hello")

    def test_configured_message_limit_keeps_only_latest_messages(self):
        with patch.object(
            chat_route,
            "generate_response",
            side_effect=["Answer one", "Answer two", "Answer three"],
        ):
            first = self.post_chat("first", "Question one")
            self.post_chat(
                "first",
                "Question two",
                conversation_id=first.json()["conversation_id"],
            )
            self.post_chat(
                "first",
                "Question three",
                conversation_id=first.json()["conversation_id"],
            )
        captured = []

        def generate(_question, *, history):
            captured.extend(history)
            return "Answer four"

        with patch.dict(os.environ, {"CHAT_HISTORY_MAX_MESSAGES": "2"}):
            get_settings.cache_clear()
            try:
                with patch.object(chat_route, "generate_response", side_effect=generate):
                    response = self.post_chat(
                        "first",
                        "Question four",
                        conversation_id=first.json()["conversation_id"],
                    )
            finally:
                get_settings.cache_clear()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item.content for item in captured],
            ["Question three", "Answer three"],
        )

    def test_conversation_context_never_crosses_conversation_ids(self):
        with patch.object(chat_route, "generate_response", side_effect=["Answer A", "Answer B"]):
            conversation_a = self.post_chat("first", "Question from A")
            conversation_b = self.post_chat("first", "Question from B")
        captured = []

        def generate(_question, *, history):
            captured.extend(history)
            return "A follow-up answer"

        with patch.object(chat_route, "generate_response", side_effect=generate):
            continued = self.post_chat(
                "first",
                "Continue A",
                conversation_id=conversation_a.json()["conversation_id"],
            )

        self.assertEqual(continued.status_code, 200)
        self.assertNotEqual(
            conversation_a.json()["conversation_id"],
            conversation_b.json()["conversation_id"],
        )
        self.assertEqual(
            [item.content for item in captured],
            ["Question from A", "Answer A"],
        )

    def test_inaccessible_grounded_history_is_not_reused_but_general_history_is(self):
        result = self.make_retrieval_result(text="Confidential probation exception.")
        self.persist_citation_source(result)
        with patch.object(chat_route, "generate_response", return_value="A general aside"):
            general = self.post_chat("first", "Remember this harmless detail")
        conversation_id = general.json()["conversation_id"]
        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[result]),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="Confidential probation exception details.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ),
        ):
            grounded = self.post_chat(
                "first",
                "What exception applies?",
                conversation_id=conversation_id,
                answer_mode="grounded",
            )
        with patch.object(
            chat_route,
            "generate_response",
            return_value="A follow-up derived from the accessible grounded turn.",
        ):
            dependent_general = self.post_chat(
                "first",
                "Can you explain that more simply?",
                conversation_id=conversation_id,
            )
        with Session(self.engine) as session:
            dependent_assistant = session.scalar(
                select(Message).where(
                    Message.conversation_id == uuid.UUID(conversation_id),
                    Message.role == "assistant",
                    Message.content == "A follow-up derived from the accessible grounded turn.",
                )
            )
            inherited_provenance = session.scalars(
                select(MessageEvidenceDependency).where(
                    MessageEvidenceDependency.message_id == dependent_assistant.id
                )
            ).all()
            self.assertEqual(len(inherited_provenance), 1)
            self.assertFalse(inherited_provenance[0].was_retrieved)
            self.assertTrue(inherited_provenance[0].was_supplied)
        with Session(self.engine) as session:
            session.get(Document, result.source.document_id).visibility = "HR_ONLY"
            session.commit()

        captured = []

        def generate(_question, *, history):
            captured.extend(history)
            return "A safe general answer"

        with patch.object(chat_route, "generate_response", side_effect=generate):
            follow_up = self.post_chat(
                "first",
                "Can you summarize?",
                conversation_id=conversation_id,
            )

        self.assertEqual(grounded.status_code, 200)
        self.assertEqual(dependent_general.status_code, 200)
        self.assertEqual(follow_up.status_code, 200)
        self.assertIn("A general aside", [item.content for item in captured])
        self.assertNotIn("Confidential probation exception details", str(captured))
        self.assertIn(chat_route.REDACTED_HISTORY_RESPONSE, [item.content for item in captured])

    def test_deleted_grounded_dependency_is_not_reused_as_context(self):
        result = self.make_retrieval_result(text="Deleted source secret.")
        self.persist_citation_source(result)
        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[result]),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="Deleted source answer.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ),
        ):
            initial = self.post_chat("first", "Question", answer_mode="grounded")
        with Session(self.engine) as session:
            session.get(Document, result.source.document_id).deleted_at = datetime.now(UTC)
            session.commit()
        captured = []

        def generate(_question, *, history):
            captured.extend(history)
            return "Safe response"

        with patch.object(chat_route, "generate_response", side_effect=generate):
            response = self.post_chat(
                "first",
                "Follow up",
                conversation_id=initial.json()["conversation_id"],
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Deleted source answer", str(captured))
        self.assertIn(chat_route.REDACTED_HISTORY_RESPONSE, [item.content for item in captured])

    def test_revocation_during_memory_generation_discards_answer(self):
        result = self.make_retrieval_result(text="Memory revocation secret.")
        self.persist_citation_source(result)
        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", return_value=[result]),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="Memory answer.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ),
        ):
            initial = self.post_chat("first", "Question", answer_mode="grounded")

        def generate(_question, *, history):
            self.assertIn("Memory answer.", [item.content for item in history])
            with Session(self.engine) as session:
                session.get(Document, result.source.document_id).visibility = "HR_ONLY"
                session.commit()
            return "Must not persist after memory access is revoked."

        with patch.object(chat_route, "generate_response", side_effect=generate):
            follow_up = self.post_chat(
                "first",
                "What about another detail?",
                conversation_id=initial.json()["conversation_id"],
            )

        self.assertEqual(follow_up.status_code, 409)
        self.assertNotIn("Must not persist", follow_up.text)
        with Session(self.engine) as session:
            persisted = session.scalars(
                select(Message).where(Message.conversation_id == uuid.UUID(initial.json()["conversation_id"]))
            ).all()
            self.assertEqual(len(persisted), 2)

    def test_grounded_follow_up_retrieval_uses_previous_user_question(self):
        with patch.object(chat_route, "generate_response", return_value="18 days"):
            initial = self.post_chat("first", "What is the annual leave entitlement?")
        conversation_id = uuid.UUID(initial.json()["conversation_id"])
        result = self.make_retrieval_result(text="During probation, annual leave is prorated.")
        self.persist_citation_source(result)
        retrieval_queries = []

        def retrieve(_session, *, query, user):
            self.assertEqual(user.id, self.user_ids["first"])
            retrieval_queries.append(query)
            return [result]

        with (
            patch.object(chat_route.document_retrieval_service, "retrieve", side_effect=retrieve),
            patch.object(
                chat_route,
                "generate_grounded_response",
                return_value=GroundedGeneration(
                    answer="The entitlement is prorated during probation.",
                    citation_ids=[str(result.source.chunk_id)],
                ),
            ),
        ):
            response = self.post_chat(
                "first",
                "What about during probation?",
                conversation_id=str(conversation_id),
                answer_mode="grounded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("What is the annual leave entitlement?", retrieval_queries[0])
        self.assertIn("What about during probation?", retrieval_queries[0])

    def test_other_user_cannot_retrieve_or_continue_conversation(self):
        with patch.object(chat_route, "generate_response", return_value="Hello"):
            initial = self.post_chat("first", "Hi")
        conversation_id = initial.json()["conversation_id"]
        second_headers = {
            "Authorization": f"Bearer {self.tokens['second']}",
        }

        history = self.client.get(
            f"/api/chat/conversations/{conversation_id}",
            headers=second_headers,
        )
        other_user_list = self.client.get(
            "/api/chat/conversations",
            headers=second_headers,
        )
        with patch.object(chat_route, "generate_response") as generate_response:
            continued = self.client.post(
                "/api/chat",
                headers=second_headers,
                json={"message": "Not mine", "conversation_id": conversation_id},
            )

        self.assertEqual(history.status_code, 404)
        self.assertEqual(continued.status_code, 404)
        self.assertEqual(other_user_list.status_code, 200)
        self.assertEqual(other_user_list.json(), [])
        self.assertEqual(history.json()["detail"], "Conversation not found.")
        generate_response.assert_not_called()

    def test_history_endpoints_require_authentication(self):
        self.assertEqual(
            self.client.get("/api/chat/conversations").status_code,
            401,
        )


if __name__ == "__main__":
    unittest.main()
