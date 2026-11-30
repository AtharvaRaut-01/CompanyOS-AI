"""Privacy-safe request timing for chat routes."""
import logging
import time
import uuid
import os
import re
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger("companyos.performance")
request_id_var: ContextVar[str | None] = ContextVar("performance_request_id", default=None)
mode_var: ContextVar[str] = ContextVar("performance_mode", default="unknown")


@dataclass
class ChatMetrics:
    mode: str = "unknown"
    retrieved_chunks: int | None = None
    supplied_chunks: int | None = None
    stages: list = field(default_factory=list)
    model: str | None = None
    retrieval_config: dict | None = None
    persist: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# A fresh object per request also carries updates out of FastAPI's worker thread.
metrics_var: ContextVar[ChatMetrics | None] = ContextVar("chat_metrics", default=None)


def set_chat_mode(mode: str) -> None:
    mode_var.set(mode)
    metrics = metrics_var.get()
    if metrics is not None:
        metrics.mode = mode


def record_retrieved_count(count: int) -> None:
    metrics = metrics_var.get()
    if metrics is not None:
        metrics.retrieved_chunks = count


def record_supplied_count(count: int) -> None:
    metrics = metrics_var.get()
    if metrics is not None:
        metrics.supplied_chunks = count


@contextmanager
def stage(operation, mode=None, *, token_usage=None):
    if request_id_var.get() is None:
        yield
        return
    started = time.perf_counter_ns()
    status = 200
    try:
        yield
    except BaseException as error:
        status = getattr(error, "status_code", 500)
        raise
    finally:
        record_stage(operation, started, mode=mode or mode_var.get(), status_code=status,
                     token_usage=dict(token_usage) if token_usage is not None else None)


def record_stage(operation: str, started_ns: int, *, mode: str, status_code: int = 200,
                 retrieved_chunks: int | None = None, supplied_chunks: int | None = None,
                 token_usage: dict | None = None) -> None:
    metrics = metrics_var.get()
    duration = (time.perf_counter_ns()-started_ns)/1_000_000
    if metrics is not None and metrics.persist and len(metrics.stages) < 256:
        metrics.stages.append(dict(operation=operation, duration_ms=duration,
                                  status_code=status_code, token_usage=token_usage))
    if os.getenv("COMPANYOS_PERFORMANCE_LOGGING", "true").lower() not in {"1", "true", "yes", "on"}:
        return
    if metrics is not None:
        mode = metrics.mode if mode == "unknown" else mode
        retrieved_chunks = metrics.retrieved_chunks if retrieved_chunks is None else retrieved_chunks
        supplied_chunks = metrics.supplied_chunks if supplied_chunks is None else supplied_chunks
    try:
        logger.info("chat_stage_performance", extra={"event":"chat_stage_performance",
            "request_id":request_id_var.get(),"mode":mode,"operation":operation,
            "duration_ms":duration,
            "status_code":status_code,"retrieved_chunks":retrieved_chunks,
            "supplied_chunks":supplied_chunks,"token_usage":token_usage})
    except Exception:
        # A broken telemetry sink must not replace application results/errors.
        pass


class ChatPerformanceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path != "/api/chat" or request.method != "POST":
            return await call_next(request)
        request_id = request.headers.get("x-request-id")
        if not request_id or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request_id) is None:
            request_id = uuid.uuid4().hex
        token = request_id_var.set(request_id)
        from app.config import get_settings
        metrics = ChatMetrics(persist=get_settings().METRICS_PERSISTENCE_ENABLED)
        metrics_token = metrics_var.set(metrics)
        mode_token = mode_var.set("unknown")
        started = time.perf_counter_ns()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            try:
                record_stage("http_total", started, mode="unknown", status_code=status_code)
                if metrics.persist:
                    try:
                        from app.services.performance_storage import submit
                        submit(dict(created_at=metrics.created_at, mode=metrics.mode,
                            status_code=status_code, outcome='success' if status_code < 400 else 'error',
                            model=metrics.model, retrieved_chunks=metrics.retrieved_chunks,
                            supplied_chunks=metrics.supplied_chunks,
                            retrieval_config=metrics.retrieval_config, stages=metrics.stages))
                    except Exception:
                        pass
            finally:
                request_id_var.reset(token)
                metrics_var.reset(metrics_token)
                mode_var.reset(mode_token)
