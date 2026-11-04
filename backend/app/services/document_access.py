from __future__ import annotations

import uuid

from sqlalchemy import and_, or_
from sqlalchemy.sql.elements import ColumnElement

from app.models import Document, DocumentManagementGrant, DocumentReadGrant, User


def readable_document_predicate(user: User) -> ColumnElement[bool]:
    read_granted = Document.read_grants.any(DocumentReadGrant.user_id == user.id)
    if user.role.name == "hr":
        restricted_visibility = Document.visibility == "HR_ONLY"
    elif user.role.name == "admin":
        restricted_visibility = and_(
            Document.visibility == "HR_ONLY",
            read_granted,
        )
    else:
        restricted_visibility = False

    return or_(
        Document.visibility == "COMPANY",
        restricted_visibility,
        and_(
            Document.visibility == "PRIVATE",
            or_(Document.owner_id == user.id, read_granted),
        ),
    )


def manageable_document_predicate(user_id: uuid.UUID) -> ColumnElement[bool]:
    return or_(
        Document.owner_id == user_id,
        Document.management_grants.any(
            DocumentManagementGrant.user_id == user_id
        ),
    )
