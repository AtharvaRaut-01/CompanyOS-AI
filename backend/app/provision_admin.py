import argparse
import getpass
import logging
import sys

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Role, User
from app.schemas.auth import RegisterRequest
from app.services.auth import ensure_auth_configured, hash_password


logger = logging.getLogger(__name__)
ROLE_DESCRIPTIONS = {
    "employee": "Default role for registered users.",
    "hr": "Human resources access.",
    "admin": "CompanyOS administrator access.",
}


def provision_admin(
    session: Session,
    *,
    name: str,
    email: str,
    password: str,
) -> User:
    validated = RegisterRequest(name=name, email=email, password=password)
    roles: dict[str, Role] = {}
    for role_name, description in ROLE_DESCRIPTIONS.items():
        role = session.scalar(
            select(Role)
            .where(Role.name == role_name)
            .order_by(Role.id)
            .limit(1)
        )
        if role is None:
            role = Role(name=role_name, description=description)
            session.add(role)
            session.flush()
        roles[role_name] = role

    existing_user = session.scalar(
        select(User).where(User.email == str(validated.email))
    )
    if existing_user is not None:
        if existing_user.role.name == "admin":
            return existing_user
        raise ValueError(
            "The email belongs to an existing non-admin user; refusing role escalation."
        )

    user = User(
        name=validated.name,
        email=str(validated.email),
        password_hash=hash_password(validated.password),
        role=roles["admin"],
        is_verified=True,
    )
    session.add(user)
    session.flush()
    return user


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Provision the initial CompanyOS administrator."
    )
    parser.add_argument("--name", required=True, help="Administrator display name.")
    parser.add_argument("--email", required=True, help="Administrator email.")
    args = parser.parse_args()

    if SessionLocal is None:
        print("Database is not configured.", file=sys.stderr)
        return 1

    try:
        ensure_auth_configured()
        password = getpass.getpass("Admin password (12-128 characters): ")
        confirmation = getpass.getpass("Confirm admin password: ")
        if password != confirmation:
            print("Passwords do not match.", file=sys.stderr)
            return 1

        with SessionLocal() as session:
            user = provision_admin(
                session,
                name=args.name,
                email=args.email,
                password=password,
            )
            session.commit()
            print(f"Admin account is ready for {user.email}.")
        return 0
    except (ValueError, ValidationError) as error:
        print(f"Admin provisioning failed: {error}", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        logger.exception("Database error during admin provisioning")
        print(
            f"Admin provisioning failed due to a database error ({type(error).__name__}).",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
