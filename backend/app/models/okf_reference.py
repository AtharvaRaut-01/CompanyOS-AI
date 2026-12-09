"""Cross-build references; structural same-version edge constraints remain untouched."""
import uuid
from sqlalchemy import Table,Column,Uuid,String,Integer,DateTime,ForeignKey,ForeignKeyConstraint,UniqueConstraint,CheckConstraint,Index,func,text
from app.database import Base
from app.models.okf_graph import J

class ReferenceBatch(Base):
    __table__=Table('okf_reference_batches',Base.metadata,
        Column('id',Uuid,primary_key=True,default=uuid.uuid4),
        Column('source_build_id',Uuid,ForeignKey('okf_graph_builds.id',ondelete='CASCADE'),nullable=False),
        Column('fingerprint',String(64),nullable=False),Column('catalog_hash',String(64),nullable=False),
        Column('detector_version',String(32),nullable=False),Column('builder_version',String(32),nullable=False),
        Column('status',String(16),nullable=False),Column('expected_edges',Integer,nullable=False),Column('expected_issues',Integer,nullable=False),
        Column('created_at',DateTime(timezone=True),server_default=func.now(),nullable=False),
        UniqueConstraint('source_build_id','fingerprint',name='uq_okf_reference_fingerprint'),
        UniqueConstraint('id','source_build_id',name='uq_okf_reference_batch_scope'),
        CheckConstraint("status IN ('staging','published','retired')",name='ck_okf_reference_batch_status'),
        CheckConstraint('expected_edges >= 0 AND expected_issues >= 0',name='ck_okf_reference_counts'),
        Index('uq_okf_reference_published','source_build_id',unique=True,postgresql_where=text("status='published'"),sqlite_where=text("status='published'")))

class ReferenceEdge(Base):
    __table__=Table('okf_references',Base.metadata,
        Column('id',Uuid,primary_key=True),Column('batch_id',Uuid,nullable=False),
        Column('source_build_id',Uuid,nullable=False),Column('target_build_id',Uuid,nullable=False),
        Column('source_version_id',Uuid,nullable=False),Column('target_version_id',Uuid,nullable=False),
        Column('source_id',Uuid,nullable=False),Column('target_id',Uuid,nullable=False),
        Column('source_evidence_id',Uuid,nullable=False),Column('target_evidence_id',Uuid,nullable=False),
        Column('reference_chunk_id',Uuid,nullable=False),Column('span_start',Integer,nullable=False),Column('span_end',Integer,nullable=False),
        Column('quote_hash',String(64),nullable=False),Column('resolution_method',String(40),nullable=False),
        Column('relationship_type',String(20),nullable=False),Column('evidence',J,nullable=False),
        ForeignKeyConstraint(['batch_id','source_build_id'],['okf_reference_batches.id','okf_reference_batches.source_build_id'],ondelete='CASCADE'),
        ForeignKeyConstraint(['source_evidence_id','source_id','source_build_id','source_version_id'],['okf_concept_sources.id','okf_concept_sources.concept_id','okf_concept_sources.build_id','okf_concept_sources.document_version_id'],ondelete='CASCADE'),
        ForeignKeyConstraint(['target_evidence_id','target_id','target_build_id','target_version_id'],['okf_concept_sources.id','okf_concept_sources.concept_id','okf_concept_sources.build_id','okf_concept_sources.document_version_id'],ondelete='CASCADE'),
        ForeignKeyConstraint(['source_version_id','reference_chunk_id'],['document_chunks.document_version_id','document_chunks.id'],ondelete='CASCADE'),
        UniqueConstraint('batch_id','source_id','target_id',name='uq_okf_reference_pair'),
        CheckConstraint("relationship_type='REFERENCES'",name='ck_okf_reference_type'),
        CheckConstraint('source_id <> target_id',name='ck_okf_reference_self'),
        CheckConstraint('span_start >= 0 AND span_end > span_start',name='ck_okf_reference_span'),
        Index('ix_okf_references_out','source_build_id','source_id'),Index('ix_okf_references_in','target_build_id','target_id'))

class ReferenceIssue(Base):
    __table__=Table('okf_reference_issues',Base.metadata,
        Column('id',Uuid,primary_key=True),Column('batch_id',Uuid,ForeignKey('okf_reference_batches.id',ondelete='CASCADE'),nullable=False),
        Column('span_start',Integer,nullable=False),Column('span_end',Integer,nullable=False),
        Column('status',String(24),nullable=False),Column('reason',String(64),nullable=False),Column('reference',J,nullable=False),
        UniqueConstraint('batch_id','span_start','span_end',name='uq_okf_reference_issue'),
        CheckConstraint('span_start >= 0 AND span_end > span_start',name='ck_okf_reference_issue_span'))
