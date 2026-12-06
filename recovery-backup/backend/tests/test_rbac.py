import os
import unittest
from unittest.mock import patch

from support import isolated_test_client
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Role, User
from app.services.auth import create_access_token, hash_password


JWT_TEST_SECRET = "rbac-test-secret-that-is-long-enough-123456"


class RoleBasedAccessTests(unittest.TestCase):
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
        with self.session_factory() as session:
            self.roles = {
                name: Role(name=name, description=f"{name} role")
                for name in ("employee", "hr", "admin")
            }
            session.add_all(self.roles.values())
            session.flush()
            self.users = {
                name: User(
                    name=f"{name.title()} User",
                    email=f"{name}@example.com",
                    password_hash=hash_password("test-password"),
                    role=self.roles[name],
                    is_verified=True,
                )
                for name in ("employee", "hr", "admin")
            }
            session.add_all(self.users.values())
            session.commit()
            self.user_ids = {
                name: user.id for name, user in self.users.items()
            }
            self.role_ids = {
                name: role.id for name, role in self.roles.items()
            }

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

    def get_as(self, path: str, role: str):
        return self.client.get(
            path,
            headers={"Authorization": f"Bearer {self.tokens[role]}"},
        )

    def test_employee_can_access_employee_endpoint(self):
        response = self.get_as("/api/rbac/employee", "employee")

        self.assertEqual(response.status_code, 200)

    def test_employee_cannot_access_hr_or_admin_endpoint(self):
        hr_response = self.get_as("/api/rbac/hr", "employee")
        admin_response = self.get_as("/api/rbac/admin", "employee")

        self.assertEqual(hr_response.status_code, 403)
        self.assertEqual(admin_response.status_code, 403)

    def test_hr_can_access_hr_and_employee_endpoints(self):
        hr_response = self.get_as("/api/rbac/hr", "hr")
        employee_response = self.get_as("/api/rbac/employee", "hr")

        self.assertEqual(hr_response.status_code, 200)
        self.assertEqual(employee_response.status_code, 200)

    def test_hr_cannot_access_admin_endpoint(self):
        response = self.get_as("/api/rbac/admin", "hr")

        self.assertEqual(response.status_code, 403)

    def test_admin_can_access_all_endpoints(self):
        for path in ("/api/rbac/employee", "/api/rbac/hr", "/api/rbac/admin"):
            with self.subTest(path=path):
                self.assertEqual(self.get_as(path, "admin").status_code, 200)

    def test_missing_and_invalid_tokens_return_401(self):
        missing = self.client.get("/api/rbac/admin")
        invalid = self.client.get(
            "/api/rbac/admin",
            headers={"Authorization": "Bearer invalid-token"},
        )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(invalid.status_code, 401)

    def test_role_changes_take_effect_for_existing_token(self):
        token = self.tokens["employee"]
        headers = {"Authorization": f"Bearer {token}"}
        initially_forbidden = self.client.get("/api/rbac/hr", headers=headers)
        with Session(self.engine) as session:
            user = session.get(User, self.user_ids["employee"])
            user.role_id = self.role_ids["hr"]
            session.commit()
        now_allowed = self.client.get("/api/rbac/hr", headers=headers)

        self.assertEqual(initially_forbidden.status_code, 403)
        self.assertEqual(now_allowed.status_code, 200)


class AdminProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_provisioning_creates_roles_and_admin_and_is_idempotent(self):
        from app.provision_admin import provision_admin

        with Session(self.engine) as session:
            admin = provision_admin(
                session,
                name="Initial Admin",
                email="initial-admin@example.com",
                password="a-strong-initial-admin-password",
            )
            admin_id = admin.id
            session.commit()

            repeated_admin = provision_admin(
                session,
                name="Different Name",
                email="initial-admin@example.com",
                password="another-strong-admin-password",
            )

            self.assertEqual(repeated_admin.id, admin_id)
            self.assertEqual(
                set(session.scalars(select(Role.name))),
                {"employee", "hr", "admin"},
            )
            self.assertEqual(
                session.scalar(select(User).where(User.id == admin_id)).role.name,
                "admin",
            )
            self.assertTrue(
                session.scalar(select(User).where(User.id == admin_id)).is_verified
            )

    def test_provisioning_refuses_to_escalate_existing_user(self):
        from app.provision_admin import provision_admin

        with Session(self.engine) as session:
            employee_role = Role(name="employee")
            session.add(employee_role)
            session.flush()
            session.add(
                User(
                    name="Existing Employee",
                    email="existing@example.com",
                    password_hash=hash_password("employee-password"),
                    role=employee_role,
                    is_verified=True,
                )
            )
            session.commit()

            with self.assertRaisesRegex(ValueError, "refusing role escalation"):
                provision_admin(
                    session,
                    name="Existing Employee",
                    email="existing@example.com",
                    password="new-strong-admin-password",
                )

    def test_role_names_are_unique(self):
        with Session(self.engine) as session:
            session.add_all([Role(name="hr"), Role(name="hr")])

            with self.assertRaises(IntegrityError):
                session.commit()


if __name__ == "__main__":
    unittest.main()
