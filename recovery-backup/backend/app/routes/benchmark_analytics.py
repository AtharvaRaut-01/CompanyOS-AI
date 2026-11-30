"""Admin-only read access to synthetic retrieval benchmark summaries."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from app.database import get_db
from app.dependencies.auth import require_roles
from app.models import User
from app.models.benchmark import RetrievalBenchmarkRun as Run

router = APIRouter(prefix='/api/admin/analytics/benchmarks', tags=['administration'])


def _summary(run):
    return dict(id=run.id, strategy=run.strategy, artifact_version=run.artifact_version,
        timestamp=run.timestamp, fingerprint=run.fingerprint,
        corpus_sizes=sorted({item.corpus_size for item in run.observations}))


def _details(run):
    return {**_summary(run), 'hardware': run.hardware, 'methodology': run.methodology,
        'embedding_model': run.embedding_model, 'dimensions': run.dimensions, 'top_k': run.top_k,
        'workload': run.workload, 'authorization_policy': run.authorization_policy,
        'dataset': run.dataset,
        'observations': [dict(corpus_size=o.corpus_size, role=o.role, warmup=o.warmup,
            iterations=o.iterations, mean_ms=o.mean_ms, p50_ms=o.p50_ms, p95_ms=o.p95_ms)
            for o in sorted(run.observations, key=lambda o: (o.corpus_size, o.role))]}


def _load(session, run_id):
    try:
        run = session.scalar(select(Run).options(selectinload(Run.observations)).where(Run.id == run_id))
    except SQLAlchemyError:
        raise HTTPException(503, 'Benchmark data is unavailable.') from None
    if run is None:
        raise HTTPException(404, 'Benchmark run not found.')
    return run


@router.get('')
def list_runs(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
              _admin: User = Depends(require_roles('admin')), session: Session = Depends(get_db)):
    try:
        total = session.scalar(select(func.count(Run.id))) or 0
        rows = session.scalars(select(Run).options(selectinload(Run.observations)).order_by(Run.timestamp.desc(), Run.id).limit(limit).offset(offset)).all()
    except SQLAlchemyError:
        raise HTTPException(503, 'Benchmark data is unavailable.') from None
    return dict(items=[_summary(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get('/compare')
def compare(baseline_id: UUID, comparison_id: UUID,
            role: str | None = Query(None, pattern='^(employee|hr|admin)$'),
            corpus_size: int | None = Query(None),
            _admin: User = Depends(require_roles('admin')), session: Session = Depends(get_db)):
    if corpus_size is not None and corpus_size not in (1000, 10000, 100000):
        raise HTTPException(422, 'Unsupported corpus size.')
    baseline, candidate = _load(session, baseline_id), _load(session, comparison_id)
    fields = ('embedding_model','dimensions','top_k','workload','authorization_policy','dataset')
    gaps = [name for name in fields if getattr(baseline, name) is None or getattr(candidate, name) is None]
    mismatches = [name for name in fields if name not in gaps and getattr(baseline, name) != getattr(candidate, name)]
    for name in ('hardware','methodology'):
        if getattr(baseline, name) != getattr(candidate, name):
            mismatches.append(name)
    old = {(o.corpus_size, o.role): o for o in baseline.observations}
    new = {(o.corpus_size, o.role): o for o in candidate.observations}
    rows = []
    for key in sorted(old.keys() & new.keys()):
        if (role is not None and key[1] != role) or (corpus_size is not None and key[0] != corpus_size):
            continue
        a, b = old[key], new[key]
        if (a.warmup, a.iterations) != (b.warmup, b.iterations):
            if 'warmup_iterations' not in mismatches:
                mismatches.append('warmup_iterations')
        metrics = {}
        for name in ('mean_ms','p50_ms','p95_ms'):
            before, after = getattr(a, name), getattr(b, name)
            metrics[name] = dict(baseline=before, comparison=after,
                improvement_percent=(before-after)/before*100 if before > 0 and not gaps and not mismatches else None)
        rows.append(dict(corpus_size=key[0], role=key[1], metrics=metrics))
    status = 'incompatible' if mismatches else 'unverified' if gaps else 'compatible'
    if status != 'compatible':
        for row in rows:
            for value in row['metrics'].values():
                value['improvement_percent'] = None
    return dict(status=status, missing_metadata=gaps, mismatched_metadata=mismatches, observations=rows)


@router.get('/{run_id}')
def get_run(run_id: UUID, _admin: User = Depends(require_roles('admin')),
            session: Session = Depends(get_db)):
    return _details(_load(session, run_id))
