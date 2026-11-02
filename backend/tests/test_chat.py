import os
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.config import get_settings
from app.database import Base, get_db
from app.models import Conversation, Message, Role, User
from app.main import app
from app.routes import chat as chat_route
from app.services.auth import create_access_token
from app.services.llm_service import LLMProviderError, LLMRateLimitError


JWT_TEST_SECRET = "chat-test-secret-that-is-long-enough-123456"


class ChatRouteTests(unittest.TestCase):
    def setUp(self):
        self.settings_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": JWT_TEST_SECRET,
                "JWT_ACCESS_TOKEN_EXPIRE_MINUTES": "30",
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
        self.client = TestClient(app)
        self.tokens = {
            name: create_access_token(user_id)
            for name, user_id in self.user_ids.items()
        }

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        get_settings.cache_clear()
        self.settings_patch.stop()

    def post_chat(self, user: str, message: str, **extra):
        return self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {self.tokens[user]}"},
            json={"message": message, **extra},
        )

    def test_rejects_unauthenticated_chat(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.client.post("/api/chat", json={"message": "Hi"})

        self.assertEqual(response.status_code, 401)
        generate_response.assert_not_called()

    def test_rejects_empty_message_for_authenticated_user(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.post_chat("first", "  ")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Message cannot be empty.")
        generate_response.assert_not_called()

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
        self.assertEqual([item["id"] for item in listed.json()], [conversation_id])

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
