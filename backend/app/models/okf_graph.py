"""Derived graph storage. No ingestion hooks, endpoints or retrieval strategy."""
import uuid
from sqlalchemy import (Table, Column, Uuid, String, Integer, Text, DateTime,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index, JSON, text, func)
from sqlalchemy.dialects.postgresql import JSONB
from app.database import Base

J = JSON().with_variant(JSONB(), 'postgresql')


class GraphBuild(Base):
    __table__ = Table('okf_graph_builds', Base.metadata,
        Column('id', Uuid, primary_key=True, default=uuid.uuid4),
        Column('document_version_id', Uuid, ForeignKey('document_versions.id', ondelete='CASCADE'), nullable=False),
        Column('fingerprint', String(64), nullable=False),
        Column('source_hash', String(64), nullable=False),
        Column('visibility', String(20), nullable=False),
        Column('extractor_version', String(32), nullable=False),
        Column('builder_version', String(32), nullable=False),
        Column('status', String(16), nullable=False),
        Column('expected_nodes', Integer, nullable=False),
        Column('expected_edges', Integer, nullable=False),
        Column('failure_code', String(40)),
        Column('created_at', DateTime(timezone=True), server_default=func.now(), nullable=False),
        UniqueConstraint('document_version_id', 'fingerprint', name='uq_okf_build_fingerprint'),
        UniqueConstraint('id', 'document_version_id', name='uq_okf_build_scope'),
        CheckConstraint("status IN ('staging','published','retired','failed')", name='ck_okf_build_status'),
        CheckConstraint('expected_nodes >= 0 AND expected_edges >= 0', name='ck_okf_build_counts'),
        CheckConstraint("visibility IN ('COMPANY','HR_ONLY','PRIVATE')", name='ck_okf_build_visibility'),
        Index('uq_okf_published_version', 'document_version_id', unique=True,
              postgresql_where=text("status = 'published'"), sqlite_where=text("status = 'published'")))


class GraphConcept(Base):
    __table__ = Table('okf_concepts', Base.metadata,
        Column('id', Uuid, primary_key=True),
        Column('build_id', Uuid, nullable=False), Column('document_version_id', Uuid, nullable=False),
        Column('concept_key', String(73), nullable=False), Column('title', Text, nullable=False),
        Column('concept_type', String(40), nullable=False),
        ForeignKeyConstraint(['build_id','document_version_id'], ['okf_graph_builds.id','okf_graph_builds.document_version_id'], ondelete='CASCADE'),
        UniqueConstraint('build_id','concept_key', name='uq_okf_concept_key'),
        UniqueConstraint('id','build_id','document_version_id', name='uq_okf_concept_scope'),
        Index('ix_okf_concepts_version','document_version_id'))


class GraphSource(Base):
    __table__ = Table('okf_concept_sources', Base.metadata,
        Column('id', Uuid, primary_key=True), Column('concept_id', Uuid, nullable=False),
        Column('build_id', Uuid, nullable=False), Column('document_version_id', Uuid, nullable=False),
        Column('chunk_id', Uuid, nullable=False), Column('span_start', Integer, nullable=False),
        Column('span_end', Integer, nullable=False), Column('quote_hash', String(64), nullable=False),
        Column('location', J, nullable=False),
        ForeignKeyConstraint(['concept_id','build_id','document_version_id'], ['okf_concepts.id','okf_concepts.build_id','okf_concepts.document_version_id'], ondelete='CASCADE'),
        ForeignKeyConstraint(['document_version_id','chunk_id'], ['document_chunks.document_version_id','document_chunks.id'], ondelete='CASCADE'),
        UniqueConstraint('id','concept_id','build_id','document_version_id', name='uq_okf_source_scope'),
        UniqueConstraint('concept_id','chunk_id','span_start','span_end', name='uq_okf_source_mention'),
        CheckConstraint('span_start >= 0 AND span_end > span_start', name='ck_okf_source_span'),
        Index('ix_okf_sources_chunk','chunk_id'))


class GraphEdge(Base):
    __table__ = Table('okf_edges', Base.metadata,
        Column('id', Uuid, primary_key=True), Column('build_id', Uuid, nullable=False),
        Column('document_version_id', Uuid, nullable=False),
        Column('source_id', Uuid, nullable=False), Column('target_id', Uuid, nullable=False),
        Column('relationship_type', String(32), nullable=False), Column('method', String(20), nullable=False),
        Column('status', String(20), nullable=False), Column('builder_version', String(32), nullable=False),
        Column('source_evidence_id', Uuid, nullable=False), Column('target_evidence_id', Uuid, nullable=False),
        Column('evidence', J, nullable=False),
        ForeignKeyConstraint(['source_evidence_id','source_id','build_id','document_version_id'], ['okf_concept_sources.id','okf_concept_sources.concept_id','okf_concept_sources.build_id','okf_concept_sources.document_version_id'], ondelete='CASCADE'),
        ForeignKeyConstraint(['target_evidence_id','target_id','build_id','document_version_id'], ['okf_concept_sources.id','okf_concept_sources.concept_id','okf_concept_sources.build_id','okf_concept_sources.document_version_id'], ondelete='CASCADE'),
        UniqueConstraint('build_id','source_id','target_id','relationship_type', name='uq_okf_edge'),
        CheckConstraint('source_id <> target_id', name='ck_okf_edge_no_self_loop'),
        CheckConstraint("method IN ('structural','explicit','semantic')", name='ck_okf_edge_method'),
        CheckConstraint("status IN ('candidate','accepted','rejected')", name='ck_okf_edge_status'),
        CheckConstraint("length(relationship_type) > 0", name='ck_okf_edge_type'),
        Index('ix_okf_edges_outgoing','build_id','source_id','relationship_type'),
        Index('ix_okf_edges_incoming','build_id','target_id','relationship_type'))
