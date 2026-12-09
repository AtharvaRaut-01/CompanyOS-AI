import unittest
import uuid

from sqlalchemy import Integer, create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    Conversation,
    Document,
    DocumentChunk,
    DocumentManagementGrant,
    DocumentReadGrant,
    DocumentVersion,
    IngestionJob,
    Message,
    MessageEvidenceDependency,
    Role,
    User,
)


class UserRoleModelTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_models_define_expected_fields_and_constraints(self):
        inspector = inspect(self.engine)

        self.assertEqual(
            set(inspector.get_table_names()),
            {
                "admin_audit_logs",
                "conversations",
                "document_chunks",
                "document_management_grants",
                "document_read_grants",
                "document_versions",
                "documents",
                "ingestion_jobs",
                "messages",
                "message_evidence_dependencies",
                "roles",
                "users",
                "okf_graph_builds",
                "okf_concepts",
                "okf_concept_sources",
                "okf_edges",
                "okf_reference_batches",
                "okf_references",
                "okf_reference_issues",
                "okf_semantic_runs",
                "okf_semantic_vectors",
                "okf_semantic_dependencies",
                "okf_semantic_candidates",
            },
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
                "is_verified",
                "must_change_password",
                "password_changed_at",
                "auth_version",
                "created_at",
                "updated_at",
            },
        )
        auth_version = User.__table__.c.auth_version
        self.assertIsInstance(auth_version.type, Integer)
        self.assertFalse(auth_version.nullable)
        self.assertEqual(auth_version.default.arg, 0)
        self.assertEqual(str(auth_version.server_default.arg), "0")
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
            {
                "id",
                "conversation_id",
                "role",
                "content",
                "answer_mode",
                "citations",
                "created_at",
            },
        )
        self.assertIn(
            "embedding",
            {column["name"] for column in inspector.get_columns("document_chunks")},
        )
        self.assertEqual(
            {
                "id",
                "owner_id",
                "title",
                "original_filename",
                "visibility",
                "active_version_id",
                "metadata",
                "created_at",
                "updated_at",
                "deleted_at",
            },
            {column["name"] for column in inspector.get_columns("documents")},
        )
        self.assertEqual(
            len(inspector.get_unique_constraints("document_read_grants")),
            1,
        )
        self.assertEqual(
            len(inspector.get_unique_constraints("document_management_grants")),
            1,
        )
        self.assertEqual(
            inspector.get_foreign_keys("conversations")[0]["referred_table"],
            "users",
        )
        self.assertEqual(
            inspector.get_foreign_keys("messages")[0]["referred_table"],
            "conversations",
        )
        self.assertEqual(
            {
                "id",
                "actor_user_id",
                "action",
                "target_type",
                "target_id",
                "details",
                "created_at",
            },
            {
                column["name"]
                for column in inspector.get_columns("admin_audit_logs")
            },
        )
        self.assertEqual(
            inspector.get_foreign_keys("admin_audit_logs")[0]["referred_table"],
            "users",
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
        self.assertFalse(loaded_user.is_verified)
        self.assertFalse(loaded_user.must_change_password)
        self.assertEqual(loaded_user.auth_version, 0)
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
        self.assertEqual(
            loaded_user.conversations[0].messages[0].answer_mode,
            "general",
        )
        self.assertEqual(
            loaded_user.conversations[0].messages[0].citations,
            [],
        )

    def test_message_evidence_dependency_relationship_round_trip(self):
        role = Role(name="employee")
        owner = User(
            name="Evidence Owner",
            email="evidence@example.test",
            password_hash="test-hash",
            role=role,
        )
        conversation = Conversation(title="Evidence", user=owner)
        message = Message(role="assistant", content="Grounded", answer_mode="grounded")
        conversation.messages.append(message)
        dependency = MessageEvidenceDependency(
            document_id=uuid.uuid4(),
            document_version_id=uuid.uuid4(),
            chunk_id=uuid.uuid4(),
            was_retrieved=True,
            was_supplied=True,
            was_cited=False,
        )
        message.evidence_dependencies.append(dependency)
        self.session.add(conversation)
        self.session.commit()

        loaded = self.session.get(Message, message.id)
        self.assertEqual(len(loaded.evidence_dependencies), 1)
        self.assertTrue(loaded.evidence_dependencies[0].was_supplied)
        self.assertFalse(loaded.evidence_dependencies[0].was_cited)

    def test_document_version_chunk_and_grant_relationships(self):
        role = Role(name="employee")
        owner = User(
            name="Document Owner",
            email="owner@example.test",
            password_hash="owner-hash",
            role=role,
        )
        reader = User(
            name="Document Reader",
            email="reader@example.test",
            password_hash="reader-hash",
            role=role,
        )
        document = Document(
            owner=owner,
            title="Employee Handbook",
            original_filename="handbook.pdf",
            visibility="PRIVATE",
            document_metadata={"source": "test"},
        )
        version = DocumentVersion(
            document=document,
            version_number=1,
            content_hash="a" * 64,
            storage_key="documents/handbook-v1.pdf",
            file_size=1024,
            extraction_status="complete",
            embedding_status="complete",
            embedding_model="gemini-embedding-2",
            embedding_dimensions=768,
            extractor_version="test-extractor",
        )
        document.active_version = version
        version.chunks.append(
            DocumentChunk(
                ordinal=0,
                text="The handbook describes company policies.",
                page_number=1,
                heading="Policies",
                structural_metadata={"kind": "paragraph"},
                token_count=7,
                embedding=[0.1] * 768,
            )
        )
        version.ingestion_job = IngestionJob(
            status="complete",
            attempt_count=1,
        )
        document.read_grants.append(
            DocumentReadGrant(user=reader, granted_by=owner)
        )
        document.management_grants.append(
            DocumentManagementGrant(user=reader, granted_by=owner)
        )
        self.session.add(document)
        self.session.commit()

        loaded_document = self.session.get(Document, document.id)
        self.assertEqual(loaded_document.owner.email, "owner@example.test")
        self.assertEqual(loaded_document.active_version.version_number, 1)
        self.assertEqual(loaded_document.active_version.chunks[0].ordinal, 0)
        self.assertEqual(len(loaded_document.active_version.chunks[0].embedding), 768)
        self.assertEqual(loaded_document.document_metadata, {"source": "test"})
        self.assertEqual(loaded_document.read_grants[0].user.email, "reader@example.test")
        self.assertEqual(
            loaded_document.management_grants[0].user.email,
            "reader@example.test",
        )
        self.assertEqual(len(owner.owned_documents), 1)
        self.assertEqual(
            loaded_document.active_version.ingestion_job.attempt_count,
            1,
        )

    def test_active_version_must_belong_to_its_document(self):
        role = Role(name="employee")
        user = User(
            name="Document Owner",
            email="active-version@example.test",
            password_hash="test-hash",
            role=role,
        )
        document = Document(
            owner=user,
            title="Document",
            original_filename="document.txt",
        )
        other_document = Document(
            owner=user,
            title="Other Document",
            original_filename="other.txt",
        )
        version = DocumentVersion(
            id=uuid.uuid4(),
            document=other_document,
            version_number=1,
            content_hash="b" * 64,
            storage_key="documents/other-v1.txt",
            file_size=1,
        )
        document.active_version_id = version.id
        self.session.add_all([document, other_document, version])

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_document_versions_are_retained_after_document_deletion_attempt(self):
        role = Role(name="employee")
        user = User(
            name="Document Owner",
            email="version-retention@example.test",
            password_hash="test-hash",
            role=role,
        )
        document = Document(
            owner=user,
            title="Versioned Document",
            original_filename="versioned.txt",
        )
        version = DocumentVersion(
            document=document,
            version_number=1,
            content_hash="c" * 64,
            storage_key="documents/versioned-v1.txt",
            file_size=10,
        )
        self.session.add(document)
        self.session.commit()

        self.session.delete(document)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        self.assertIsNotNone(self.session.get(DocumentVersion, version.id))


if __name__ == "__main__":
    unittest.main()
