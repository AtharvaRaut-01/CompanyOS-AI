"""Synthetic visibility matrix using the production retrieval predicates."""
import uuid
from datetime import UTC, datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Document, DocumentVersion, DocumentChunk, User
from app.services.document_retrieval import _retrieval_conditions
import test_rbac


def test_visibility_and_lifecycle_predicate_for_all_roles():
    fixture = test_rbac.RoleBasedAccessTests()
    fixture.setUp()
    try:
        chunks = {}
        with Session(fixture.engine) as session:
            admin = session.get(User, fixture.user_ids['admin'])
            for label, visibility, deleted, inactive in (
                ('company','COMPANY',False,False), ('hr','HR_ONLY',False,False),
                ('private','PRIVATE',False,False), ('deleted','COMPANY',True,False),
                ('inactive','COMPANY',False,True)):
                doc = Document(owner=admin, title='Synthetic', original_filename='fixture.txt',
                    visibility=visibility, deleted_at=datetime.now(UTC) if deleted else None)
                version = DocumentVersion(document=doc, version_number=1, content_hash='0'*64,
                    storage_key=uuid.uuid4().hex, file_size=1, extraction_status='complete',
                    embedding_status='complete', embedding_model='synthetic', embedding_dimensions=768)
                chunk = DocumentChunk(ordinal=0, text=label, embedding=[1.0]+[0.0]*767)
                version.chunks.append(chunk)
                if inactive:
                    doc.active_version = DocumentVersion(document=doc, version_number=2,
                        content_hash='1'*64, storage_key=uuid.uuid4().hex, file_size=0,
                        extraction_status='complete', embedding_status='complete',
                        embedding_model='synthetic', embedding_dimensions=768)
                else:
                    doc.active_version = version
                session.add(doc)
                session.flush()
                chunks[label] = chunk.id
            session.commit()
            for role, expected in (
                ('employee', {'company'}), ('hr', {'company','hr'}),
                ('admin', {'company','hr','private'})):
                user = session.get(User, fixture.user_ids[role])
                user.role.name = role.upper()  # Normalization must not change access.
                rows = session.execute(select(DocumentChunk.id)
                    .join(DocumentVersion, DocumentChunk.document_version_id == DocumentVersion.id)
                    .join(Document, DocumentVersion.document_id == Document.id)
                    .where(*_retrieval_conditions(user, 'synthetic'))).scalars().all()
                assert set(rows) == {chunks[name] for name in expected}
                session.rollback()
    finally:
        fixture.tearDown()
