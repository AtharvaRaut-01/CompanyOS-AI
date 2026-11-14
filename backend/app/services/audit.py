from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.audit import AdminAuditLog


def record_admin_audit(
    session: Session,
    *,
    actor_user_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: uuid.UUID | None,
    details: dict[str, object] | None = None,
) -> AdminAuditLog:
    """Add an audit record to the caller's transaction.

    Callers intentionally own the commit so the mutation and its audit record
    either succeed together or both roll back.
    """
    event = AdminAuditLog(
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        event_details=details or {},
    )
    session.add(event)
    return event
