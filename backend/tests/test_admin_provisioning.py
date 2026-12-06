import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Role, User
from app.services.auth import hash_password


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
