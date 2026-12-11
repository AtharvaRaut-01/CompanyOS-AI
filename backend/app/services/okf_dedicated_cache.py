"""Dedicated experiment namespace and durable, explicitly authorized dispatch.

Reuses EmbeddingCache; never opens an historical cache for writing. No client is
created on import. Ambiguous in-flight expenditure fails closed on recovery.
"""
from collections import Counter
from dataclasses import dataclass
import math
from pathlib import Path
import sqlite3
import time
from email.utils import parsedate_to_datetime

from app.services.benchmark_embedding_cache import EmbeddingCache, canonical
from app.services.okf_concepts import ConceptError, text_digest
from app.services.okf_references import digest
from app.services.okf_semantic import float32
from app.services.okf_dedicated import cache_config

NAMESPACE = 'okf-dedicated-cache-v1'


class DedicatedCache:
    def __init__(self, path, *, read_only=False):
        self.path = Path(path)
        if self.path.is_symlink():
            raise ConceptError('dedicated_cache_must_not_alias_snapshot')
        exists = self.path.exists()
        if exists:
            with sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro', uri=True) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'dedicated_namespace' not in tables or db.execute('SELECT value FROM dedicated_namespace').fetchall() != [(NAMESPACE,)]:
                    raise ConceptError('refuse_historical_or_unknown_embedding_cache')
                if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ConceptError('dedicated_cache_integrity_failure')
        self.backend = EmbeddingCache(self.path, read_only=read_only)
        if not read_only and not exists:
            with self.backend.connect() as db:
                db.execute('CREATE TABLE dedicated_namespace(value TEXT NOT NULL)')
                db.execute('INSERT INTO dedicated_namespace VALUES (?)',(NAMESPACE,))
                db.execute('CREATE TABLE dedicated_jobs(key TEXT PRIMARY KEY, plan TEXT NOT NULL, started REAL NOT NULL, next_dispatch REAL NOT NULL)')
                db.execute('CREATE TABLE dedicated_attempts(job TEXT NOT NULL, input_key TEXT NOT NULL, ordinal INTEGER NOT NULL, state TEXT NOT NULL, code TEXT, tokens INTEGER, PRIMARY KEY(job,input_key,ordinal))')
                db.execute("CREATE UNIQUE INDEX one_dispatch ON dedicated_attempts((1)) WHERE state='reserved'")

    def get(self, config):
        rejected = self.backend.rejected
        value = self.backend.get(config)
        if self.backend.rejected != rejected:
            raise ConceptError('corrupt_dedicated_cache_entry')
        return value

    def put(self, config, vector):
        vector = list(float32(vector))
        existing = self.get(config)
        if existing is not None and existing != vector:
            raise ConceptError('immutable_dedicated_cache_entry')
        if existing is None:
            self.backend.put(config,vector)


def request_plan(prepared, spec, cache):
    configs = {digest(cache_config(p,spec)): (p,cache_config(p,spec)) for p in prepared}
    hits = [key for key,(_,cfg) in configs.items() if cache.get(cfg) is not None]
    missing = sorted(set(configs)-set(hits))
    count = len(missing)
    maximum = count + math.ceil(count/10)
    characters = sum(len(configs[key][0].text) for key in missing)
    byte_count = sum(len(configs[key][0].text.encode('utf-8')) for key in missing)
    value = dict(version='1.0.0', total_concepts=len(prepared), unique_inputs=len(configs), cache_hits=len(hits), missing_inputs=count, input_keys=sorted(configs), approved_missing_keys=missing, model=spec.model, model_epoch=spec.revision, dimensions=768, representation_version=spec.representation_version, prepared_characters=characters, prepared_utf8_bytes=byte_count, estimated_input_tokens_chars_div4=characters/4, exact_tokens_known=False, planned_successful_embeddings=count, maximum_attempts=maximum, maximum_attempts_per_input=4, serial=True, minimum_dispatch_spacing_seconds=1, sdk_transport_retries=0, timeout_seconds=30, continuous_dispatch_deadline_seconds=900, maximum_retry_delay_seconds=60, input_token_limit=8192, text_price_usd_per_million_tokens=.20, estimated_incremental_cost_usd=characters/4*.20/1_000_000, conservative_token_ceiling=maximum*8192, conservative_cost_usd=maximum*8192*.20/1_000_000, proposed_spending_ceiling_usd=math.ceil(maximum*8192*.20/1_000_000*100)/100, raw_float32_vector_bytes=count*768*4, expected_actual_token_usage='Unavailable before dispatch; record provider usage only when supplied, never make token-count probes.', synthetic_development_only=True, approval='PENDING', optional_variant=False)
    value['approval_fingerprint'] = digest(value)
    return value


@dataclass(frozen=True)
class DispatchFailure(Exception):
    code: str
    retriable: bool
    retry_after: float = 0


def retry_delay(raw, *, now=time.time):
    try:
        value=float(raw)
    except (ValueError,TypeError):
        try:value=parsedate_to_datetime(raw).timestamp()-now()
        except (ValueError,TypeError,OverflowError):return 0
    return max(0,value) if math.isfinite(value) else math.inf


def generate_missing(prepared, spec, cache, plan, *, authorization, transport, clock=time.monotonic, sleep=time.sleep):
    """One scoped job. Caller must pass explicit approval of this frozen plan hash.

    Transport is injected: no implicit client, environment loading or live probe.
    Same plan persists attempt accounting across restarts; elapsed time never resets.
    """
    body = {k:v for k,v in plan.items() if k != 'approval_fingerprint'}
    fingerprint = digest(body)
    if authorization != fingerprint or plan.get('approval_fingerprint') != fingerprint:
        raise ConceptError('fresh_embeddings_require_explicit_plan_approval')
    if cache.backend.read_only or transport is None:
        raise ConceptError('dedicated_generation_requires_writable_cache_and_transport')
    configs = {digest(cache_config(p,spec)): (p,cache_config(p,spec)) for p in prepared}
    if sorted(configs) != plan['input_keys'] or spec.revision != plan['model_epoch'] or len(prepared) != plan['total_concepts']:
        raise ConceptError('approved_dedicated_inputs_changed')
    if (plan['maximum_attempts'] != plan['missing_inputs']+math.ceil(plan['missing_inputs']/10) or plan['maximum_attempts_per_input'] != 4 or plan['minimum_dispatch_spacing_seconds'] != 1 or plan['continuous_dispatch_deadline_seconds'] != 900 or not plan['synthetic_development_only']):
        raise ConceptError('invalid_dedicated_dispatch_policy')
    with cache.backend.connect() as db:
        db.execute('INSERT OR IGNORE INTO dedicated_jobs VALUES (?,?,?,?)',(fingerprint,canonical(plan),clock(),clock()))
        job = db.execute('SELECT plan,started FROM dedicated_jobs WHERE key=?',(fingerprint,)).fetchone()
        if job[0] != canonical(plan) or clock() < job[1]:
            raise ConceptError('invalid_dedicated_job_recovery')
    deadline = job[1] + 900
    for key in sorted(configs):
        item, config = configs[key]
        if cache.get(config) is not None:
            with cache.backend.connect() as db:
                db.execute("UPDATE dedicated_attempts SET state='complete',code='recovered_verified_cache' WHERE job=? AND input_key=? AND state='reserved'",(fingerprint,key))
            continue
        if key not in plan['approved_missing_keys']:
            raise ConceptError('previous_cache_hit_missing_requires_new_approval')
        while True:
            with cache.backend.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute("SELECT 1 FROM dedicated_attempts WHERE state IN ('reserved','uncertain')").fetchone():
                    raise ConceptError('uncertain_or_concurrent_dedicated_dispatch')
                total = db.execute('SELECT count(*) FROM dedicated_attempts WHERE job=?',(fingerprint,)).fetchone()[0]
                per_input = db.execute('SELECT count(*) FROM dedicated_attempts WHERE job=? AND input_key=?',(fingerprint,key)).fetchone()[0]
                if total >= plan['maximum_attempts'] or per_input >= 4:
                    raise ConceptError('dedicated_attempt_budget_exhausted')
                previous = db.execute('SELECT state FROM dedicated_attempts WHERE job=? AND input_key=? ORDER BY ordinal DESC LIMIT 1',(fingerprint,key)).fetchone()
                if previous and previous[0] in ('terminal','invalid'):
                    raise ConceptError('dedicated_terminal_failure_requires_review')
                next_dispatch = db.execute('SELECT next_dispatch FROM dedicated_jobs WHERE key=?',(fingerprint,)).fetchone()[0]
                delay = max(0,next_dispatch-clock())
                if delay > 60 or clock()+delay >= deadline:
                    raise ConceptError('dedicated_dispatch_deadline_or_delay')
                sleep(delay)
                if clock() >= deadline:
                    raise ConceptError('dedicated_dispatch_deadline')
                # Recheck while holding the write reservation: another process may
                # have completed this input after the initial read.
                if cache.get(config) is not None:
                    break
                ordinal = per_input+1
                db.execute('INSERT INTO dedicated_attempts VALUES (?,?,?,?,?,?)',(fingerprint,key,ordinal,'reserved',None,None))
                db.execute('UPDATE dedicated_jobs SET next_dispatch=? WHERE key=?',(clock()+1,fingerprint))
            try:
                vector, tokens = transport.embed(item.text, model=spec.model, dimensions=768)
                vector = list(float32(vector))
            except DispatchFailure as error:
                wait = max(1,min(30,2**(ordinal-1)),error.retry_after)
                retryable = error.retriable and math.isfinite(wait) and wait <= 60
                with cache.backend.connect() as db:
                    db.execute('UPDATE dedicated_attempts SET state=?,code=? WHERE job=? AND input_key=? AND ordinal=?',('failed' if retryable else 'terminal',error.code,fingerprint,key,ordinal))
                    db.execute('UPDATE dedicated_jobs SET next_dispatch=? WHERE key=?',(clock()+min(wait,60),fingerprint))
                if not retryable:
                    raise ConceptError('dedicated_provider_failure') from None
                continue
            except ConceptError:
                with cache.backend.connect() as db:
                    db.execute("UPDATE dedicated_attempts SET state='invalid',code='invalid_provider_vector' WHERE job=? AND input_key=? AND ordinal=?",(fingerprint,key,ordinal))
                raise
            except Exception:
                with cache.backend.connect() as db:
                    db.execute("UPDATE dedicated_attempts SET state='uncertain',code='unknown_dispatch_outcome' WHERE job=? AND input_key=? AND ordinal=?",(fingerprint,key,ordinal))
                raise ConceptError('uncertain_dedicated_dispatch_requires_review') from None
            cache.put(config,vector)
            with cache.backend.connect() as db:
                db.execute("UPDATE dedicated_attempts SET state='complete',tokens=? WHERE job=? AND input_key=? AND ordinal=?",(tokens if type(tokens) is int and tokens >= 0 else None,fingerprint,key,ordinal))
            break
    with cache.backend.connect() as db:
        states = Counter(r[0] for r in db.execute('SELECT state FROM dedicated_attempts WHERE job=?',(fingerprint,)))
        tokens = [r[0] for r in db.execute('SELECT tokens FROM dedicated_attempts WHERE job=?',(fingerprint,))]
    return dict(attempts=sum(states.values()), states=dict(states), successful_embeddings=states['complete'], retries=max(0,sum(states.values())-len({r for r in plan['approved_missing_keys'] if cache.get(configs[r][1]) is not None})), input_tokens=sum(tokens) if tokens and all(t is not None for t in tokens) else None, provider_cost_usd=None, actual_billing_available=False)


class GeminiDedicatedTransport:
    """Explicit SDK transport for a future authorized job; never used by offline tests."""
    def __init__(self, *, api_key):
        from google import genai
        from google.genai import types
        self.client = genai.Client(vertexai=False,api_key=api_key,http_options=types.HttpOptions(api_version='v1beta',timeout=30_000,retry_options=types.HttpRetryOptions(attempts=1)))

    def embed(self, text, *, model, dimensions):
        import httpx
        from google.genai import errors, types
        try:
            result = self.client.models.embed_content(model=model,contents=text,config=types.EmbedContentConfig(output_dimensionality=dimensions))
        except (errors.APIError,httpx.TransportError) as error:
            code = error.code if isinstance(error,errors.APIError) else None
            retry = isinstance(error,httpx.TransportError) or code in (408,429) or isinstance(code,int) and code >= 500
            headers = getattr(getattr(error,'response',None),'headers',{}) or {}
            delay=retry_delay(headers.get('retry-after',0))
            raise DispatchFailure('transport' if code is None else 'http_'+str(code),retry,delay) from None
        if len(result.embeddings or []) != 1:
            raise ConceptError('invalid_dedicated_embedding_response')
        return result.embeddings[0].values, None  # SDK currently exposes no reliable input token count.
