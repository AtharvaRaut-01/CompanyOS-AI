import logging
from app.middleware.performance import stage
import uuid
from typing import Annotated, Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import Role, User
from app.services.auth import decode_access_token


logger = logging.getLogger(__name__)
bearer_scheme = HTTPBearer(auto_error=False)
SUPPORTED_ROLES = frozenset({"employee", "hr", "admin"})


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: Annotated[Session, Depends(get_db)],
) -> User:
    with stage('authentication'):
        unauthorized = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
        if credentials is None:
            raise unauthorized

        try:
            user_id, token_version = decode_access_token(credentials.credentials)
        except jwt.InvalidTokenError:
            raise unauthorized from None
        except HTTPException:
            raise

        try:
            user = session.scalar(
                select(User)
                .options(joinedload(User.role))
                .where(
                    User.id == user_id,
                    User.is_active.is_(True),
                    User.is_verified.is_(True),
                    User.auth_version == token_version,
                )
            )
        except SQLAlchemyError as error:
            logger.exception("Database operation failed while resolving current user")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service is currently unavailable.",
            ) from error

        if user is None:
            raise unauthorized
        return user


def require_password_change_complete(
    user: User = Depends(get_current_user),
) -> User:
    with stage('authorization'):
        if user.must_change_password:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You must change your password before accessing this resource.",
            )
        return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    if not allowed_roles or not set(allowed_roles) <= SUPPORTED_ROLES:
        raise ValueError("Authorization dependencies require supported role names.")

    def role_checker(
        user: User = Depends(require_password_change_complete),
        session: Session = Depends(get_db),
    ) -> User:
        try:
            current_role = session.scalar(
                select(Role.name)
                .join(User, User.role_id == Role.id)
                .where(User.id == user.id)
            )
        except SQLAlchemyError as error:
            logger.exception("Database operation failed while checking user role")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authorization service is currently unavailable.",
            ) from error

        if current_role is None or current_role.casefold() not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )
        return user

    return role_checker
