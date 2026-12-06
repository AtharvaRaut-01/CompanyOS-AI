"""Best-effort bounded local writer; never shares a chat transaction."""
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from datetime import UTC, datetime, timedelta
from sqlalchemy import delete, select
from app.config import get_settings
from app.database import SessionLocal
from app.models.performance import ChatPerformanceMetric

_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='metrics')
_capacity = BoundedSemaphore(64)


def persist(payload, factory=None):
    try:
        factory = factory or SessionLocal
        if factory is None:
            return
        with factory() as session:
            session.add(ChatPerformanceMetric(**payload))
            session.commit()
    except Exception:
        pass  # Never log SQL parameters or exception details.


def submit(payload):
    if not get_settings().METRICS_PERSISTENCE_ENABLED or not _capacity.acquire(blocking=False):
        return
    def work():
        try:
            persist(payload)
        finally:
            _capacity.release()
    try:
        _writer.submit(work)
    except Exception:
        _capacity.release()


def prune(factory=None):
    """Delete at most 1000 expired rows per invocation; schedule out of request path."""
    factory = factory or SessionLocal
    if factory is None:
        raise RuntimeError('Database not configured')
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().METRICS_RETENTION_DAYS)
    with factory() as session:
        ids = select(ChatPerformanceMetric.id).where(ChatPerformanceMetric.created_at < cutoff).order_by(ChatPerformanceMetric.created_at).limit(1000)
        result = session.execute(delete(ChatPerformanceMetric).where(ChatPerformanceMetric.id.in_(ids)))
        session.commit()
        return result.rowcount


if __name__ == '__main__':
    print(prune())
