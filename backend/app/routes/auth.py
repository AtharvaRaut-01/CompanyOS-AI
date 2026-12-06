import logging
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies.auth import get_current_user, require_roles
from app.models import Role, User
from app.schemas.auth import (
    AdminUserCreateRequest,
    AdminUserCreateResponse,
    AdminUserListResponse,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth import (
    access_token_expiry_seconds,
    create_access_token,
    ensure_auth_configured,
    hash_password,
    verify_login_password,
    verify_password,
)
from app.services.audit import record_admin_audit


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["authentication"])
def _token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, user.auth_version),
        expires_in=access_token_expiry_seconds(),
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_403_FORBIDDEN,
)
def register(
    request: RegisterRequest,
) -> TokenResponse:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Public registration is disabled. Contact an administrator for an account.",
    )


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

    password_matches = verify_login_password(
        request.password,
        user.password_hash if user is not None else None,
    )
    if user is None or not user.is_active or not user.is_verified or not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _token_response(user)


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)


@router.post("/change-password", response_model=TokenResponse)
def change_password(
    request: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TokenResponse:
    if not verify_password(request.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if verify_password(request.new_password, user.password_hash):
        raise HTTPException(status_code=422, detail="New password must be different.")
    user.password_hash = hash_password(request.new_password)
    user.must_change_password = False
    user.password_changed_at = datetime.now(UTC)
    user.auth_version += 1
    try:
        session.commit()
        session.refresh(user)
    except SQLAlchemyError as error:
        session.rollback()
        raise HTTPException(status_code=503, detail="Password change could not be completed.") from error
    return _token_response(user)


admin_router = APIRouter(prefix="/api/admin/users", tags=["user management"])


@admin_router.get("", response_model=AdminUserListResponse)
def list_users(
    search: str | None = Query(default=None, max_length=320),
    role: str | None = Query(default=None, pattern="^(employee|hr|admin)$"),
    account_status: str | None = Query(default=None, pattern="^(active|inactive)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> AdminUserListResponse:
    conditions = []
    normalized_search = search.strip() if search else ""
    if normalized_search:
        pattern = f"%{normalized_search}%"
        conditions.append(or_(User.name.ilike(pattern), User.email.ilike(pattern)))
    if role:
        conditions.append(Role.name == role)
    if account_status:
        conditions.append(User.is_active.is_(account_status == "active"))

    try:
        total = session.scalar(
            select(func.count(User.id)).join(Role).where(*conditions)
        ) or 0
        users = session.scalars(
            select(User)
            .options(joinedload(User.role))
            .join(Role)
            .where(*conditions)
            .order_by(User.created_at.desc(), User.id)
            .limit(limit)
            .offset(offset)
        ).all()
    except SQLAlchemyError as error:
        logger.exception("Database operation failed while listing users")
        raise HTTPException(status_code=503, detail="User management is currently unavailable.") from error

    return AdminUserListResponse(
        items=[UserResponse.model_validate(user) for user in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@admin_router.post("", response_model=AdminUserCreateResponse, status_code=201)
def create_user(
    request: AdminUserCreateRequest,
    admin: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> AdminUserCreateResponse:
    existing = session.scalar(select(User.id).where(User.email == str(request.email)))
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    role = session.scalar(select(Role).where(Role.name == request.role))
    if role is None:
        raise HTTPException(status_code=503, detail="The requested role is not configured.")
    temporary_password = secrets.token_urlsafe(24)
    user = User(
        name=request.name,
        email=str(request.email),
        password_hash=hash_password(temporary_password),
        role=role,
        is_active=True,
        is_verified=True,
        must_change_password=True,
    )
    session.add(user)
    try:
        session.flush()
        record_admin_audit(
            session,
            actor_user_id=admin.id,
            action="user.created",
            target_type="user",
            target_id=user.id,
            details={"role": request.role},
        )
        session.commit()
        session.refresh(user)
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from error
    except SQLAlchemyError as error:
        session.rollback()
        raise HTTPException(
            status_code=503,
            detail="Account creation could not be completed.",
        ) from error
    return AdminUserCreateResponse(
        user=UserResponse.model_validate(user),
        temporary_password=temporary_password,
    )


@admin_router.post("/{user_id}/deactivate", response_model=UserResponse)
def deactivate_user(
    user_id: uuid.UUID,
    admin: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> UserResponse:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Administrators cannot deactivate themselves.")
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    was_active = user.is_active
    user.is_active = False
    if was_active:
        user.auth_version += 1
    try:
        if was_active:
            record_admin_audit(
                session,
                actor_user_id=admin.id,
                action="user.deactivated",
                target_type="user",
                target_id=user.id,
                details={"role": user.role.name},
            )
        session.commit()
        session.refresh(user)
    except SQLAlchemyError as error:
        session.rollback()
        raise HTTPException(status_code=503, detail="Account deactivation could not be completed.") from error
    return UserResponse.model_validate(user)
