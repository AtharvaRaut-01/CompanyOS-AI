from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    auth_version: Mapped[int] = mapped_column(
        nullable=False,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    role: Mapped[Role] = relationship(back_populates="users")
    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    owned_documents: Mapped[list[Document]] = relationship(
        back_populates="owner",
        foreign_keys="Document.owner_id",
    )
    document_read_grants: Mapped[list[DocumentReadGrant]] = relationship(
        back_populates="user",
        foreign_keys="DocumentReadGrant.user_id",
    )
    document_read_grants_issued: Mapped[list[DocumentReadGrant]] = relationship(
        back_populates="granted_by",
        foreign_keys="DocumentReadGrant.granted_by_user_id",
    )
    document_management_grants: Mapped[list[DocumentManagementGrant]] = relationship(
        back_populates="user",
        foreign_keys="DocumentManagementGrant.user_id",
    )
    document_management_grants_issued: Mapped[
        list[DocumentManagementGrant]
    ] = relationship(
        back_populates="granted_by",
        foreign_keys="DocumentManagementGrant.granted_by_user_id",
    )
