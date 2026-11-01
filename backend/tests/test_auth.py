import os
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import User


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
        self.client = TestClient(app)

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

    def test_registration_hashes_password_and_assigns_default_role(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["user"]["name"], "Example Person")
        self.assertEqual(body["user"]["email"], "person@example.com")
        self.assertEqual(body["user"]["role"]["name"], "employee")
        self.assertEqual(body["token_type"], "bearer")
        self.assertNotIn("password_hash", response.text)

        with Session(self.engine) as session:
            user = session.scalar(
                select(User).where(User.email == "person@example.com")
            )
            self.assertIsNotNone(user)
            self.assertNotEqual(user.password_hash, "a-long-test-password")
            self.assertTrue(user.password_hash.startswith("$argon2"))

    def test_registration_rejects_duplicate_email(self):
        self.assertEqual(self.register().status_code, 201)

        response = self.register()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"],
            "An account with this email already exists.",
        )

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
        self.assertEqual(self.register().status_code, 201)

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

    def test_login_rejects_invalid_credentials(self):
        self.assertEqual(self.register().status_code, 201)

        response = self.client.post(
            "/api/auth/login",
            json={
                "email": "person@example.com",
                "password": "incorrect-password",
            },
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid email or password.")

    def test_me_requires_and_accepts_a_valid_token(self):
        registration = self.register()
        self.assertEqual(registration.status_code, 201)
        token = registration.json()["access_token"]

        unauthorized = self.client.get("/api/auth/me")
        authorized = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(authorized.status_code, 200)
        self.assertEqual(authorized.json()["email"], "person@example.com")
        self.assertNotIn("password_hash", authorized.text)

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


if __name__ == "__main__":
    unittest.main()
