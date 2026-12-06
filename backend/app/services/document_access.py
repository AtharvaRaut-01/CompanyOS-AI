from __future__ import annotations

from sqlalchemy import false, true
from sqlalchemy.sql.elements import ColumnElement

from app.models import Document, User


def is_admin(user: User) -> bool:
    return user.role.name.casefold() == "admin"


def readable_document_predicate(user: User) -> ColumnElement[bool]:
    role_name = user.role.name.casefold()
    if role_name == "admin":
        return Document.visibility.in_(("COMPANY", "HR_ONLY", "PRIVATE"))
    if role_name == "hr":
        return Document.visibility.in_(("COMPANY", "HR_ONLY"))
    if role_name == "employee":
        return Document.visibility == "COMPANY"
    return false()


def manageable_document_predicate(user: User) -> ColumnElement[bool]:
    return true() if is_admin(user) else false()
