import os
import unittest
import uuid
from unittest.mock import patch

from support import isolated_test_client
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import AdminAuditLog, Role, User
from app.services.auth import create_access_token, hash_password


TEST_SECRET = "admin-user-test-secret-that-is-long-enough-123456"


class AdminUserApiTests(unittest.TestCase):
    def setUp(self):
        self.settings_patch = patch.dict(os.environ, {"JWT_SECRET_KEY": TEST_SECRET})
        self.settings_patch.start()
        get_settings.cache_clear()
        self.engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine)
        with Session(self.engine) as session:
            self.roles = {name: Role(name=name) for name in ("employee", "hr", "admin")}
            session.add_all(self.roles.values())
            session.flush()
            self.users = {
                name: User(name=name.title(), email=f"{name}@example.com", password_hash=hash_password("existing-password"), role=self.roles[name], is_verified=True)
                for name in ("employee", "hr", "admin")
            }
            session.add_all(self.users.values())
            session.commit()
            self.ids = {name: user.id for name, user in self.users.items()}

        def override_get_db():
            with self.factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = isolated_test_client(app)
        self.tokens = {name: create_access_token(user_id) for name, user_id in self.ids.items()}

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        get_settings.cache_clear()
        self.settings_patch.stop()

    def post_as(self, path, role, **kwargs):
        return self.client.post(path, headers={"Authorization": f"Bearer {self.tokens[role]}"}, **kwargs)

    def get_as(self, path, role, **kwargs):
        return self.client.get(path, headers={"Authorization": f"Bearer {self.tokens[role]}"}, **kwargs)

    def test_admin_lists_users_with_search_role_status_and_pagination(self):
        with Session(self.engine) as session:
            session.add_all([
                User(name="Active Analyst", email="analyst@example.com", password_hash="hash", role=self.roles["employee"], is_active=True, is_verified=True),
                User(name="Inactive Partner", email="partner@example.com", password_hash="hash", role=self.roles["hr"], is_active=False, is_verified=True),
            ])
            session.commit()

        first_page = self.get_as("/api/admin/users?limit=2&offset=0", "admin")
        searched = self.get_as("/api/admin/users?search=partner", "admin")
        filtered = self.get_as("/api/admin/users?role=hr&account_status=inactive", "admin")

        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(first_page.json()["limit"], 2)
        self.assertEqual(first_page.json()["offset"], 0)
        self.assertEqual(first_page.json()["total"], 5)
        self.assertEqual(len(first_page.json()["items"]), 2)
        self.assertEqual(searched.json()["total"], 1)
        self.assertEqual(searched.json()["items"][0]["email"], "partner@example.com")
        self.assertEqual(filtered.json()["total"], 1)
        self.assertEqual(filtered.json()["items"][0]["role"]["name"], "hr")
        self.assertFalse(filtered.json()["items"][0]["is_active"])
        self.assertNotIn("password_hash", first_page.text)
        self.assertNotIn("temporary_password", first_page.text)

    def test_non_admins_cannot_list_users(self):
        for role in ("employee", "hr"):
            with self.subTest(role=role):
                self.assertEqual(self.get_as("/api/admin/users", role).status_code, 403)

    def test_admin_creates_employee_and_hr_with_one_time_temporary_password(self):
        for role in ("employee", "hr"):
            response = self.post_as("/api/admin/users", "admin", json={"name": f"New {role}", "email": f"new-{role}@example.com", "role": role})
            self.assertEqual(response.status_code, 201)
            body = response.json()
            self.assertIn("temporary_password", body)
            self.assertEqual(body["user"]["role"]["name"], role)
            self.assertTrue(body["user"]["is_active"])
            self.assertTrue(body["user"]["must_change_password"])
            self.assertNotIn("password_hash", response.text)
            self.assertNotIn("is_verified", body["user"])
            with Session(self.engine) as session:
                user = session.scalar(select(User).where(User.email == f"new-{role}@example.com"))
                self.assertTrue(user.is_verified)
                self.assertTrue(user.must_change_password)
                event = session.scalar(
                    select(AdminAuditLog).where(
                        AdminAuditLog.action == "user.created",
                        AdminAuditLog.target_id == user.id,
                    )
                )
                self.assertEqual(event.actor_user_id, self.ids["admin"])
                self.assertEqual(event.event_details, {"role": role})
                self.assertNotIn("password", str(event.event_details).lower())

    def test_non_admins_cannot_create_users_and_admin_role_is_rejected(self):
        for role in ("employee", "hr"):
            response = self.post_as("/api/admin/users", role, json={"name": "Blocked", "email": f"blocked-{role}@example.com", "role": "employee"})
            self.assertEqual(response.status_code, 403)
        response = self.post_as("/api/admin/users", "admin", json={"name": "No Admin", "email": "no-admin@example.com", "role": "admin"})
        self.assertEqual(response.status_code, 422)

    def test_duplicate_email_is_rejected(self):
        response = self.post_as("/api/admin/users", "admin", json={"name": "Duplicate", "email": "EMPLOYEE@example.com", "role": "employee"})
        self.assertEqual(response.status_code, 409)

    def test_temporary_password_is_forced_to_change_before_normal_access(self):
        created = self.post_as("/api/admin/users", "admin", json={"name": "Forced", "email": "forced@example.com", "role": "employee"}).json()
        user_id = created["user"]["id"]
        token = self.client.post("/api/auth/login", json={"email": "forced@example.com", "password": created["temporary_password"]}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/rbac/employee", headers=headers).status_code, 403)
        changed = self.client.post("/api/auth/change-password", headers=headers, json={"current_password": created["temporary_password"], "new_password": "a-new-secure-password"})
        self.assertEqual(changed.status_code, 200)
        self.assertFalse(changed.json()["user"]["must_change_password"])
        replacement_headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
        self.assertEqual(self.client.get("/api/auth/me", headers=replacement_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 401)
        self.assertEqual(self.client.get("/api/rbac/employee", headers=replacement_headers).status_code, 200)
        with Session(self.engine) as session:
            self.assertIsNotNone(session.get(User, uuid.UUID(user_id)).password_changed_at)

    def test_deactivation_rejects_login_and_existing_jwt_and_self_deactivation(self):
        response = self.post_as("/api/admin/users", "admin", json={"name": "Deactivatable", "email": "deactivate@example.com", "role": "employee"})
        user_id = response.json()["user"]["id"]
        token = self.client.post("/api/auth/login", json={"email": "deactivate@example.com", "password": response.json()["temporary_password"]}).json()["access_token"]
        deactivated = self.post_as(f"/api/admin/users/{user_id}/deactivate", "admin")
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.json()["is_active"])
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={"email": "deactivate@example.com", "password": response.json()["temporary_password"]}).status_code, 401)
        self.assertEqual(self.post_as(f"/api/admin/users/{self.ids['admin']}/deactivate", "admin").status_code, 400)
        with Session(self.engine) as session:
            event = session.scalar(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "user.deactivated",
                    AdminAuditLog.target_id == uuid.UUID(user_id),
                )
            )
            self.assertIsNotNone(event)

    def test_audit_log_is_admin_only_paginated_and_contains_no_credentials(self):
        created = self.post_as(
            "/api/admin/users",
            "admin",
            json={"name": "Audited", "email": "audited@example.com", "role": "employee"},
        )
        temporary_password = created.json()["temporary_password"]

        for role in ("employee", "hr"):
            self.assertEqual(self.get_as("/api/admin/audit-logs", role).status_code, 403)
        response = self.get_as("/api/admin/audit-logs?action=user.created&limit=1", "admin")

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.json()["total"], 1)
        self.assertEqual(len(response.json()["items"]), 1)
        self.assertNotIn(temporary_password, response.text)
        self.assertNotIn("password_hash", response.text)


if __name__ == "__main__":
    unittest.main()
