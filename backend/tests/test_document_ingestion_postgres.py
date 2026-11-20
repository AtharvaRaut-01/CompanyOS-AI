from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Document, DocumentChunk, IngestionJob, Role, User
from app.services.auth import create_access_token
from app.services.document_retrieval import DocumentRetrievalService
from app.services.embedding_service import EMBEDDING_DIMENSIONS
from app.workers.ingest_documents import run_worker_once
from postgres_test_config import create_postgres_test_schema, validate_postgres_test_url
from support import isolated_test_client


_RAW_URL = os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL")
PG_URL = validate_postgres_test_url(_RAW_URL) if _RAW_URL else None
_TOKEN = re.compile(r"[a-z0-9]+", re.IGNORECASE)


def _vector(value: str) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    for token in _TOKEN.findall(value.casefold()):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
        vector[index] += 1.0 if digest[4] & 1 else -1.0
    norm = sum(item * item for item in vector) ** 0.5
    return [item / norm for item in vector] if norm else vector


class _SyntheticEmbeddings:
    def count_tokens(self, value: str) -> int:
        return len(value.split())

    def embed_texts(self, texts, *, document_title: str):
        return [_vector(value) for value in texts]


@unittest.skipUnless(PG_URL, "Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL to run ingestion integration.")
class PostgreSQLDocumentIngestionTests(unittest.TestCase):
    def setUp(self):
        self.schema = f"ingestion_test_{uuid.uuid4().hex}"
        self.bootstrap_engine = create_engine(PG_URL)
        with self.bootstrap_engine.begin() as connection:
            if not connection.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector')")):
                self.skipTest("PostgreSQL vector extension is not installed")
            connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
        self.engine = create_engine(PG_URL).execution_options(
            schema_translate_map={None: self.schema}
        )
        with self.engine.begin() as connection:
            create_postgres_test_schema(connection, Base.metadata)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.tempdir = tempfile.TemporaryDirectory()
        self.env_patch = patch.dict(os.environ, {
            "JWT_SECRET_KEY": "synthetic-ingestion-test-secret-long-enough-123",
            "DATABASE_URL": "",
            "GEMINI_API_KEY": "",
            "DOCUMENT_STORAGE_DIR": str(Path(self.tempdir.name) / "private"),
        })
        self.env_patch.start()
        get_settings.cache_clear()
        with self.sessions() as session:
            employee_role = Role(name="employee")
            admin_role = Role(name="admin")
            session.add_all([employee_role, admin_role])
            session.flush()
            self.employee = User(name="Synthetic Employee", email=f"{uuid.uuid4().hex}@test.invalid", password_hash="unused", role=employee_role, is_verified=True)
            admin = User(name="Synthetic Admin", email=f"{uuid.uuid4().hex}@test.invalid", password_hash="unused", role=admin_role, is_verified=True)
            session.add_all([self.employee, admin])
            session.commit()
            self.employee_id, admin_id = self.employee.id, admin.id
        self.token = create_access_token(self.employee_id)
        self.admin_token = create_access_token(admin_id)

        def override_get_db():
            with self.sessions() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = isolated_test_client(app)

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        get_settings.cache_clear()
        self.env_patch.stop()
        self.tempdir.cleanup()
        self.engine.dispose()
        with self.bootstrap_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
        self.bootstrap_engine.dispose()

    def test_upload_worker_activation_and_role_scoped_retrieval(self):
        source_text = (
            "Synthetic policy fact: the blue comet protocol assigns archive code ORBIT-731. "
            "This fixture is fictional and contains no company information. "
            + "Routine synthetic filler for deterministic chunk boundary verification. " * 30
        )
        response = self.client.post(
            "/api/documents",
            headers={"Authorization": f"Bearer {self.admin_token}"},
            files={"file": ("synthetic-policy.txt", source_text.encode(), "text/plain")},
            data={"visibility": "COMPANY", "title": "Synthetic Policy"},
        )
        self.assertEqual(response.status_code, 202, response.text)
        document_id = uuid.UUID(response.json()["document_id"])
        job_id = uuid.UUID(response.json()["job_id"])
        with self.sessions() as session:
            document = session.get(Document, document_id)
            self.assertIsNone(document.active_version_id)
            self.assertEqual(session.scalar(select(IngestionJob.status).where(IngestionJob.id == job_id)), "pending")

        settings = get_settings()
        self.assertTrue(run_worker_once(self.sessions, settings=settings, embedding_service=_SyntheticEmbeddings()))
        self.assertFalse(run_worker_once(self.sessions, settings=settings, embedding_service=_SyntheticEmbeddings()))
        with self.sessions() as session:
            document = session.get(Document, document_id)
            self.assertIsNotNone(document.active_version_id)
            self.assertEqual(session.scalar(select(IngestionJob.status).where(IngestionJob.id == job_id)), "complete")
            chunks = session.scalars(select(DocumentChunk).where(DocumentChunk.document_version_id == document.active_version_id).order_by(DocumentChunk.ordinal)).all()
            self.assertTrue(chunks)
            self.assertEqual([chunk.ordinal for chunk in chunks], list(range(len(chunks))))
            self.assertEqual(" ".join(chunk.text for chunk in chunks).replace("  ", " ").strip()[:35], source_text[:35])
            self.assertTrue(all(chunk.embedding is not None and len(chunk.embedding) == EMBEDDING_DIMENSIONS for chunk in chunks))
            employee = session.get(User, self.employee_id)
            results = DocumentRetrievalService(_SyntheticEmbeddings(), embedding_model=settings.GEMINI_EMBEDDING_MODEL).retrieve(session, query="What is the blue comet archive code ORBIT-731?", user=employee)
            self.assertTrue(any("ORBIT-731" in result.text for result in results))

