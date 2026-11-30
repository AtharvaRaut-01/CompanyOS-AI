"""Read-only, bounded analytics over privacy-safe operational metrics."""
import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import require_roles
from app.models import User
from app.models.performance import ChatPerformanceMetric as Metric
from app.schemas.analytics import (Overview, Latency, Tokens, Retrieval,
                                   NumericStats, RetrievalConfig)

router = APIRouter(prefix='/api/admin/analytics', tags=['administration'])
MAX_ROWS = 10000
STAGES = frozenset(('http_total', 'authentication', 'authorization', 'history_preparation',
    'query_embedding', 'vector_retrieval', 'prompt_construction', 'llm_generation',
    'citation_validation', 'authorization_revalidation', 'database_persistence'))


def stats(values):
    values = sorted(v for v in values if type(v) in (int, float) and math.isfinite(v) and v >= 0)
    if not values:
        return NumericStats()
    return NumericStats(observed=len(values), total=sum(values), average=sum(values)/len(values),
                        p50=values[math.ceil(.50*len(values))-1],
                        p95=values[math.ceil(.95*len(values))-1])


def load_metrics(start: datetime | None = None, end: datetime | None = None,
                 mode: Literal['general', 'grounded'] | None = None,
                 _admin: User = Depends(require_roles('admin')),
                 session: Session = Depends(get_db)):
    end = end or datetime.now(UTC)
    start = start or end - timedelta(days=7)
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, 'Time bounds must include a timezone.')
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    if start >= end or end-start > timedelta(days=31):
        raise HTTPException(422, 'Require start < end and a range of at most 31 days.')
    envelope = dict(start=start, end=end, mode=mode, availability='available', requests=0)
    if not get_settings().METRICS_PERSISTENCE_ENABLED:
        return {**envelope, 'availability': 'disabled'}, []
    # Range predicate/order use the created_at index; never load identifiers.
    query = select(Metric.created_at, Metric.mode, Metric.status_code, Metric.stages,
                   Metric.retrieved_chunks, Metric.supplied_chunks, Metric.retrieval_config).where(
                       Metric.created_at >= start, Metric.created_at < end)
    if mode is not None:
        query = query.where(Metric.mode == mode)
    try:
        if session.get_bind().dialect.name == 'postgresql':
            session.execute(text("SELECT set_config('statement_timeout', '2000', true)"))
        rows = session.execute(query.order_by(Metric.created_at).limit(MAX_ROWS+1)).all()
    except SQLAlchemyError:
        session.rollback()
        return {**envelope, 'availability': 'unavailable'}, []
    if len(rows) > MAX_ROWS:
        raise HTTPException(422, 'Range exceeds 10000 metrics; choose a narrower time range.')
    if sum(len(r.stages) if isinstance(r.stages, list) else 0 for r in rows) > 256000:
        raise HTTPException(422, 'Too many stage measurements; choose a narrower time range.')
    return {**envelope, 'requests': len(rows)}, rows


def stages(row):
    return [s for s in (row.stages if isinstance(row.stages, list) else [])
            if isinstance(s, dict) and s.get('operation') in STAGES]


def request_latency(row):
    return next((s.get('duration_ms') for s in stages(row) if s['operation'] == 'http_total'), None)


@router.get('/overview', response_model=Overview)
def overview(data=Depends(load_metrics)):
    envelope, rows = data
    successes = sum(200 <= row.status_code < 400 for row in rows)
    client_errors = sum(400 <= row.status_code < 500 for row in rows)
    server_errors = sum(row.status_code >= 500 for row in rows)
    return Overview(**envelope, successes=successes, failures=len(rows)-successes,
        client_errors=client_errors, server_errors=server_errors,
        success_rate=successes/len(rows) if rows else None,
        latency_ms=stats(request_latency(row) for row in rows))


@router.get('/latency', response_model=Latency)
def latency(data=Depends(load_metrics)):
    envelope, rows = data
    daily, operations = defaultdict(list), defaultdict(list)
    request_counts = defaultdict(int)
    for row in rows:
        timestamp = row.created_at
        day = timestamp.astimezone(UTC).date() if timestamp.tzinfo else timestamp.date()
        daily[day.isoformat()].append(request_latency(row))
        seen = set()
        for item in stages(row):
            operations[item['operation']].append(item.get('duration_ms'))
            seen.add(item['operation'])
        for operation in seen:
            request_counts[operation] += 1
    return Latency(**envelope,
        daily=[dict(date=day, latency_ms=stats(values)) for day, values in sorted(daily.items())],
        stages=[dict(stage=name, requests=request_counts[name], latency_ms=stats(values)) for name, values in sorted(operations.items())])


@router.get('/tokens', response_model=Tokens)
def tokens(data=Depends(load_metrics)):
    envelope, rows = data
    invocations = [s for row in rows for s in stages(row) if s['operation'] == 'llm_generation']
    fields = ('input_tokens', 'output_tokens', 'total_tokens', 'cached_tokens', 'reasoning_tokens')
    values = {field: stats((s.get('token_usage') or {}).get(field)
                           for s in invocations if isinstance(s.get('token_usage'), dict)) for field in fields}
    return Tokens(**envelope, generation_invocations=len(invocations), **values)


@router.get('/retrieval', response_model=Retrieval)
def retrieval(data=Depends(load_metrics)):
    envelope, rows = data
    groups = {}
    not_attempted = 0
    for row in rows:
        if row.mode != 'grounded':
            continue
        raw = row.retrieval_config if isinstance(row.retrieval_config, dict) else {}
        if not raw and row.retrieved_chunks is None and not any(
            s['operation'] in ('query_embedding', 'vector_retrieval') for s in stages(row)
        ):
            not_attempted += 1
            continue
        config = RetrievalConfig(**{key: raw.get(key) for key in RetrievalConfig.model_fields})
        key = config.model_dump_json()
        if key not in groups:
            if len(groups) >= 100:
                raise HTTPException(422, 'Too many configurations; choose a narrower time range.')
            groups[key] = (config, [])
        groups[key][1].append(row)
    return Retrieval(**envelope, not_attempted_requests=not_attempted, groups=[dict(configuration=config, requests=len(items),
        retrieved_chunks=stats(r.retrieved_chunks for r in items),
        supplied_chunks=stats(r.supplied_chunks for r in items)) for config, items in groups.values()])
