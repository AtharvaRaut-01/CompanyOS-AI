"""Synthetic role visibility matrix using production retrieval predicates."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Document, DocumentChunk, DocumentVersion, Role, User
from app.services.document_retrieval import _retrieval_conditions


def test_visibility_and_lifecycle_predicate_for_all_roles():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            roles = {name: Role(name=name) for name in ("employee", "hr", "admin")}
            users = {
                name: User(
                    name=f"{name.title()} User",
                    email=f"{name}@example.test",
                    password_hash="synthetic-test-hash",
                    role=role,
                    is_verified=True,
                )
                for name, role in roles.items()
            }
            session.add_all([*roles.values(), *users.values()])
            session.flush()

            chunks = {}
            for label, visibility, deleted, inactive in (
                ("company", "COMPANY", False, False),
                ("hr", "HR_ONLY", False, False),
                ("private", "PRIVATE", False, False),
                ("deleted", "COMPANY", True, False),
                ("inactive", "COMPANY", False, True),
            ):
                document = Document(
                    owner=users["admin"],
                    title="Synthetic",
                    original_filename="fixture.txt",
                    visibility=visibility,
                    deleted_at=datetime.now(UTC) if deleted else None,
                )
                active = DocumentVersion(
                    document=document,
                    version_number=1,
                    content_hash="0" * 64,
                    storage_key=uuid.uuid4().hex,
                    file_size=1,
                    extraction_status="complete",
                    embedding_status="complete",
                    embedding_model="synthetic",
                    embedding_dimensions=768,
                )
                chunk = DocumentChunk(
                    ordinal=0,
                    text=label,
                    embedding=[1.0] + [0.0] * 767,
                )
                active.chunks.append(chunk)
                document.active_version = active
                if inactive:
                    document.active_version = DocumentVersion(
                        document=document,
                        version_number=2,
                        content_hash="1" * 64,
                        storage_key=uuid.uuid4().hex,
                        file_size=0,
                        extraction_status="complete",
                        embedding_status="complete",
                        embedding_model="synthetic",
                        embedding_dimensions=768,
                    )
                session.add(document)
                session.flush()
                chunks[label] = chunk.id
            session.commit()

            for role, expected in (
                ("employee", {"company"}),
                ("hr", {"company", "hr"}),
                ("admin", {"company", "hr", "private"}),
            ):
                rows = session.execute(
                    select(DocumentChunk.id)
                    .join(
                        DocumentVersion,
                        DocumentChunk.document_version_id == DocumentVersion.id,
                    )
                    .join(Document, DocumentVersion.document_id == Document.id)
                    .where(*_retrieval_conditions(users[role], "synthetic"))
                ).scalars().all()
                assert set(rows) == {chunks[name] for name in expected}
    finally:
        engine.dispose()
