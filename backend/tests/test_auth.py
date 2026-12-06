import os
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import jwt
from support import isolated_test_client
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Role, User
from app.services.auth import create_access_token, hash_password, verify_login_password


JWT_TEST_SECRET = "unit-test-secret-that-is-long-enough-123456"


class AuthenticationRouteTests(unittest.TestCase):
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

        def override_get_db():
            with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        self.client = isolated_test_client(app)

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        get_settings.cache_clear()
        self.settings_patch.stop()

    def register(self, email: str = "person@example.com"):
        return self.client.post(
            "/api/auth/register",
            json={
                "name": "  Example Person  ",
                "email": email,
                "password": "a-long-test-password",
            },
        )

    def test_public_registration_is_disabled_without_creating_an_account(self):
        response = self.register()

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "Public registration is disabled. Contact an administrator for an account.")

        with Session(self.engine) as session:
            user = session.scalar(
                select(User).where(User.email == "person@example.com")
            )
            self.assertIsNone(user)

    def test_registration_rejects_duplicate_email(self):
        self.assertEqual(self.register().status_code, 403)

        response = self.register()

        self.assertEqual(response.status_code, 403)

    def test_registration_rejects_invalid_email_and_short_password(self):
        invalid_email = self.client.post(
            "/api/auth/register",
            json={
                "name": "Example",
                "email": "not-an-email",
                "password": "a-long-test-password",
            },
        )
        short_password = self.client.post(
            "/api/auth/register",
            json={
                "name": "Example",
                "email": "person@example.com",
                "password": "short",
            },
        )

        self.assertEqual(invalid_email.status_code, 422)
        self.assertEqual(short_password.status_code, 422)

    def test_registration_does_not_accept_a_client_selected_role(self):
        response = self.client.post(
            "/api/auth/register",
            json={
                "name": "Example",
                "email": "person@example.com",
                "password": "a-long-test-password",
                "role_id": str(uuid.uuid4()),
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_login_validates_password_and_returns_access_token(self):
        with Session(self.engine) as session:
            role = Role(name="employee")
            user = User(name="Verified User", email="person@example.com", password_hash=hash_password("a-long-test-password"), role=role, is_verified=True)
            session.add_all([role, user])
            session.commit()

        response = self.client.post(
            "/api/auth/login",
            json={
                "email": "PERSON@example.com",
                "password": "a-long-test-password",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("password_hash", response.text)
        claims = jwt.decode(
            response.json()["access_token"],
            JWT_TEST_SECRET,
            algorithms=["HS256"],
        )
        self.assertEqual(claims["sub"], response.json()["user"]["id"])
        self.assertEqual(claims["ver"], 0)

    def test_login_rejects_invalid_credentials(self):
        with Session(self.engine) as session:
            role = Role(name="employee")
            user = User(name="Verified User", email="person@example.com", password_hash=hash_password("a-long-test-password"), role=role, is_verified=True)
            session.add_all([role, user])
            session.commit()

        response = self.client.post(
            "/api/auth/login",
            json={
                "email": "person@example.com",
                "password": "incorrect-password",
            },
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid email or password.")

        unknown = self.client.post(
            "/api/auth/login",
            json={
                "email": "unknown@example.com",
                "password": "incorrect-password",
            },
        )
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(unknown.json(), response.json())

    def test_unknown_account_login_still_performs_password_verification(self):
        with patch("app.services.auth.verify_password", return_value=False) as verify:
            self.assertFalse(verify_login_password("candidate-password", None))

        verify.assert_called_once()
        self.assertEqual(verify.call_args.args[0], "candidate-password")
        self.assertTrue(verify.call_args.args[1])

    def test_me_requires_and_accepts_a_valid_token(self):
        with Session(self.engine) as session:
            role = Role(name="employee")
            user = User(name="Verified User", email="person@example.com", password_hash=hash_password("a-long-test-password"), role=role, is_verified=True)
            session.add_all([role, user])
            session.commit()
            token = create_access_token(user.id)

        unauthorized = self.client.get("/api/auth/me")
        authorized = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(authorized.status_code, 200)
        self.assertEqual(authorized.json()["email"], "person@example.com")
        self.assertNotIn("password_hash", authorized.text)

    def test_unverified_user_cannot_login_or_call_protected_apis(self):
        with Session(self.engine) as session:
            role = Role(name="employee")
            user = User(name="Pending User", email="pending@example.com", password_hash=hash_password("a-long-test-password"), role=role, is_verified=False)
            session.add_all([role, user])
            session.commit()
            token = create_access_token(user.id)

        login = self.client.post("/api/auth/login", json={"email": "pending@example.com", "password": "a-long-test-password"})
        self.assertEqual(login.status_code, 401)
        headers = {"Authorization": f"Bearer {token}"}
        for path, method in (("/api/auth/me", "get"), ("/api/documents", "get"), ("/api/chat", "post")):
            with self.subTest(path=path):
                response = self.client.request(method.upper(), path, headers=headers, json={"message": "hello"} if method == "post" else None)
                self.assertEqual(response.status_code, 401)

    def test_me_rejects_invalid_and_expired_tokens(self):
        invalid = self.client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        now = datetime.now(UTC)
        expired_token = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "iat": now - timedelta(minutes=2),
                "exp": now - timedelta(minutes=1),
            },
            JWT_TEST_SECRET,
            algorithm="HS256",
        )
        expired = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )

        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(expired.status_code, 401)
        self.assertEqual(
            invalid.json()["detail"],
            "Invalid or expired access token.",
        )
        self.assertEqual(
            expired.json()["detail"],
            "Invalid or expired access token.",
        )

    def test_password_change_revokes_old_token_and_returns_working_replacement(self):
        with Session(self.engine) as session:
            role = Role(name="employee")
            user = User(name="Employee", email="versioned@example.com", password_hash=hash_password("old-password-123"), role=role, is_verified=True)
            session.add_all([role, user])
            session.commit()
            user_id = user.id
        login = self.client.post("/api/auth/login", json={"email": "versioned@example.com", "password": "old-password-123"})
        old_token = login.json()["access_token"]
        changed = self.client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {old_token}"},
            json={"current_password": "old-password-123", "new_password": "new-password-456"},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertIn("access_token", changed.json())
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code, 401)
        replacement = changed.json()["access_token"]
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {replacement}"}).status_code, 200)
        with Session(self.engine) as session:
            self.assertEqual(session.get(User, user_id).auth_version, 1)

    def test_deactivation_then_reactivation_does_not_revive_old_token(self):
        with Session(self.engine) as session:
            employee_role = Role(name="employee")
            admin_role = Role(name="admin")
            employee = User(name="Employee", email="reactivate@example.com", password_hash=hash_password("employee-password"), role=employee_role, is_verified=True)
            admin = User(name="Admin", email="reactivate-admin@example.com", password_hash=hash_password("admin-password"), role=admin_role, is_verified=True)
            session.add_all([employee_role, admin_role, employee, admin])
            session.commit()
            employee_id, admin_id = employee.id, admin.id
        employee_token = create_access_token(employee_id, 0)
        admin_token = create_access_token(admin_id, 0)
        deactivated = self.client.post(
            f"/api/admin/users/{employee_id}/deactivate",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(deactivated.status_code, 200)
        with Session(self.engine) as session:
            employee = session.get(User, employee_id)
            employee.is_active = True
            session.commit()
        stale = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {employee_token}"})
        self.assertEqual(stale.status_code, 401)
        replacement = self.client.post("/api/auth/login", json={"email": "reactivate@example.com", "password": "employee-password"})
        self.assertEqual(replacement.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {replacement.json()['access_token']}"}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
