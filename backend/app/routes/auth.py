import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models import Role, User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services.auth import (
    access_token_expiry_seconds,
    create_access_token,
    ensure_auth_configured,
    hash_password,
    verify_password,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["authentication"])
DEFAULT_ROLE_NAME = "employee"


def _token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id),
        expires_in=access_token_expiry_seconds(),
        user=UserResponse.model_validate(user),
    )


def _is_email_unique_violation(error: IntegrityError) -> bool:
    original = error.orig
    constraint_name = getattr(getattr(original, "diag", None), "constraint_name", None)
    return constraint_name == "users_email_key" or (
        "unique constraint failed: users.email" in str(original).lower()
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    request: RegisterRequest,
    session: Session = Depends(get_db),
) -> TokenResponse:
    ensure_auth_configured()
    try:
        existing_user = session.scalar(
            select(User.id).where(User.email == str(request.email))
        )
        if existing_user is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        role = session.scalar(
            select(Role)
            .where(Role.name == DEFAULT_ROLE_NAME)
            .order_by(Role.id)
            .limit(1)
        )
        if role is None:
            role = Role(
                name=DEFAULT_ROLE_NAME,
                description="Default role for registered users.",
            )
            session.add(role)
            session.flush()

        user = User(
            name=request.name,
            email=str(request.email),
            password_hash=hash_password(request.password),
            role=role,
        )
        session.add(user)

        session.commit()
        session.refresh(user)
    except IntegrityError as error:
        session.rollback()
        if _is_email_unique_violation(error):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            ) from error
        logger.exception("Database constraint failed during registration")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration could not be completed.",
        ) from error
    except SQLAlchemyError as error:
        session.rollback()
        logger.exception("Database operation failed during registration")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration could not be completed.",
        ) from error

    return _token_response(user)


@router.post("/login", response_model=TokenResponse)
def login(
    request: LoginRequest,
    session: Session = Depends(get_db),
) -> TokenResponse:
    ensure_auth_configured()
    try:
        user = session.scalar(
            select(User)
            .options(joinedload(User.role))
            .where(User.email == str(request.email))
        )
    except SQLAlchemyError as error:
        logger.exception("Database operation failed during login")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is currently unavailable.",
        ) from error

    if user is None or not user.is_active or not verify_password(
        request.password,
        user.password_hash if user is not None else "",
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _token_response(user)


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)
