import os
import unittest
import uuid

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    Document,
    DocumentChunk,
    DocumentReadGrant,
    DocumentVersion,
    Role,
    User,
)
from app.services.document_retrieval import DocumentRetrievalService
from app.services.embedding_service import EMBEDDING_DIMENSIONS
from postgres_test_config import create_postgres_test_schema, validate_postgres_test_url


EMBEDDING_MODEL = "gemini-embedding-2"


_POSTGRES_TEST_URL = os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL")
POSTGRES_TEST_URL = (
    validate_postgres_test_url(_POSTGRES_TEST_URL)
    if _POSTGRES_TEST_URL
    else None
)


@unittest.skipUnless(
    POSTGRES_TEST_URL,
    "Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL to run pgvector integration tests.",
)
class PostgreSQLDocumentRetrievalTests(unittest.TestCase):
    def setUp(self):
        self._test_session: Session | None = None
        self.engine = None
        self.connection = None
        self.schema = f"document_retrieval_test_{uuid.uuid4().hex}"
        self._schema_created = False
        try:
            self.engine = create_engine(POSTGRES_TEST_URL)
            self.connection = self.engine.connect()
            has_vector_extension = self.connection.scalar(
                text(
                    "SELECT EXISTS "
                    "(SELECT 1 FROM pg_extension WHERE extname = 'vector')"
                )
            )
            if not has_vector_extension:
                raise unittest.SkipTest(
                    "The PostgreSQL vector extension is not installed."
                )
            self.connection.commit()

            self.connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
            self._schema_created = True
            self.connection.commit()
            self.connection.execute(
                text(f'SET search_path TO "{self.schema}", public')
            )
            self.connection.commit()
            self.connection.execution_options(schema_translate_map={None: self.schema})
            create_postgres_test_schema(self.connection, Base.metadata)
        except BaseException as setup_error:
            try:
                self._cleanup()
            except BaseException as cleanup_error:
                raise setup_error from cleanup_error
            raise

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        try:
            if self._test_session is not None:
                self._test_session.close()
                self._test_session = None
        finally:
            try:
                if self.connection is not None and self._schema_created:
                    self.connection.rollback()
                    self.connection.execute(
                        text(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
                    )
                    self.connection.commit()
                    self._schema_created = False
            finally:
                try:
                    if self.connection is not None:
                        self.connection.close()
                        self.connection = None
                finally:
                    if self.engine is not None:
                        self.engine.dispose()
                        self.engine = None

    def _new_user(
        self,
        session: Session,
        name: str,
        role_name: str = "employee",
    ) -> User:
        role = session.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            role = Role(name=role_name)
        user = User(
            id=uuid.uuid4(),
            name=name,
            email=f"{uuid.uuid4().hex}@example.test",
            password_hash="test-hash",
            role=role,
            is_verified=True,
        )
        session.add_all([role, user])
        session.flush()
        return user

    def _add_document(
        self,
        session: Session,
        *,
        owner: User,
        title: str,
        visibility: str,
        text_content: str,
        embedding: list[float],
        chunk_id: uuid.UUID | None = None,
        read_users: tuple[User, ...] = (),
    ) -> tuple[Document, DocumentVersion, DocumentChunk]:
        document = Document(
            id=uuid.uuid4(),
            owner=owner,
            title=title,
            original_filename=f"{title.lower().replace(' ', '-')}.txt",
            visibility=visibility,
        )
        version = DocumentVersion(
            id=uuid.uuid4(),
            document=document,
            version_number=1,
            content_hash=f"{uuid.uuid4().hex}{'0' * 32}",
            storage_key=f"documents/{uuid.uuid4().hex}.txt",
            file_size=len(text_content),
            extraction_status="complete",
            embedding_status="complete",
            embedding_model=EMBEDDING_MODEL,
            embedding_dimensions=EMBEDDING_DIMENSIONS,
        )
        document.active_version = version
        chunk = DocumentChunk(
            id=chunk_id or uuid.uuid4(),
            ordinal=0,
            text=text_content,
            embedding=embedding,
        )
        version.chunks.append(chunk)
        document.read_grants.extend(
            DocumentReadGrant(document=document, user=reader, granted_by=owner)
            for reader in read_users
        )
        session.add(document)
        session.flush()
        return document, version, chunk

    def test_pgvector_orders_by_exact_cosine_distance_and_applies_top_k(self):
        session = Session(self.connection, expire_on_commit=False)
        self._test_session = session
        user = self._new_user(session, "Retrieval Test User")

        query_vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
        candidate_vectors = (
            ("nearest", query_vector),
            ("farthest", [-1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)),
        )
        for name, vector in candidate_vectors:
            self._add_document(
                session,
                owner=user,
                title=name.title(),
                visibility="COMPANY",
                text_content=name,
                embedding=vector,
            )
        session.commit()

        class QueryEmbedding:
            def embed_texts(self, texts, *, document_title):
                if texts != ["nearest"] or document_title != "":
                    raise AssertionError("Unexpected query embedding input.")
                return [query_vector]

        results = DocumentRetrievalService(
            QueryEmbedding(),
            top_k=1,
        ).retrieve(
            session,
            query="nearest",
            user=user,
        )

        self.assertEqual([result.text for result in results], ["nearest"])
        self.assertEqual(results[0].cosine_distance, 0.0)

    def test_unauthorized_closest_private_chunk_does_not_displace_company_result(self):
        session = Session(self.connection, expire_on_commit=False)
        self._test_session = session
        user = self._new_user(session, "Authorized User")
        query_vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)

        authorized_document, _, authorized_chunk = self._add_document(
            session,
            owner=user,
            title="Authorized Company Document",
            visibility="COMPANY",
            text_content="authorized company content",
            embedding=[0.0, 1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 2),
        )
        _, _, unauthorized_chunk = self._add_document(
            session,
            owner=user,
            title="Unauthorized Private Document",
            visibility="PRIVATE",
            text_content="confidential private content",
            embedding=query_vector,
        )
        session.commit()

        class QueryEmbedding:
            def embed_texts(self, texts, *, document_title):
                if texts != ["private policy"] or document_title != "":
                    raise AssertionError("Unexpected query embedding input.")
                return [query_vector]

        results = DocumentRetrievalService(
            QueryEmbedding(),
            top_k=1,
        ).retrieve(
            session,
            query="private policy",
            user=user,
        )

        returned_chunk_ids = {result.source.chunk_id for result in results}
        returned_texts = {result.text for result in results}
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source.document_id, authorized_document.id)
        self.assertEqual(results[0].source.chunk_id, authorized_chunk.id)
        self.assertNotIn(unauthorized_chunk.id, returned_chunk_ids)
        self.assertNotIn("confidential private content", returned_texts)

    def test_role_matrix_ignores_private_owner_and_read_grants(self):
        session = Session(self.connection, expire_on_commit=False)
        self._test_session = session
        employee = self._new_user(session, "Employee")
        hr_user = self._new_user(session, "HR User", role_name="hr")
        admin = self._new_user(session, "Admin", role_name="admin")
        vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)

        company, _, _ = self._add_document(
            session,
            owner=admin,
            title="Company",
            visibility="COMPANY",
            text_content="company content",
            embedding=vector,
        )
        hr_only, _, _ = self._add_document(
            session,
            owner=admin,
            title="HR Only",
            visibility="HR_ONLY",
            text_content="hr content",
            embedding=vector,
        )
        private, _, _ = self._add_document(
            session,
            owner=employee,
            title="Private",
            visibility="PRIVATE",
            text_content="private content",
            embedding=vector,
            read_users=(employee, hr_user),
        )
        session.commit()

        class QueryEmbedding:
            def embed_texts(self, texts, *, document_title):
                return [vector]

        retrieval = DocumentRetrievalService(QueryEmbedding(), top_k=10)
        results_by_role = {
            "employee": {
                result.source.document_id
                for result in retrieval.retrieve(
                    session,
                    query="policy",
                    user=employee,
                )
            },
            "hr": {
                result.source.document_id
                for result in retrieval.retrieve(
                    session,
                    query="policy",
                    user=hr_user,
                )
            },
            "admin": {
                result.source.document_id
                for result in retrieval.retrieve(
                    session,
                    query="policy",
                    user=admin,
                )
            },
        }

        self.assertEqual(results_by_role["employee"], {company.id})
        self.assertEqual(results_by_role["hr"], {company.id, hr_only.id})
        self.assertEqual(
            results_by_role["admin"],
            {company.id, hr_only.id, private.id},
        )

    def test_only_active_version_chunk_is_retrieved_for_a_document(self):
        session = Session(self.connection, expire_on_commit=False)
        self._test_session = session
        user = self._new_user(session, "Version Test User")
        query_vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)

        document = Document(
            id=uuid.uuid4(),
            owner=user,
            title="Versioned Company Document",
            original_filename="versioned-company-document.txt",
            visibility="COMPANY",
        )
        old_version = DocumentVersion(
            id=uuid.uuid4(),
            document=document,
            version_number=1,
            content_hash=f"{uuid.uuid4().hex}{'0' * 32}",
            storage_key=f"documents/{uuid.uuid4().hex}.txt",
            file_size=20,
            extraction_status="complete",
            embedding_status="complete",
            embedding_model=EMBEDDING_MODEL,
            embedding_dimensions=EMBEDDING_DIMENSIONS,
        )
        new_version = DocumentVersion(
            id=uuid.uuid4(),
            document=document,
            version_number=2,
            content_hash=f"{uuid.uuid4().hex}{'0' * 32}",
            storage_key=f"documents/{uuid.uuid4().hex}.txt",
            file_size=21,
            extraction_status="complete",
            embedding_status="complete",
            embedding_model=EMBEDDING_MODEL,
            embedding_dimensions=EMBEDDING_DIMENSIONS,
        )
        old_version.chunks.append(
            DocumentChunk(
                id=uuid.uuid4(),
                ordinal=0,
                text="old version matching content",
                embedding=query_vector,
            )
        )
        active_chunk = DocumentChunk(
            id=uuid.uuid4(),
            ordinal=0,
            text="active version matching content",
            embedding=query_vector,
        )
        new_version.chunks.append(active_chunk)
        document.active_version = new_version
        session.add(document)
        session.commit()

        class QueryEmbedding:
            def embed_texts(self, texts, *, document_title):
                if texts != ["matching content"] or document_title != "":
                    raise AssertionError("Unexpected query embedding input.")
                return [query_vector]

        results = DocumentRetrievalService(
            QueryEmbedding(),
            top_k=5,
        ).retrieve(
            session,
            query="matching content",
            user=user,
        )

        self.assertEqual(document.id, old_version.document_id)
        self.assertEqual(old_version.document_id, new_version.document_id)
        self.assertEqual(document.active_version_id, new_version.id)
        returned_chunk_ids = {result.source.chunk_id for result in results}
        returned_texts = {result.text for result in results}
        self.assertIn(active_chunk.id, returned_chunk_ids)
        self.assertIn("active version matching content", returned_texts)
        self.assertNotIn(
            old_version.chunks[0].id,
            returned_chunk_ids,
        )
        self.assertNotIn("old version matching content", returned_texts)
        self.assertEqual(results[0].source.document_id, document.id)
        self.assertEqual(results[0].source.document_version_id, new_version.id)

    def test_equal_cosine_distances_are_ordered_by_chunk_id(self):
        session = Session(self.connection, expire_on_commit=False)
        self._test_session = session
        user = self._new_user(session, "Tie Break Test User")
        query_vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
        matching_vector = [0.0, 1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 2)
        lower_chunk_id = uuid.UUID(int=1)
        higher_chunk_id = uuid.UUID(int=2)

        self._add_document(
            session,
            owner=user,
            title="Higher Chunk ID",
            visibility="COMPANY",
            text_content="higher chunk identifier",
            embedding=matching_vector,
            chunk_id=higher_chunk_id,
        )
        self._add_document(
            session,
            owner=user,
            title="Lower Chunk ID",
            visibility="COMPANY",
            text_content="lower chunk identifier",
            embedding=matching_vector,
            chunk_id=lower_chunk_id,
        )
        session.commit()

        class QueryEmbedding:
            def embed_texts(self, texts, *, document_title):
                if texts != ["tie"] or document_title != "":
                    raise AssertionError("Unexpected query embedding input.")
                return [query_vector]

        results = DocumentRetrievalService(
            QueryEmbedding(),
            top_k=1,
        ).retrieve(
            session,
            query="tie",
            user=user,
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source.chunk_id, lower_chunk_id)
        self.assertEqual(results[0].text, "lower chunk identifier")
        self.assertAlmostEqual(results[0].cosine_distance, 1.0)


if __name__ == "__main__":
    unittest.main()
