import asyncio
import io
import os
import tempfile
import unittest
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from docx import Document as WordDocument
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.middleware.request_size_limit import DocumentRequestSizeLimitMiddleware
from app.models import (
    AdminAuditLog,
    Document,
    DocumentChunk,
    DocumentManagementGrant,
    DocumentReadGrant,
    DocumentVersion,
    IngestionJob,
    Role,
    User,
)
from app.services.auth import create_access_token
from app.services.document_extraction import (
    DocumentExtractionError,
    ExtractionResult,
    extract_document,
)
from app.services.embedding_service import EmbeddingServiceError
from app.workers.ingest_documents import claim_next_job, run_worker_once
from support import isolated_test_client


JWT_TEST_SECRET = "documents-test-secret-that-is-long-enough-123"
PDF_MIME_TYPE = "application/pdf"
DOCX_MIME_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


class FakeEmbeddingService:
    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        document_title: str,
    ) -> list[list[float]]:
        return [[0.01] * 768 for _ in texts]


class FailSecondEmbeddingService(FakeEmbeddingService):
    def __init__(self):
        self.calls = 0

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        document_title: str,
    ) -> list[list[float]]:
        self.calls += 1
        if self.calls == 2:
            raise EmbeddingServiceError(
                "embedding_provider_unavailable",
                "Gemini embedding is temporarily unavailable.",
                retriable=True,
            )
        return super().embed_texts(texts, document_title=document_title)


def create_pdf(*, page_count: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def create_text_pdf() -> bytes:
    writer = PdfWriter()
    for number in (1, 2):
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {NameObject("/F1"): writer._add_object(font)}
                )
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(
            f"BT /F1 14 Tf 72 720 Td (Page {number} content) Tj ET".encode()
        )
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def create_mixed_pdf() -> bytes:
    text_pages = PdfReader(io.BytesIO(create_text_pdf())).pages
    writer = PdfWriter()
    writer.add_page(text_pages[0])
    writer.add_blank_page(width=612, height=792)
    writer.add_page(text_pages[1])
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def create_docx() -> bytes:
    document = WordDocument()
    document.add_heading("Employee Guide", level=1)
    document.add_paragraph("First paragraph.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Policy"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Leave"
    table.cell(1, 1).text = "Twenty days"
    document.add_paragraph("Last paragraph.")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


class DocumentApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.storage_directory = str(Path(self.temporary_directory.name) / "private")
        self.settings_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": JWT_TEST_SECRET,
                "JWT_ACCESS_TOKEN_EXPIRE_MINUTES": "30",
                "DOCUMENT_STORAGE_DIR": self.storage_directory,
                "DOCUMENT_MAX_UPLOAD_SIZE_BYTES": str(10 * 1024 * 1024),
                "DOCUMENT_MAX_INGESTION_ATTEMPTS": "3",
                "DOCUMENT_WORKER_POLL_INTERVAL_SECONDS": "0.01",
            },
        )
        self.settings_patch.start()
        get_settings.cache_clear()

        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        with self.session_factory() as session:
            roles = {name: Role(name=name) for name in ("employee", "hr", "admin")}
            session.add_all(roles.values())
            session.flush()
            self.users = {
                name: User(
                    id=uuid.uuid4(),
                    name=f"{name.title()} User",
                    email=f"{name}@example.test",
                    password_hash="test-hash",
                    role=roles[role_name],
                    is_verified=True,
                )
                for name, role_name in (
                    ("owner", "employee"),
                    ("reader", "employee"),
                    ("manager", "employee"),
                    ("hr", "hr"),
                    ("admin", "admin"),
                    ("outsider", "employee"),
                )
            }
            session.add_all(self.users.values())
            session.commit()
            self.user_ids = {name: user.id for name, user in self.users.items()}

        def override_get_db():
            with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = isolated_test_client(app)
        self.tokens = {
            name: create_access_token(user_id)
            for name, user_id in self.user_ids.items()
        }

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        get_settings.cache_clear()
        self.settings_patch.stop()
        self.temporary_directory.cleanup()

    def upload(
        self,
        user: str,
        filename: str,
        content: bytes,
        media_type: str,
        *,
        visibility: str = "COMPANY",
        title: str | None = None,
    ):
        data = {"visibility": visibility}
        if title is not None:
            data["title"] = title
        return self.client.post(
            "/api/documents",
            headers={"Authorization": f"Bearer {self.tokens[user]}"},
            files={"file": (filename, content, media_type)},
            data=data,
        )

    def add_document(
        self,
        *,
        owner: str = "owner",
        visibility: str = "PRIVATE",
        read_users: tuple[str, ...] = (),
        management_users: tuple[str, ...] = (),
    ) -> tuple[uuid.UUID, uuid.UUID]:
        with self.session_factory() as session:
            owner_user = session.get(User, self.user_ids[owner])
            document = Document(
                owner=owner_user,
                title=f"{visibility} document",
                original_filename="document.txt",
                visibility=visibility,
            )
            version = DocumentVersion(
                document=document,
                version_number=1,
                content_hash="a" * 64,
                storage_key=f"{uuid.uuid4().hex}.txt",
                file_size=4,
            )
            job = IngestionJob(document_version=version, status="pending")
            for reader in read_users:
                document.read_grants.append(
                    DocumentReadGrant(
                        user_id=self.user_ids[reader],
                        granted_by_user_id=self.user_ids[owner],
                    )
                )
            for manager in management_users:
                document.management_grants.append(
                    DocumentManagementGrant(
                        user_id=self.user_ids[manager],
                        granted_by_user_id=self.user_ids[owner],
                    )
                )
            session.add(document)
            session.flush()
            identifiers = (document.id, job.id)
            session.commit()
            return identifiers

    def request_as(self, method: str, url: str, user: str, **kwargs):
        return self.client.request(
            method,
            url,
            headers={"Authorization": f"Bearer {self.tokens[user]}"},
            **kwargs,
        )

    def add_inspectable_source(
        self,
        *,
        visibility: str = "COMPANY",
        owner: str = "admin",
        deleted: bool = False,
        active: bool = True,
    ) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
        with self.session_factory() as session:
            owner_user = session.get(User, self.user_ids[owner])
            document = Document(
                owner=owner_user,
                title="Source inspection policy",
                original_filename="source-policy.txt",
                visibility=visibility,
                deleted_at=datetime.now(UTC) if deleted else None,
            )
            version = DocumentVersion(
                document=document,
                version_number=1,
                content_hash="b" * 64,
                storage_key=f"{uuid.uuid4().hex}.txt",
                file_size=28,
                extraction_status="complete",
                embedding_status="complete",
                embedding_model="gemini-embedding-2",
                embedding_dimensions=768,
            )
            chunk = DocumentChunk(
                ordinal=0,
                text="Exact supporting policy excerpt.",
                page_number=4,
                paragraph_number=2,
                heading="Leave entitlement",
                embedding=[0.1] * 768,
            )
            version.chunks.append(chunk)
            session.add(document)
            session.flush()
            if active:
                document.active_version_id = version.id
            session.commit()
            return document.id, version.id, chunk.id

    def inspect_source(
        self,
        user: str,
        document_id: uuid.UUID,
        version_id: uuid.UUID,
        chunk_id: uuid.UUID,
    ):
        return self.request_as(
            "GET",
            f"/api/documents/{document_id}/versions/{version_id}/chunks/{chunk_id}",
            user,
        )

    def test_source_inspection_returns_authorized_current_evidence_without_storage_path(self):
        document_id, version_id, chunk_id = self.add_inspectable_source()

        response = self.inspect_source("reader", document_id, version_id, chunk_id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "document_id": str(document_id),
                "document_title": "Source inspection policy",
                "document_version_id": str(version_id),
                "version_number": 1,
                "chunk_id": str(chunk_id),
                "chunk_ordinal": 0,
                "text": "Exact supporting policy excerpt.",
                "page_number": 4,
                "paragraph_number": 2,
                "heading": "Leave entitlement",
            },
        )
        self.assertNotIn("storage_key", response.text)

    def test_source_inspection_enforces_visibility_for_employee_hr_and_admin(self):
        company = self.add_inspectable_source(visibility="COMPANY")
        hr_only = self.add_inspectable_source(visibility="HR_ONLY")
        private = self.add_inspectable_source(visibility="PRIVATE")

        self.assertEqual(self.inspect_source("reader", *company).status_code, 200)
        self.assertEqual(self.inspect_source("reader", *hr_only).status_code, 404)
        self.assertEqual(self.inspect_source("hr", *hr_only).status_code, 200)
        self.assertEqual(self.inspect_source("reader", *private).status_code, 404)
        self.assertEqual(self.inspect_source("hr", *private).status_code, 404)
        self.assertEqual(self.inspect_source("admin", *private).status_code, 200)

    def test_source_inspection_rejects_deleted_inactive_and_mismatched_identifiers(self):
        deleted = self.add_inspectable_source(deleted=True)
        inactive = self.add_inspectable_source(active=False)
        valid = self.add_inspectable_source()

        self.assertEqual(self.inspect_source("admin", *deleted).status_code, 404)
        self.assertEqual(self.inspect_source("admin", *inactive).status_code, 404)
        self.assertEqual(
            self.inspect_source("reader", valid[0], uuid.uuid4(), valid[2]).status_code,
            404,
        )
        self.assertEqual(
            self.inspect_source("reader", valid[0], valid[1], uuid.uuid4()).status_code,
            404,
        )

    def test_authenticated_upload_creates_pending_records_without_exposing_path(self):
        response = self.upload(
            "admin",
            "handbook.TXT",
            b"First paragraph.\n\nSecond paragraph.",
            "text/plain",
        )

        self.assertEqual(response.status_code, 202)
        body = response.json()
        self.assertEqual(body["status"], "pending")
        self.assertEqual(set(body), {"document_id", "version_id", "job_id", "status"})
        self.assertNotIn(self.storage_directory, response.text)

        with Session(self.engine) as session:
            document = session.get(Document, uuid.UUID(body["document_id"]))
            version = session.get(DocumentVersion, uuid.UUID(body["version_id"]))
            job = session.get(IngestionJob, uuid.UUID(body["job_id"]))
            self.assertEqual(document.owner_id, self.user_ids["admin"])
            self.assertEqual(document.visibility, "COMPANY")
            self.assertEqual(version.file_size, len(b"First paragraph.\n\nSecond paragraph."))
            self.assertRegex(version.storage_key, r"^[0-9a-f]{32}\.txt$")
            self.assertTrue((Path(self.storage_directory) / version.storage_key).is_file())
            self.assertEqual(job.status, "pending")
            event = session.scalar(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "document.uploaded",
                    AdminAuditLog.target_id == document.id,
                )
            )
            self.assertEqual(event.actor_user_id, self.user_ids["admin"])
            self.assertEqual(event.event_details["visibility"], "COMPANY")
            self.assertNotIn("storage", str(event.event_details).lower())

    def test_upload_accepts_pdf_docx_and_txt(self):
        for filename, content, media_type in (
            ("handbook.pdf", create_pdf(), PDF_MIME_TYPE),
            ("handbook.docx", create_docx(), DOCX_MIME_TYPE),
            ("handbook.txt", b"Valid UTF-8 text", "text/plain"),
        ):
            with self.subTest(filename=filename):
                response = self.upload("admin", filename, content, media_type)
                self.assertEqual(response.status_code, 202)

    def test_upload_rejects_unsupported_type_and_mime_mismatch(self):
        unsupported = self.upload("admin", "malware.exe", b"content", "application/octet-stream")
        mismatch = self.upload("admin", "document.pdf", create_pdf(), "text/plain")

        self.assertEqual(unsupported.status_code, 415)
        self.assertEqual(mismatch.status_code, 415)

    def test_upload_rejects_request_body_over_configured_limit(self):
        with patch.dict(os.environ, {"DOCUMENT_MAX_UPLOAD_SIZE_BYTES": "32"}):
            get_settings.cache_clear()
            response = self.upload(
                "admin",
                "large.txt",
                b"x" * (64 * 1024 + 33),
                "text/plain",
            )
        get_settings.cache_clear()

        self.assertEqual(response.status_code, 413)
        self.assertEqual(
            response.json()["detail"],
            "The upload request exceeds the maximum allowed size.",
        )
        self.assertEqual(list(Path(self.storage_directory).glob("*")), [])

    def test_request_size_limit_counts_streamed_body_without_content_length(self):
        async def run_request():
            async def downstream(_scope, receive, _send):
                await receive()

            async def receive():
                return {
                    "type": "http.request",
                    "body": b"x" * (64 * 1024 + 33),
                    "more_body": True,
                }

            sent_messages = []

            async def send(message):
                sent_messages.append(message)

            middleware = DocumentRequestSizeLimitMiddleware(downstream)
            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/documents",
                "headers": [],
            }
            await middleware(scope, receive, send)
            return sent_messages

        with patch.dict(os.environ, {"DOCUMENT_MAX_UPLOAD_SIZE_BYTES": "32"}):
            get_settings.cache_clear()
            sent_messages = asyncio.run(run_request())
        get_settings.cache_clear()

        self.assertEqual(sent_messages[0]["status"], 413)
        self.assertIn(b"maximum allowed size", sent_messages[1]["body"])

    def test_only_admin_can_upload_any_document_classification(self):
        employee_response = self.upload(
            "owner",
            "employee-only.pdf",
            create_pdf(),
            PDF_MIME_TYPE,
            visibility="HR_ONLY",
        )
        hr_response = self.upload(
            "hr",
            "hr-only.pdf",
            create_pdf(),
            PDF_MIME_TYPE,
            visibility="HR_ONLY",
        )
        employee_company_response = self.upload(
            "owner",
            "employee-company.pdf",
            create_pdf(),
            PDF_MIME_TYPE,
            visibility="COMPANY",
        )
        employee_private_response = self.upload(
            "owner",
            "employee-private.pdf",
            create_pdf(),
            PDF_MIME_TYPE,
            visibility="PRIVATE",
        )
        hr_company_response = self.upload(
            "hr",
            "hr-company.pdf",
            create_pdf(),
            PDF_MIME_TYPE,
            visibility="COMPANY",
        )
        hr_private_response = self.upload(
            "hr",
            "hr-private.pdf",
            create_pdf(),
            PDF_MIME_TYPE,
            visibility="PRIVATE",
        )
        admin_responses = [
            self.upload(
                "admin",
                f"admin-{visibility.lower()}.pdf",
                create_pdf(),
                PDF_MIME_TYPE,
                visibility=visibility,
            )
            for visibility in ("COMPANY", "HR_ONLY", "PRIVATE")
        ]
        self.assertEqual(employee_response.status_code, 403)
        self.assertEqual(hr_response.status_code, 403)
        self.assertEqual(employee_company_response.status_code, 403)
        self.assertEqual(employee_private_response.status_code, 403)
        self.assertEqual(hr_company_response.status_code, 403)
        self.assertEqual(hr_private_response.status_code, 403)
        self.assertEqual([response.status_code for response in admin_responses], [202] * 3)
        self.assertEqual(len(list(Path(self.storage_directory).glob("*"))), 3)

    def test_upload_rejects_oversized_file(self):
        with patch.dict(os.environ, {"DOCUMENT_MAX_UPLOAD_SIZE_BYTES": "20"}):
            get_settings.cache_clear()
            response = self.upload("admin", "large.txt", b"x" * 21, "text/plain")
        get_settings.cache_clear()

        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(Path(self.storage_directory).glob("*")), [])

    def test_upload_rejects_empty_and_malformed_pdf(self):
        empty = self.upload("admin", "empty.pdf", b"", PDF_MIME_TYPE)
        malformed = self.upload("admin", "broken.pdf", b"%PDF-not-a-document", PDF_MIME_TYPE)

        self.assertEqual(empty.status_code, 400)
        self.assertEqual(malformed.status_code, 400)

    def test_upload_rejects_invalid_utf8_and_cleans_up_file(self):
        response = self.upload("admin", "invalid.txt", b"\xff", "text/plain")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "TXT files must use UTF-8 encoding.")
        self.assertEqual(list(Path(self.storage_directory).glob("*")), [])

    def test_upload_cleans_up_stored_file_when_database_persistence_fails(self):
        with patch(
            "app.services.document_service._persist_upload",
            side_effect=SQLAlchemyError("database failure"),
        ):
            with self.assertLogs("app.services.document_service", level="ERROR"):
                response = self.upload(
                    "admin",
                    "failed.txt",
                    b"valid text",
                    "text/plain",
                )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn(self.storage_directory, response.text)
        self.assertEqual(list(Path(self.storage_directory).glob("*")), [])

    def test_upload_rejects_path_like_filename_without_using_it_as_a_path(self):
        response = self.upload(
            "admin",
            r"..\..\secret.txt",
            b"safe text",
            "text/plain",
        )
        self.assertEqual(response.status_code, 202)
        with Session(self.engine) as session:
            document = session.get(Document, uuid.UUID(response.json()["document_id"]))
            self.assertEqual(document.original_filename, "secret.txt")
            self.assertEqual(list(Path(self.storage_directory).glob("..*")), [])

    def test_authentication_is_required_for_document_endpoints(self):
        response = self.client.get("/api/documents")
        self.assertEqual(response.status_code, 401)

    def test_document_visibility_rules_apply_to_lists_and_details(self):
        company_id, _ = self.add_document(visibility="COMPANY")
        hr_id, _ = self.add_document(visibility="HR_ONLY")
        private_owner_id, _ = self.add_document(
            owner="owner",
            visibility="PRIVATE",
        )
        private_granted_id, _ = self.add_document(
            owner="admin",
            visibility="PRIVATE",
            read_users=("reader", "hr"),
        )
        private_hr_owner_id, _ = self.add_document(
            owner="hr",
            visibility="PRIVATE",
            read_users=("hr",),
        )

        employee_list = self.request_as("GET", "/api/documents", "outsider")
        reader_list = self.request_as("GET", "/api/documents", "reader")
        hr_list = self.request_as("GET", "/api/documents", "hr")
        admin_list = self.request_as("GET", "/api/documents", "admin")

        self.assertEqual(employee_list.status_code, 200)
        self.assertEqual(
            {item["id"] for item in employee_list.json()},
            {str(company_id)},
        )
        self.assertEqual(
            {item["id"] for item in reader_list.json()},
            {str(company_id)},
        )
        self.assertEqual(
            {item["id"] for item in hr_list.json()},
            {str(company_id), str(hr_id)},
        )
        self.assertEqual(
            {item["id"] for item in admin_list.json()},
            {
                str(company_id),
                str(hr_id),
                str(private_owner_id),
                str(private_granted_id),
                str(private_hr_owner_id),
            },
        )
        self.assertEqual(
            self.request_as("GET", f"/api/documents/{private_owner_id}", "owner").status_code,
            404,
        )
        for user in ("reader", "hr"):
            self.assertEqual(
                self.request_as("GET", f"/api/documents/{private_granted_id}", user).status_code,
                404,
            )
        self.assertEqual(
            self.request_as("GET", f"/api/documents/{private_hr_owner_id}", "hr").status_code,
            404,
        )
        self.assertEqual(
            self.request_as("GET", f"/api/documents/{private_owner_id}", "admin").status_code,
            200,
        )

    def test_management_grant_does_not_grant_read_or_delete_access(self):
        document_id, _ = self.add_document(management_users=("manager",))

        details = self.request_as("GET", f"/api/documents/{document_id}", "manager")
        deleted = self.request_as("DELETE", f"/api/documents/{document_id}", "manager")

        self.assertEqual(details.status_code, 404)
        self.assertEqual(deleted.status_code, 403)

    def test_only_admin_can_delete_documents(self):
        document_id, _ = self.add_document(visibility="COMPANY")

        for user in ("owner", "hr"):
            with self.subTest(user=user):
                response = self.request_as(
                    "DELETE",
                    f"/api/documents/{document_id}",
                    user,
                )
                self.assertEqual(response.status_code, 403)

        response = self.request_as(
            "DELETE",
            f"/api/documents/{document_id}",
            "admin",
        )
        self.assertEqual(response.status_code, 200)
        with Session(self.engine) as session:
            job = session.scalar(
                select(IngestionJob)
                .join(DocumentVersion)
                .where(DocumentVersion.document_id == document_id)
            )
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.error_code, "document_deleted")
            event = session.scalar(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "document.deleted",
                    AdminAuditLog.target_id == document_id,
                )
            )
            self.assertEqual(event.actor_user_id, self.user_ids["admin"])

    def test_deleting_document_revokes_active_ingestion_lease(self):
        document_id, job_id = self.add_document(visibility="COMPANY")
        lease_token = uuid.uuid4()
        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            job.status = "running"
            job.attempt_count = 1
            job.claimed_at = datetime.now(UTC)
            job.lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
            job.lease_token = lease_token
            job.document_version.extraction_status = "running"
            session.commit()

        response = self.request_as(
            "DELETE",
            f"/api/documents/{document_id}",
            "admin",
        )

        self.assertEqual(response.status_code, 200)
        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.error_code, "document_deleted")
            self.assertIsNone(job.claimed_at)
            self.assertIsNone(job.lease_expires_at)
            self.assertIsNone(job.lease_token)
            self.assertEqual(job.document_version.extraction_status, "failed")

        with Session(self.engine) as session:
            self.assertIsNone(claim_next_job(session, maximum_attempts=3))

    def test_worker_repairs_legacy_active_job_for_deleted_document(self):
        document_id, job_id = self.add_document(visibility="COMPANY")
        with Session(self.engine) as session:
            document = session.get(Document, document_id)
            document.deleted_at = datetime.now(UTC)
            session.commit()

        with Session(self.engine) as session:
            self.assertIsNone(claim_next_job(session, maximum_attempts=3))
        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.error_code, "document_deleted")
            self.assertEqual(job.document_version.extraction_status, "failed")

    def test_only_admin_can_change_document_classification(self):
        document_id, job_id = self.add_document(visibility="COMPANY")

        for user in ("owner", "hr"):
            with self.subTest(user=user):
                response = self.request_as(
                    "PATCH",
                    f"/api/documents/{document_id}/visibility",
                    user,
                    json={"visibility": "PRIVATE"},
                )
                self.assertEqual(response.status_code, 403)

        response = self.request_as(
            "PATCH",
            f"/api/documents/{document_id}/visibility",
            "admin",
            json={"visibility": "HR_ONLY"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["visibility"], "HR_ONLY")
        with Session(self.engine) as session:
            document = session.get(Document, document_id)
            self.assertEqual(document.visibility, "HR_ONLY")
            self.assertEqual(len(document.versions), 1)
            self.assertEqual(self._job_document_id(job_id), document_id)
            event = session.scalar(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "document.classification_changed",
                    AdminAuditLog.target_id == document_id,
                )
            )
            self.assertEqual(
                event.event_details,
                {"previous_visibility": "COMPANY", "new_visibility": "HR_ONLY"},
            )

    def test_unauthorized_document_deletion_is_not_disclosed(self):
        document_id, _ = self.add_document()

        response = self.request_as("DELETE", f"/api/documents/{document_id}", "outsider")

        self.assertEqual(response.status_code, 403)
        with Session(self.engine) as session:
            document = session.get(Document, document_id)
            self.assertIsNone(document.deleted_at)

    def test_read_grant_does_not_grant_management(self):
        document_id, _ = self.add_document(read_users=("reader",))

        response = self.request_as("DELETE", f"/api/documents/{document_id}", "reader")

        self.assertEqual(response.status_code, 403)

    def test_job_status_is_admin_only(self):
        document_id, job_id = self.add_document(management_users=("manager",))

        owner_response = self.request_as("GET", f"/api/ingestion-jobs/{job_id}", "owner")
        manager_response = self.request_as("GET", f"/api/ingestion-jobs/{job_id}", "manager")
        admin_response = self.request_as("GET", f"/api/ingestion-jobs/{job_id}", "admin")

        self.assertEqual(owner_response.status_code, 403)
        self.assertEqual(manager_response.status_code, 403)
        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(document_id, self._job_document_id(job_id))

    def _job_document_id(self, job_id: uuid.UUID) -> uuid.UUID:
        with Session(self.engine) as session:
            return session.scalar(
                select(DocumentVersion.document_id)
                .join(IngestionJob, IngestionJob.document_version_id == DocumentVersion.id)
                .where(IngestionJob.id == job_id)
            )

    def test_worker_claims_jobs_and_retries_retriable_failures(self):
        response = self.upload("admin", "worker.txt", b"worker text", "text/plain")
        job_id = uuid.UUID(response.json()["job_id"])
        temporary_result = ExtractionResult(
            text="worker text",
            locations=(),
            status="complete",
        )
        with patch(
            "app.workers.ingest_documents.extract_document",
            side_effect=[
                DocumentExtractionError(
                    "storage_unavailable",
                    "The stored document could not be read.",
                    retriable=True,
                ),
                temporary_result,
            ],
        ):
            fake_embeddings = FakeEmbeddingService()
            self.assertTrue(
                run_worker_once(
                    self.session_factory,
                    embedding_service=fake_embeddings,
                )
            )
            with Session(self.engine) as session:
                first_attempt = session.get(IngestionJob, job_id)
                self.assertEqual(first_attempt.status, "pending")
                self.assertEqual(first_attempt.attempt_count, 1)
                self.assertEqual(first_attempt.error_code, "storage_unavailable")

            self.assertTrue(
                run_worker_once(
                    self.session_factory,
                    embedding_service=fake_embeddings,
                )
            )

        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            version = session.get(DocumentVersion, job.document_version_id)
            self.assertEqual(job.status, "complete")
            self.assertEqual(job.attempt_count, 2)
            self.assertEqual(version.extraction_status, "complete")
            self.assertEqual(version.embedding_status, "complete")
            self.assertEqual(version.embedding_model, "gemini-embedding-2")
            self.assertEqual(version.embedding_dimensions, 768)
            self.assertEqual(version.document.active_version_id, version.id)
            self.assertIsNone(job.lease_token)
            event = session.scalar(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "document.version_activated",
                    AdminAuditLog.target_id == version.document_id,
                )
            )
            self.assertIsNone(event.actor_user_id)
            self.assertEqual(event.event_details["document_version_id"], str(version.id))

    def test_worker_claim_lease_prevents_duplicate_claim_until_expiry(self):
        response = self.upload("admin", "claim.txt", b"claim me", "text/plain")
        job_id = uuid.UUID(response.json()["job_id"])
        now = datetime.now(UTC)

        with self.session_factory() as session:
            first_claim = claim_next_job(session, maximum_attempts=3, now=now)
        with self.session_factory() as session:
            second_claim = claim_next_job(
                session,
                maximum_attempts=3,
                now=now + timedelta(seconds=30),
            )
        self.assertIsNotNone(first_claim)
        self.assertEqual(first_claim[0], job_id)
        self.assertIsNone(second_claim)

        with self.session_factory() as session:
            job = session.get(IngestionJob, job_id)
            job.lease_expires_at = now - timedelta(seconds=1)
            session.commit()
        with self.session_factory() as session:
            reclaimed = claim_next_job(
                session,
                maximum_attempts=3,
                now=now + timedelta(seconds=31),
            )
        self.assertIsNotNone(reclaimed)
        self.assertEqual(reclaimed[0], job_id)
        self.assertNotEqual(reclaimed[1], first_claim[1])

    def test_older_job_finishing_late_preserves_newer_active_version(self):
        response = self.upload("admin", "early.txt", b"First edition.", "text/plain")
        doc_id = uuid.UUID(response.json()["document_id"])
        with self.session_factory() as session:
            document = session.get(Document, doc_id)
            newer = DocumentVersion(document=document, version_number=2, content_hash="f"*64,
                file_size=12, storage_key="synthetic-revision.txt", extraction_status="complete",
                embedding_status="complete")
            session.add(newer)
            session.flush()
            newer_id = newer.id
            document.active_version_id = newer_id
            session.commit()
        self.assertTrue(run_worker_once(self.session_factory, embedding_service=FakeEmbeddingService()))
        with self.session_factory() as session:
            self.assertEqual(session.get(Document, doc_id).active_version_id, newer_id)
            self.assertEqual(session.get(IngestionJob, uuid.UUID(response.json()["job_id"])).status, "complete")

    def test_scanned_pdf_is_recorded_as_needing_ocr(self):
        response = self.upload("admin", "scanned.pdf", create_pdf(page_count=2), PDF_MIME_TYPE)
        self.assertEqual(response.status_code, 202)
        job_id = uuid.UUID(response.json()["job_id"])

        self.assertTrue(run_worker_once(self.session_factory))

        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            version = session.get(DocumentVersion, job.document_version_id)
            self.assertEqual(job.status, "needs_ocr")
            self.assertEqual(job.error_code, "needs_ocr")
            self.assertEqual(version.extraction_status, "needs_ocr")

    def test_mixed_pdf_is_not_activated_when_a_page_requires_ocr(self):
        response = self.upload("admin", "mixed.pdf", create_mixed_pdf(), PDF_MIME_TYPE)
        self.assertEqual(response.status_code, 202)
        job_id = uuid.UUID(response.json()["job_id"])

        self.assertTrue(run_worker_once(self.session_factory))

        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            version = session.get(DocumentVersion, job.document_version_id)
            document = session.get(Document, version.document_id)
            self.assertEqual(job.status, "needs_ocr")
            self.assertEqual(version.extraction_status, "needs_ocr")
            self.assertIsNone(document.active_version_id)
            self.assertEqual(version.chunks, [])

    def test_worker_retry_reuses_extraction_and_persisted_embeddings(self):
        response = self.upload("admin", "large.txt", b"large source", "text/plain")
        job_id = uuid.UUID(response.json()["job_id"])
        extracted_text = " ".join(["word"] * 1500)
        extraction_result = ExtractionResult(
            text=extracted_text,
            locations=(),
            status="complete",
        )
        embeddings = FailSecondEmbeddingService()
        with patch(
            "app.workers.ingest_documents.extract_document",
            return_value=extraction_result,
        ) as extraction:
            self.assertTrue(
                run_worker_once(
                    self.session_factory,
                    embedding_service=embeddings,
                )
            )
            with Session(self.engine) as session:
                job = session.get(IngestionJob, job_id)
                version = session.get(DocumentVersion, job.document_version_id)
                first_vector_count = sum(
                    chunk.embedding is not None for chunk in version.chunks
                )
                self.assertEqual(job.status, "pending")
                self.assertEqual(job.error_code, "embedding_provider_unavailable")
                self.assertGreater(first_vector_count, 0)
                self.assertEqual(version.extracted_text, extracted_text)

            self.assertTrue(
                run_worker_once(
                    self.session_factory,
                    embedding_service=embeddings,
                )
            )
            self.assertEqual(extraction.call_count, 1)

        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            version = session.get(DocumentVersion, job.document_version_id)
            self.assertEqual(job.status, "complete")
            self.assertTrue(all(chunk.embedding is not None for chunk in version.chunks))
            self.assertEqual(version.embedding_status, "complete")

    def test_worker_reextracts_when_persisted_extractor_version_is_stale(self):
        response = self.upload("admin", "stale-extraction.txt", b"handbook text", "text/plain")
        job_id = uuid.UUID(response.json()["job_id"])
        extraction_result = ExtractionResult(
            text="SECTION 3: ANNUAL LEAVE\n\nAnnual leave details.",
            locations=(),
            status="complete",
        )

        with patch(
            "app.workers.ingest_documents.extract_document",
            return_value=extraction_result,
        ) as extraction:
            self.assertTrue(
                run_worker_once(
                    self.session_factory,
                    embedding_service=FakeEmbeddingService(),
                )
            )
            self.assertEqual(extraction.call_count, 1)

            with Session(self.engine) as session:
                job = session.get(IngestionJob, job_id)
                version = session.get(DocumentVersion, job.document_version_id)
                version.extractor_version = "document-extraction-v1"
                version.embedding_status = "pending"
                job.status = "pending"
                session.commit()

            self.assertTrue(
                run_worker_once(
                    self.session_factory,
                    embedding_service=FakeEmbeddingService(),
                )
            )
            self.assertEqual(extraction.call_count, 2)

        with Session(self.engine) as session:
            job = session.get(IngestionJob, job_id)
            version = session.get(DocumentVersion, job.document_version_id)
            self.assertEqual(job.status, "complete")
            self.assertEqual(version.extractor_version, "document-extraction-v2")


class DocumentExtractionTests(unittest.TestCase):
    def test_pdf_extracts_text_page_by_page(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "text.pdf"
            path.write_bytes(create_text_pdf())

            result = extract_document(path, "pdf")

        self.assertEqual(result.status, "complete")
        self.assertEqual([location.page_number for location in result.locations], [1, 2])
        self.assertEqual(
            [location.text for location in result.locations],
            ["Page 1 content", "Page 2 content"],
        )
        self.assertTrue(all(location.heading is None for location in result.locations))

    def test_pdf_without_extractable_text_requires_ocr(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "scanned.pdf"
            path.write_bytes(create_pdf(page_count=2))

            result = extract_document(path, "pdf")

        self.assertEqual(result.status, "needs_ocr")
        self.assertEqual(result.error_code, "needs_ocr")
        self.assertIn("requires OCR", result.error_message)

    def test_mixed_pdf_preserves_text_pages_but_requires_ocr(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "mixed.pdf"
            path.write_bytes(create_mixed_pdf())

            result = extract_document(path, "pdf")

        self.assertEqual(result.status, "needs_ocr")
        self.assertEqual(result.error_code, "needs_ocr")
        self.assertEqual(
            [location.page_number for location in result.locations],
            [1, 3],
        )
        self.assertEqual(
            [location.text for location in result.locations],
            ["Page 1 content", "Page 2 content"],
        )
        self.assertEqual(result.text, "Page 1 content\n\nPage 2 content")

    def test_docx_preserves_paragraph_order_heading_and_table_content(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "handbook.docx"
            path.write_bytes(create_docx())

            result = extract_document(path, "docx")

        self.assertEqual(result.status, "complete")
        self.assertLess(result.text.index("First paragraph."), result.text.index("Policy | Value"))
        self.assertLess(result.text.index("Policy | Value"), result.text.index("Last paragraph."))
        self.assertEqual(result.locations[0].heading, "Employee Guide")
        self.assertTrue(
            all(location.heading == "Employee Guide" for location in result.locations)
        )
        self.assertEqual(result.locations[2].structural_metadata["kind"], "table_row")

    def test_txt_preserves_paragraph_boundaries_and_locations(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "notes.txt"
            path.write_bytes(b"First paragraph.\r\n\r\nSecond paragraph.")

            result = extract_document(path, "txt")

        self.assertEqual(result.text, "First paragraph.\n\nSecond paragraph.")
        self.assertEqual(
            [location.paragraph_number for location in result.locations],
            [1, 2],
        )

    def test_txt_recognizes_numbered_headings_and_propagates_them(self):
        content = (
            "2.3 Overtime and Rest\n\n"
            "Employees may work overtime with approval.\n\n"
            "2.3.1 Rest Periods\n\n"
            "Employees receive a rest period."
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "numbered.txt"
            path.write_text(content, encoding="utf-8")

            result = extract_document(path, "txt")

        self.assertEqual(
            [location.heading for location in result.locations],
            [
                "2.3 Overtime and Rest",
                "2.3 Overtime and Rest",
                "2.3.1 Rest Periods",
                "2.3.1 Rest Periods",
            ],
        )
        self.assertIn("2.3 Overtime and Rest", result.text)
        self.assertIn("2.3.1 Rest Periods", result.text)

    def test_txt_recognizes_section_headings_and_propagates_them(self):
        content = (
            "SECTION 3: ANNUAL LEAVE AND HOLIDAY POLICY\n\n"
            "Employees are eligible for annual leave."
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "section.txt"
            path.write_text(content, encoding="utf-8")

            result = extract_document(path, "txt")

        self.assertEqual(
            [location.heading for location in result.locations],
            [
                "SECTION 3: ANNUAL LEAVE AND HOLIDAY POLICY",
                "SECTION 3: ANNUAL LEAVE AND HOLIDAY POLICY",
            ],
        )
        self.assertIn("SECTION 3: ANNUAL LEAVE AND HOLIDAY POLICY", result.text)

    def test_txt_recognizes_section_em_dash_and_replaces_it_with_subsection_heading(self):
        content = (
            "SECTION 3 — ACCESS CONTROL\n\n"
            "Access control applies to all employees.\n\n"
            "3.1 Access Provisioning\n\n"
            "Managers approve access requests."
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "em-dash-section.txt"
            path.write_text(content, encoding="utf-8")

            result = extract_document(path, "txt")

        self.assertEqual(
            [location.heading for location in result.locations],
            [
                "SECTION 3 — ACCESS CONTROL",
                "SECTION 3 — ACCESS CONTROL",
                "3.1 Access Provisioning",
                "3.1 Access Provisioning",
            ],
        )
        self.assertIn("SECTION 3 — ACCESS CONTROL", result.text)

    def test_txt_recognizes_section_en_dash_and_propagates_heading(self):
        content = (
            "SECTION 4 – INFORMATION CLASSIFICATION\n\n"
            "Information must be classified before storage."
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "en-dash-section.txt"
            path.write_text(content, encoding="utf-8")

            result = extract_document(path, "txt")

        self.assertEqual(
            [location.heading for location in result.locations],
            [
                "SECTION 4 – INFORMATION CLASSIFICATION",
                "SECTION 4 – INFORMATION CLASSIFICATION",
            ],
        )
        self.assertIn("SECTION 4 – INFORMATION CLASSIFICATION", result.text)

    def test_txt_section_heading_preserves_period_and_ascii_hyphen_separators(self):
        for separator in (".", "-"):
            with self.subTest(separator=separator):
                heading = f"SECTION 5 {separator} INCIDENT REPORTING"
                content = f"{heading}\n\nEmployees must report incidents."
                with tempfile.TemporaryDirectory() as temporary_directory:
                    path = Path(temporary_directory) / "section-separator.txt"
                    path.write_text(content, encoding="utf-8")

                    result = extract_document(path, "txt")

                self.assertEqual(
                    [location.heading for location in result.locations],
                    [heading, heading],
                )

    def test_txt_does_not_classify_numbered_sentences_or_arbitrary_uppercase(self):
        content = (
            "1. Employees must submit requests in advance.\n\n"
            "2.3 Employees must follow the approval process.\n\n"
            "EMPLOYEE POLICY"
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "not-headings.txt"
            path.write_text(content, encoding="utf-8")

            result = extract_document(path, "txt")

        self.assertTrue(all(location.heading is None for location in result.locations))

    def test_txt_invalid_utf8_has_safe_validation_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "invalid.txt"
            path.write_bytes(b"\xff\xfe")

            with self.assertRaises(DocumentExtractionError) as error:
                extract_document(path, "txt")

        self.assertEqual(error.exception.code, "invalid_encoding")
        self.assertEqual(error.exception.safe_message, "TXT files must use UTF-8 encoding.")


if __name__ == "__main__":
    unittest.main()
