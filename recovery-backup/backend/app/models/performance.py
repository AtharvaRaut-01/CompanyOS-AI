import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, DateTime, Integer, JSON, String, Uuid
from app.database import Base


class ChatPerformanceMetric(Base):
    __tablename__ = 'chat_performance_metrics'
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True)
    mode = Column(String(16), nullable=False)
    status_code = Column(Integer, nullable=False)
    outcome = Column(String(16), nullable=False)
    model = Column(String(128), nullable=True)
    retrieved_chunks = Column(Integer, nullable=True)
    supplied_chunks = Column(Integer, nullable=True)
    retrieval_config = Column(JSON, nullable=True)
    stages = Column(JSON, nullable=False)
