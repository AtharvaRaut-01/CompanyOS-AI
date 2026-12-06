"""Validate and import synthetic benchmark summaries without plans or raw samples."""
import hashlib
import json
import math
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models.benchmark import RetrievalBenchmarkRun as Run, RetrievalBenchmarkObservation as Observation

SIZES = (1000, 10000, 100000)
ROLES = ('employee', 'hr', 'admin')
BASELINE_METHOD = 'Production retrieval service including deterministic local query embedding and ORM materialization.'


def _integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError('Invalid benchmark integer field.')
    return value


def _latency(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError('Invalid benchmark latency.')
    return float(value)


def validate(payload):
    if not isinstance(payload, dict) or payload.get('format_version') != 1:
        raise ValueError('Unsupported benchmark format.')
    try:
        timestamp = datetime.fromisoformat(payload['timestamp_utc'])
        if timestamp.tzinfo is None:
            raise ValueError()
        warmup, iterations = _integer(payload['warmup']), _integer(payload['iterations'], 1)
        hardware = payload['hardware']
        if not isinstance(hardware, dict) or not isinstance(hardware.get('machine'), str) or not isinstance(hardware.get('platform'), str):
            raise ValueError()
        _integer(hardware['logical_cpus'], 1)
        scope, cache = payload['latency_scope'], payload['cache']
        if not isinstance(scope, str) or not scope or not isinstance(cache, str) or not cache:
            raise ValueError()
        corpora = payload['corpora']
        if not isinstance(corpora, list) or {c['chunks'] for c in corpora} != set(SIZES) or len(corpora) != len(SIZES):
            raise ValueError()
        observations = []
        for corpus in corpora:
            size = _integer(corpus['chunks'], 1)
            if not isinstance(corpus.get('pgvector'), str) or not corpus['pgvector']:
                raise ValueError()
            settings = corpus['database_settings']
            if not isinstance(settings, dict) or not all(isinstance(settings.get(k), str) for k in ('server_version','shared_buffers','work_mem','effective_cache_size','max_parallel_workers_per_gather')):
                raise ValueError()
            roles = corpus['roles']
            if not isinstance(roles, dict) or set(roles) != set(ROLES):
                raise ValueError()
            for role in ROLES:
                result = roles[role]
                counts, samples = result['result_counts'], result['samples_ms']
                if not isinstance(counts, list) or not isinstance(samples, list) or len(counts) != iterations or len(samples) != iterations:
                    raise ValueError()
                if any(type(x) is not int or x < 0 or x > 100 for x in counts) or any(type(x) not in (float,int) or not math.isfinite(x) or x < 0 for x in samples):
                    raise ValueError()
                observations.append(dict(corpus_size=size, role=role, warmup=warmup, iterations=iterations,
                    mean_ms=_latency(result['mean_ms']), p50_ms=_latency(result['p50_ms']), p95_ms=_latency(result['p95_ms'])))
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise ValueError('Malformed or incomplete benchmark artifact.') from error
    return timestamp, hardware, dict(cache=cache, latency_scope=scope,
        pgvector={str(c['chunks']): c['pgvector'] for c in corpora},
        database_settings={str(c['chunks']): c['database_settings'] for c in corpora}), observations


def import_payload(session, payload, *, strategy='exact_vector', metadata=None):
    timestamp, hardware, method, observations = validate(payload)
    if not isinstance(strategy, str) or not strategy or len(strategy) > 80:
        raise ValueError('Invalid strategy.')
    metadata = metadata or {}
    allowed = {'embedding_model','dimensions','top_k','workload','authorization_policy','dataset'}
    if not isinstance(metadata, dict) or set(metadata) - allowed:
        raise ValueError('Unsupported compatibility metadata.')
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    existing = session.scalar(select(Run).where(Run.fingerprint == fingerprint))
    if existing:
        return existing, False
    run = Run(fingerprint=fingerprint, strategy=strategy, artifact_version=1, timestamp=timestamp,
              hardware=hardware, methodology=method, **metadata)
    run.observations = [Observation(**entry) for entry in observations]
    try:
        with session.begin_nested():
            session.add(run)
            session.flush()
    except IntegrityError:
        existing = session.scalar(select(Run).where(Run.fingerprint == fingerprint))
        if existing:
            return existing, False
        raise
    return run, True
