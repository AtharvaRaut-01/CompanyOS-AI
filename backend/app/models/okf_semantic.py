"""Non-factual semantic hints, separate from structural/explicit relationships."""
import uuid
from pgvector.sqlalchemy import Vector
from sqlalchemy import Table,Column,Uuid,String,Integer,Float,Boolean,DateTime,ForeignKey,ForeignKeyConstraint,UniqueConstraint,CheckConstraint,Index,JSON,func,text
from app.database import Base
from app.models.okf_graph import J

class SemanticRun(Base):
    __table__=Table('okf_semantic_runs',Base.metadata,
        Column('id',Uuid,primary_key=True),Column('scope_key',String(64),nullable=False),Column('fingerprint',String(64),nullable=False,unique=True),
        Column('status',String(16),nullable=False),Column('method',String(20),nullable=False),Column('algorithm_version',String(32),nullable=False),
        Column('embedding_config',J,nullable=False),Column('search_config',J,nullable=False),Column('unavailable',J,nullable=False),
        Column('expected_vectors',Integer,nullable=False),Column('expected_dependencies',Integer,nullable=False),Column('expected_candidates',Integer,nullable=False),
        Column('created_at',DateTime(timezone=True),server_default=func.now(),nullable=False),
        CheckConstraint("status IN ('staging','published','retired')",name='ck_okf_semantic_status'),
        CheckConstraint('expected_vectors >= 0 AND expected_vectors <= 1024 AND expected_dependencies >= 0 AND expected_candidates >= 0',name='ck_okf_semantic_counts'),
        Index('uq_okf_semantic_scope','scope_key',unique=True,postgresql_where=text("status='published'"),sqlite_where=text("status='published'")))

class SemanticVector(Base):
    __table__=Table('okf_semantic_vectors',Base.metadata,
        Column('id',Uuid,primary_key=True),Column('run_id',Uuid,ForeignKey('okf_semantic_runs.id',ondelete='CASCADE'),nullable=False),
        Column('concept_id',Uuid,nullable=False),Column('concept_key',String(73),nullable=False),Column('build_id',Uuid,nullable=False),Column('version_id',Uuid,nullable=False),
        Column('evidence_id',Uuid,nullable=False),Column('fingerprint',String(64),nullable=False),Column('embedding',Vector(768).with_variant(JSON(),'sqlite'),nullable=False),
        Column('dependencies',J,nullable=False),Column('skipped',J,nullable=False),
        ForeignKeyConstraint(['evidence_id','concept_id','build_id','version_id'],['okf_concept_sources.id','okf_concept_sources.concept_id','okf_concept_sources.build_id','okf_concept_sources.document_version_id'],ondelete='CASCADE'),
        UniqueConstraint('run_id','concept_key',name='uq_okf_semantic_concept'),UniqueConstraint('id','run_id',name='uq_okf_semantic_vector_scope'),
        UniqueConstraint('id','version_id',name='uq_okf_semantic_vector_version'))

class SemanticDependency(Base):
    __table__=Table('okf_semantic_dependencies',Base.metadata,
        Column('id',Uuid,primary_key=True),Column('vector_id',Uuid,nullable=False),
        Column('version_id',Uuid,nullable=False),Column('chunk_id',Uuid,nullable=False),Column('vector_hash',String(64),nullable=False),Column('input_hash',String(64),nullable=False),
        Column('span_start',Integer,nullable=False),Column('span_end',Integer,nullable=False),Column('weight',Float,nullable=False),
        ForeignKeyConstraint(['version_id','chunk_id'],['document_chunks.document_version_id','document_chunks.id'],ondelete='CASCADE'),
        ForeignKeyConstraint(['vector_id','version_id'],['okf_semantic_vectors.id','okf_semantic_vectors.version_id'],ondelete='CASCADE'),
        UniqueConstraint('vector_id','chunk_id',name='uq_okf_semantic_dependency'),CheckConstraint('span_start >= 0 AND span_end > span_start AND weight > 0',name='ck_okf_semantic_dependency'),
        Index('ix_okf_semantic_dependency_chunk','chunk_id'))

class SemanticCandidate(Base):
    __table__=Table('okf_semantic_candidates',Base.metadata,
        Column('id',Uuid,primary_key=True),Column('run_id',Uuid,nullable=False),Column('source_id',Uuid,nullable=False),Column('target_id',Uuid,nullable=False),
        Column('score',Float,nullable=False),Column('selected_ab',Boolean,nullable=False),Column('selected_ba',Boolean,nullable=False),
        Column('relationship_type',String(32),nullable=False),Column('status',String(16),nullable=False),
        ForeignKeyConstraint(['source_id','run_id'],['okf_semantic_vectors.id','okf_semantic_vectors.run_id'],ondelete='CASCADE'),
        ForeignKeyConstraint(['target_id','run_id'],['okf_semantic_vectors.id','okf_semantic_vectors.run_id'],ondelete='CASCADE'),
        UniqueConstraint('run_id','source_id','target_id',name='uq_okf_semantic_pair'),
        CheckConstraint('source_id < target_id',name='ck_okf_semantic_canonical_pair'),
        CheckConstraint('score >= -1 AND score <= 1',name='ck_okf_semantic_score'),
        CheckConstraint('selected_ab OR selected_ba',name='ck_okf_semantic_selection'),
        CheckConstraint("relationship_type='SEMANTICALLY_RELATED' AND status='candidate'",name='ck_okf_semantic_hint_only'),
        Index('ix_okf_semantic_candidate_target','run_id','target_id'))
