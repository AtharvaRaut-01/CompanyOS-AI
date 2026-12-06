import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

from sqlalchemy import create_engine, null, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (
    Document,
    DocumentChunk,
    DocumentManagementGrant,
    DocumentReadGrant,
    DocumentVersion,
    Role,
    User,
)
from app.services.document_retrieval import (
    DocumentRetrievalService,
    RetrievalSource,
    _build_retrieval_statement,
    _retrieval_conditions,
)
from app.services.embedding_service import (
    EMBEDDING_DIMENSIONS,
    EmbeddingServiceError,
)


EMBEDDING_MODEL = "gemini-embedding-2"


class FakeEmbeddingService:
    def __init__(self, vector=None):
        self.vector = vector or [0.25] * EMBEDDING_DIMENSIONS
        self.calls = []

    def embed_texts(self, texts, *, document_title):
        self.calls.append((texts, document_title))
        return [self.vector]


class DocumentRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.roles = {
            name: Role(name=name) for name in ("employee", "hr", "admin")
        }
        self.users = {
            name: User(
                id=uuid.uuid4(),
                name=name.title(),
                email=f"{name}@example.test",
                password_hash="test-hash",
                role=self.roles[role],
                is_verified=True,
            )
            for name, role in (
                ("owner", "employee"),
                ("reader", "employee"),
                ("manager", "employee"),
                ("outsider", "employee"),
                ("hr_user", "hr"),
                ("admin", "admin"),
            )
        }
        self.session.add_all([*self.roles.values(), *self.users.values()])
        self.session.flush()
        self.chunks = {}
        self._add_document(
            "company",
            visibility="COMPANY",
        )
        self._add_document(
            "hr_only",
            visibility="HR_ONLY",
        )
        self._add_document(
            "private_owner",
            visibility="PRIVATE",
        )
        self._add_document(
            "private_read",
            visibility="PRIVATE",
            read_grants=("reader", "hr_user"),
        )
        self._add_document(
            "private_hr_owner",
            visibility="PRIVATE",
            owner="hr_user",
            read_grants=("hr_user",),
        )
        self._add_document(
            "private_management",
            visibility="PRIVATE",
            management_grants=("manager",),
        )
        self._add_document(
            "soft_deleted",
            visibility="COMPANY",
            deleted_at=datetime.now(UTC),
        )
        self._add_document(
            "inactive_version",
            visibility="COMPANY",
            active_version_number=2,
        )
        self._add_document(
            "incomplete_extraction",
            visibility="COMPANY",
            extraction_status="pending",
        )
        self._add_document(
            "incomplete_embedding",
            visibility="COMPANY",
            embedding_status="pending",
        )
        self._add_document(
            "null_embedding",
            visibility="COMPANY",
            embedding=None,
        )
        self.session.flush()
        self.session.execute(
            update(DocumentChunk)
            .where(DocumentChunk.id == self.chunks["null_embedding"].id)
            .values(embedding=null())
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _add_document(
        self,
        name,
        *,
        visibility,
        owner="owner",
        read_grants=(),
        management_grants=(),
        deleted_at=None,
        active_version_number=1,
        extraction_status="complete",
        embedding_status="complete",
        embedding=None,
    ):
        owner = self.users[owner]
        document = Document(
            id=uuid.uuid4(),
            owner=owner,
            title=f"{name.title()} Document",
            original_filename=f"{name}.txt",
            visibility=visibility,
            deleted_at=deleted_at,
        )
        version_ids = {}
        for number in {1, active_version_number}:
            version = DocumentVersion(
                id=uuid.uuid4(),
                document=document,
                version_number=number,
                content_hash=f"{number:064x}",
                storage_key=f"documents/{name}-v{number}.txt",
                file_size=20,
                extraction_status=extraction_status,
                embedding_status=embedding_status,
                embedding_model=EMBEDDING_MODEL,
                embedding_dimensions=EMBEDDING_DIMENSIONS,
            )
            version_ids[number] = version.id
            chunk = DocumentChunk(
                id=uuid.uuid4(),
                document_version_id=version.id,
                ordinal=0,
                text=f"Content for {name} version {number}",
                page_number=1,
                paragraph_number=2,
                heading="Source heading",
                structural_metadata={"kind": "paragraph"},
                embedding=(
                    [0.25] * EMBEDDING_DIMENSIONS
                    if embedding is None and name != "null_embedding"
                    else embedding
                ),
            )
            self.chunks[name if number == 1 else f"{name}_v{number}"] = chunk
            self.session.add(chunk)
        document.active_version_id = version_ids[active_version_number]
        for reader_name in read_grants:
            document.read_grants.append(
                DocumentReadGrant(
                    user=self.users[reader_name],
                    granted_by=owner,
                )
            )
        for manager_name in management_grants:
            document.management_grants.append(
                DocumentManagementGrant(
                    user=self.users[manager_name],
                    granted_by=owner,
                )
            )
        self.session.add(document)

    def _eligible_chunk_ids(self, user):
        statement = (
            select(DocumentChunk.id)
            .join(
                DocumentVersion,
                DocumentChunk.document_version_id == DocumentVersion.id,
            )
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(*_retrieval_conditions(user, EMBEDDING_MODEL))
        )
        return set(self.session.scalars(statement))

    def test_query_embedding_is_generated_as_one_768_dimension_vector(self):
        embedding_service = FakeEmbeddingService()
        session = Mock()
        session.execute.return_value.mappings.return_value.all.return_value = []
        retrieval = DocumentRetrievalService(embedding_service)

        result = retrieval.retrieve(
            session,
            query="annual leave policy",
            user=self.users["reader"],
        )

        self.assertEqual(result, [])
        self.assertEqual(
            embedding_service.calls,
            [(["annual leave policy"], "")],
        )
        self.assertEqual(len(embedding_service.calls[0][0]), 1)
        self.assertEqual(len(embedding_service.vector), 768)
        session.execute.assert_called_once()

    def test_empty_retrieval_result_is_returned_as_an_empty_list(self):
        session = Mock()
        session.execute.return_value.mappings.return_value.all.return_value = []

        result = DocumentRetrievalService(FakeEmbeddingService()).retrieve(
            session,
            query="no matching content",
            user=self.users["reader"],
        )

        self.assertEqual(result, [])

    def test_query_embedding_must_have_exactly_768_dimensions(self):
        session = Mock()
        embedding_service = FakeEmbeddingService([0.25] * 767)

        with self.assertRaises(EmbeddingServiceError) as context:
            DocumentRetrievalService(embedding_service).retrieve(
                session,
                query="query with an invalid vector",
                user=self.users["reader"],
            )

        self.assertEqual(context.exception.code, "invalid_embedding_dimensions")
        session.execute.assert_not_called()

    def test_retrieval_results_preserve_citation_source_metadata(self):
        chunk_id = uuid.uuid4()
        document_id = uuid.uuid4()
        version_id = uuid.uuid4()
        session = Mock()
        session.execute.return_value.mappings.return_value.all.return_value = [
            {
                "chunk_id": chunk_id,
                "chunk_text": "The policy text.",
                "chunk_ordinal": 3,
                "page_number": 4,
                "paragraph_number": 2,
                "heading": "Leave",
                "structural_metadata": {"kind": "paragraph"},
                "document_id": document_id,
                "document_title": "Employee Handbook",
                "original_filename": "handbook.pdf",
                "document_version_id": version_id,
                "version_number": 2,
                "cosine_distance": 0.125,
            }
        ]

        result = DocumentRetrievalService(FakeEmbeddingService()).retrieve(
            session,
            query="leave policy",
            user=self.users["reader"],
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].text, "The policy text.")
        self.assertEqual(result[0].cosine_distance, 0.125)
        self.assertEqual(
            result[0].source,
            RetrievalSource(
                document_id=document_id,
                document_title="Employee Handbook",
                original_filename="handbook.pdf",
                document_version_id=version_id,
                version_number=2,
                chunk_id=chunk_id,
                chunk_ordinal=3,
                page_number=4,
                paragraph_number=2,
                heading="Leave",
                structural_metadata={"kind": "paragraph"},
            ),
        )

    def test_query_uses_cosine_distance_tie_break_and_top_k_limit(self):
        statement = _build_retrieval_statement(
            self.users["reader"],
            [0.25] * EMBEDDING_DIMENSIONS,
            2,
            EMBEDDING_MODEL,
        )
        compiled = str(statement.compile(dialect=postgresql.dialect()))

        self.assertIn("embedding <=>", compiled)
        self.assertIn("ORDER BY (document_chunks.embedding <=>", compiled)
        self.assertIn("document_chunks.id ASC", compiled)
        self.assertIn("LIMIT", compiled)
        self.assertEqual(statement._limit_clause.value, 2)

    def test_company_documents_are_visible_to_all_authenticated_roles(self):
        for name in ("owner", "reader", "manager", "outsider", "hr_user", "admin"):
            with self.subTest(user=name):
                self.assertIn(
                    self.chunks["company"].id,
                    self._eligible_chunk_ids(self.users[name]),
                )

    def test_hr_only_visibility_is_readable_by_hr_and_admin(self):
        for name in ("hr_user", "admin"):
            with self.subTest(user=name):
                self.assertIn(
                    self.chunks["hr_only"].id,
                    self._eligible_chunk_ids(self.users[name]),
                )
        for name in ("owner", "reader", "manager", "outsider"):
            with self.subTest(user=name):
                self.assertNotIn(
                    self.chunks["hr_only"].id,
                    self._eligible_chunk_ids(self.users[name]),
                )

    def test_private_owner_and_old_read_grants_do_not_override_classification(self):
        for name in ("owner", "reader", "hr_user", "outsider"):
            with self.subTest(user=name):
                self.assertNotIn(
                    self.chunks["private_owner"].id,
                    self._eligible_chunk_ids(self.users[name]),
                )
                self.assertNotIn(
                    self.chunks["private_read"].id,
                    self._eligible_chunk_ids(self.users[name]),
                )
                self.assertNotIn(
                    self.chunks["private_hr_owner"].id,
                    self._eligible_chunk_ids(self.users[name]),
                )
        self.assertIn(
            self.chunks["private_owner"].id,
            self._eligible_chunk_ids(self.users["admin"]),
        )
        self.assertIn(
            self.chunks["private_read"].id,
            self._eligible_chunk_ids(self.users["admin"]),
        )
        self.assertIn(
            self.chunks["private_hr_owner"].id,
            self._eligible_chunk_ids(self.users["admin"]),
        )

    def test_management_grant_does_not_grant_private_read_access(self):
        self.assertNotIn(
            self.chunks["private_management"].id,
            self._eligible_chunk_ids(self.users["manager"]),
        )

    def test_admin_has_implicit_read_access_to_every_classification(self):
        for name in (
            "company",
            "hr_only",
            "private_owner",
            "private_read",
            "private_hr_owner",
        ):
            with self.subTest(document=name):
                self.assertIn(
                    self.chunks[name].id,
                    self._eligible_chunk_ids(self.users["admin"]),
                )

    def test_soft_deleted_inactive_incomplete_and_unembedded_chunks_are_excluded(self):
        eligible = self._eligible_chunk_ids(self.users["outsider"])
        for name in (
            "soft_deleted",
            "inactive_version",
            "incomplete_extraction",
            "incomplete_embedding",
            "null_embedding",
        ):
            with self.subTest(document=name):
                self.assertNotIn(self.chunks[name].id, eligible)

    def test_active_version_chunk_is_eligible_and_inactive_version_chunk_is_not(self):
        document_id_by_chunk_id = dict(
            self.session.execute(
                select(DocumentChunk.id, DocumentVersion.document_id)
                .join(
                    DocumentVersion,
                    DocumentChunk.document_version_id == DocumentVersion.id,
                )
                .where(
                    DocumentChunk.id.in_(
                        (
                            self.chunks["inactive_version"].id,
                            self.chunks["inactive_version_v2"].id,
                        )
                    )
                )
            ).all()
        )

        old_chunk_id = self.chunks["inactive_version"].id
        active_chunk_id = self.chunks["inactive_version_v2"].id
        eligible = self._eligible_chunk_ids(self.users["outsider"])

        self.assertEqual(
            document_id_by_chunk_id[old_chunk_id],
            document_id_by_chunk_id[active_chunk_id],
        )
        self.assertNotIn(old_chunk_id, eligible)
        self.assertIn(active_chunk_id, eligible)

    def test_versions_with_a_different_embedding_model_are_excluded(self):
        version = self.session.get(
            DocumentVersion,
            self.chunks["company"].document_version_id,
        )
        version.embedding_model = "other-embedding-model"
        self.session.commit()

        self.assertNotIn(
            self.chunks["company"].id,
            self._eligible_chunk_ids(self.users["reader"]),
        )

    def test_versions_without_embedding_metadata_are_excluded(self):
        version = self.session.get(
            DocumentVersion,
            self.chunks["company"].document_version_id,
        )
        version.embedding_model = None
        version.embedding_dimensions = None
        self.session.commit()

        self.assertNotIn(
            self.chunks["company"].id,
            self._eligible_chunk_ids(self.users["reader"]),
        )

    def test_top_k_must_be_an_integer_between_one_and_one_hundred(self):
        for top_k in (0, 101):
            with self.subTest(top_k=top_k):
                with self.assertRaises(ValueError):
                    DocumentRetrievalService(FakeEmbeddingService(), top_k=top_k)
        for top_k in (True, 1.5):
            with self.subTest(top_k=top_k):
                with self.assertRaises(TypeError):
                    DocumentRetrievalService(FakeEmbeddingService(), top_k=top_k)

    def test_blank_query_is_rejected_before_embedding_or_database_access(self):
        embedding_service = FakeEmbeddingService()
        session = Mock()

        with self.assertRaises(ValueError):
            DocumentRetrievalService(embedding_service).retrieve(
                session,
                query="  ",
                user=self.users["reader"],
            )

        self.assertEqual(embedding_service.calls, [])
        session.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
