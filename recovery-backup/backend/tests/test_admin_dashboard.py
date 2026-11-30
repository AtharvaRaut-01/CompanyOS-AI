import os
import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

from support import isolated_test_client
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Document, DocumentVersion, IngestionJob, Role, User
from app.services.auth import create_access_token


TEST_SECRET = "admin-dashboard-test-secret-that-is-long-enough-123"


class AdminDashboardApiTests(unittest.TestCase):
    def setUp(self):
        self.settings_patch = patch.dict(os.environ, {"JWT_SECRET_KEY": TEST_SECRET})
        self.settings_patch.start()
        get_settings.cache_clear()
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine)
        with Session(self.engine) as session:
            roles = {name: Role(name=name) for name in ("employee", "hr", "admin")}
            session.add_all(roles.values())
            session.flush()
            users = {
                name: User(
                    name=name.title(),
                    email=f"{name}@example.test",
                    password_hash="test-hash",
                    role=roles[name],
                    is_verified=True,
                )
                for name in roles
            }
            session.add_all(users.values())
            session.flush()
            session.add(
                User(
                    name="Inactive Employee",
                    email="inactive@example.test",
                    password_hash="test-hash",
                    role=roles["employee"],
                    is_active=False,
                    is_verified=True,
                )
            )
            self.user_ids = {name: user.id for name, user in users.items()}
            for index, (visibility, status) in enumerate(
                (("COMPANY", "pending"), ("HR_ONLY", "running"), ("PRIVATE", "failed")),
                start=1,
            ):
                document = Document(
                    owner=users["admin"],
                    title=f"{visibility} policy",
                    original_filename=f"policy-{index}.txt",
                    visibility=visibility,
                )
                version = DocumentVersion(
                    document=document,
                    version_number=1,
                    content_hash=f"{index:064x}",
                    storage_key=f"policy-{index}.txt",
                    file_size=10,
                )
                version.ingestion_job = IngestionJob(
                    status=status,
                    attempt_count=index,
                    error_code="safe_error" if status == "failed" else None,
                    error_message="Safe processing failure." if status == "failed" else None,
                )
                session.add(document)
            deleted = Document(
                owner=users["admin"],
                title="Deleted policy",
                original_filename="deleted.txt",
                visibility="COMPANY",
                deleted_at=datetime.now(UTC),
            )
            deleted_version = DocumentVersion(
                document=deleted,
                version_number=1,
                content_hash="d" * 64,
                storage_key="deleted.txt",
                file_size=10,
            )
            deleted_version.ingestion_job = IngestionJob(status="complete")
            session.add(deleted)
            session.commit()

        def override_get_db():
            with self.factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = isolated_test_client(app)
        self.tokens = {name: create_access_token(user_id) for name, user_id in self.user_ids.items()}

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        get_settings.cache_clear()
        self.settings_patch.stop()

    def get_as(self, path: str, user: str):
        return self.client.get(path, headers={"Authorization": f"Bearer {self.tokens[user]}"})

    def test_overview_uses_database_counts_and_excludes_deleted_documents(self):
        response = self.get_as("/api/admin/overview", "admin")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["users"]["total"], 4)
        self.assertEqual(body["users"]["counts"], {"employee": 2, "hr": 1, "admin": 1})
        self.assertEqual(body["user_status"]["counts"], {"active": 3, "inactive": 1})
        self.assertEqual(body["documents"]["total"], 3)
        self.assertEqual(body["documents"]["counts"], {"COMPANY": 1, "HR_ONLY": 1, "PRIVATE": 1})
        self.assertEqual(body["ingestion_jobs"]["total"], 3)
        self.assertEqual(body["ingestion_jobs"]["counts"]["failed"], 1)

    def test_ingestion_list_supports_filtering_and_pagination_without_storage_paths(self):
        response = self.get_as("/api/admin/ingestion-jobs?limit=2&offset=0", "admin")
        failed = self.get_as("/api/admin/ingestion-jobs?status=failed", "admin")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 3)
        self.assertEqual(len(response.json()["items"]), 2)
        self.assertEqual(failed.json()["total"], 1)
        self.assertEqual(failed.json()["items"][0]["document_title"], "PRIVATE policy")
        self.assertEqual(failed.json()["items"][0]["error_message"], "Safe processing failure.")
        self.assertNotIn("storage_key", response.text)

    def test_non_admins_cannot_access_overview_or_ingestion_monitoring(self):
        for user in ("employee", "hr"):
            for path in ("/api/admin/overview", "/api/admin/ingestion-jobs"):
                with self.subTest(user=user, path=path):
                    self.assertEqual(self.get_as(path, user).status_code, 403)

