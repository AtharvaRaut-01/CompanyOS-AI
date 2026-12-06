import uuid
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, JSON, String, Uuid, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


class RetrievalBenchmarkRun(Base):
    __tablename__ = 'retrieval_benchmark_runs'
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    fingerprint = Column(String(64), nullable=False, unique=True)
    strategy = Column(String(80), nullable=False)
    artifact_version = Column(Integer, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    hardware = Column(JSON, nullable=False)
    methodology = Column(JSON, nullable=False)
    embedding_model = Column(String(128), nullable=True)
    dimensions = Column(Integer, nullable=True)
    top_k = Column(Integer, nullable=True)
    workload = Column(String(128), nullable=True)
    authorization_policy = Column(String(128), nullable=True)
    dataset = Column(JSON, nullable=True)
    observations = relationship('RetrievalBenchmarkObservation', back_populates='run', cascade='all, delete-orphan')


class RetrievalBenchmarkObservation(Base):
    __tablename__ = 'retrieval_benchmark_observations'
    __table_args__ = (UniqueConstraint('run_id', 'corpus_size', 'role'),)
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey('retrieval_benchmark_runs.id', ondelete='CASCADE'), nullable=False, index=True)
    corpus_size = Column(Integer, nullable=False)
    role = Column(String(16), nullable=False)
    warmup = Column(Integer, nullable=False)
    iterations = Column(Integer, nullable=False)
    mean_ms = Column(Float, nullable=False)
    p50_ms = Column(Float, nullable=False)
    p95_ms = Column(Float, nullable=False)
    run = relationship('RetrievalBenchmarkRun', back_populates='observations')
