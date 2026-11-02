import unittest
import uuid

from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Conversation, Message, Role, User


class UserRoleModelTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_models_define_expected_fields_and_constraints(self):
        inspector = inspect(self.engine)

        self.assertEqual(
            set(inspector.get_table_names()),
            {"conversations", "messages", "roles", "users"},
        )
        user_columns = {column["name"] for column in inspector.get_columns("users")}
        self.assertEqual(
            user_columns,
            {
                "id",
                "name",
                "email",
                "password_hash",
                "role_id",
                "is_active",
                "created_at",
                "updated_at",
            },
        )
        self.assertEqual(
            {column["name"] for column in inspector.get_columns("roles")},
            {"id", "name", "description"},
        )
        self.assertEqual(len(inspector.get_unique_constraints("users")), 1)
        self.assertEqual(
            inspector.get_foreign_keys("users")[0]["referred_table"],
            "roles",
        )
        self.assertEqual(
            {column["name"] for column in inspector.get_columns("conversations")},
            {"id", "user_id", "title", "created_at", "updated_at"},
        )
        self.assertEqual(
            {column["name"] for column in inspector.get_columns("messages")},
            {"id", "conversation_id", "role", "content", "created_at"},
        )
        self.assertEqual(
            inspector.get_foreign_keys("conversations")[0]["referred_table"],
            "users",
        )
        self.assertEqual(
            inspector.get_foreign_keys("messages")[0]["referred_table"],
            "conversations",
        )

    def test_user_and_role_relationship_round_trip(self):
        role = Role(name="employee", description="Company employee")
        user = User(
            name="Example User",
            email="example@example.test",
            password_hash="test-hash",
            role=role,
        )
        self.session.add(user)
        self.session.commit()

        loaded_user = self.session.get(User, user.id)
        self.assertIsNotNone(loaded_user)
        self.assertEqual(loaded_user.role.name, "employee")
        self.assertEqual(role.users[0].email, "example@example.test")
        self.assertIsInstance(loaded_user.id, uuid.UUID)
        self.assertTrue(loaded_user.is_active)
        self.assertIsNotNone(loaded_user.created_at)
        self.assertIsNotNone(loaded_user.updated_at)

    def test_email_must_be_unique(self):
        role = Role(name="employee")
        self.session.add_all(
            [
                role,
                User(
                    name="First User",
                    email="duplicate@example.test",
                    password_hash="first-hash",
                    role=role,
                ),
            ]
        )
        self.session.commit()
        self.session.add(
            User(
                name="Second User",
                email="duplicate@example.test",
                password_hash="second-hash",
                role=role,
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_conversations_and_messages_are_associated_with_user(self):
        role = Role(name="employee")
        user = User(
            name="Chat User",
            email="chat@example.test",
            password_hash="test-hash",
            role=role,
        )
        conversation = Conversation(title="Chat history", user=user)
        conversation.messages.append(
            Message(role="user", content="Hello")
        )
        self.session.add(conversation)
        self.session.commit()

        loaded_user = self.session.get(User, user.id)
        self.assertEqual(loaded_user.conversations[0].title, "Chat history")
        self.assertEqual(
            loaded_user.conversations[0].messages[0].content,
            "Hello",
        )


if __name__ == "__main__":
    unittest.main()
