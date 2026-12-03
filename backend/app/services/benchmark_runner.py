"""Internal sequential, offline benchmark orchestration over an owned database."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
import hashlib
from importlib.metadata import version as package_version
import io
import json
import math
from pathlib import Path
import platform
import random
import re
import secrets
import subprocess
from time import perf_counter_ns
from tempfile import TemporaryDirectory
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import MetaData, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.config import Settings
from app.database import Base
from app.models import Conversation, Document, DocumentChunk, DocumentVersion, IngestionJob, Message, Role, User
from app.schemas.documents import DocumentVisibility
from app.services.auth import hash_password
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_executor import BenchmarkAuthorizationError, BenchmarkExecutionRequest, BenchmarkExecutor
from app.services.benchmark_isolation import disposable_database
from app.services.benchmark_mapping import MappingError, map_document
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.benchmark_queue import drain_queue
from app.services.benchmark_embedding_cache import EmbeddingCache, embedding_config, estimate_requests
from app.services.document_service import upload_document
from app.services.document_extraction import extract_document
from app.services.document_chunking import chunk_extraction
from app.services.embedding_service import EmbeddingServiceError
from app.services.llm_service import GroundedGeneration, LLMProviderError
from app.services.vector_retrieval_strategy import VECTOR_STRATEGY_ID, VectorRetrievalStrategy
from app.workers.ingest_documents import run_worker_once

PROVIDER = 'shake256-offline-v1'
CHUNKING = dict(target=700, overlap=100, minimum=100, maximum=800)


class BatchConfig(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    dataset: Path
    expected_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    output: Path
    strategy: Literal['exact_pgvector_cosine'] = VECTOR_STRATEGY_ID
    provider: Literal['shake256-offline-v1', 'gemini-live'] = PROVIDER
    live_opt_in: bool = False
    maximum_requests: int | None = Field(default=None, ge=1, le=132, strict=True)
    full_development: bool = False
    request_interval_seconds: float = Field(default=1.0, ge=0, le=60)
    smoke_document_ids: tuple[str, ...] = ()
    split: Literal['development', 'test'] = 'development'
    allow_held_out: bool = False
    question_ids: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    roles: tuple[Literal['employee', 'hr', 'admin'], ...] = ()
    limit: int | None = Field(default=None, ge=1, strict=True)
    top_k: int = Field(default=5, ge=1, le=100, strict=True)
    repetitions: int = Field(default=1, ge=1, le=100, strict=True)
    seed: int | None = Field(default=None, strict=True)
    mode: Literal['retrieval_only', 'retrieval_and_generation'] = 'retrieval_only'

    @model_validator(mode='after')
    def safe_options(self):
        if self.provider == 'gemini-live':
            if not self.live_opt_in or self.maximum_requests is None or self.mode != 'retrieval_only' or self.split != 'development':
                raise ValueError('live mode requires explicit opt-in, budget and development retrieval-only mode')
            if self.repetitions != 1:
                raise ValueError('live mode requires one repetition')
            if self.full_development:
                if self.smoke_document_ids or self.question_ids or self.limit or self.categories or self.roles or self.seed is not None or self.top_k != 5:
                    raise ValueError('full development requires the frozen corpus, split, K and 132-attempt cap')
            elif not self.smoke_document_ids or not self.question_ids or self.maximum_requests > 5:
                raise ValueError('live smoke requires explicit subsets and at most five attempts')
        elif self.live_opt_in or self.maximum_requests is not None or self.smoke_document_ids or self.full_development:
            raise ValueError('live options require live provider')
        if (self.split == 'test') != self.allow_held_out:
            raise ValueError('test split requires explicit held-out opt-in; opt-in is invalid for development')
        if self.output.resolve().is_relative_to(self.dataset.resolve().parent):
            raise ValueError('output must be outside the dataset directory')
        return self


def select_questions(dataset, config):
    ids = {q.question_id for q in dataset.questions}
    categories = {q.category for q in dataset.questions}
    if set(config.question_ids) - ids or set(config.categories) - categories:
        raise ValueError('unknown question or category filter')
    if any(q.split != config.split for q in dataset.questions if q.question_id in config.question_ids):
        raise ValueError('question filter crosses selected split')
    selected = sorted((q for q in dataset.questions if q.split == config.split
                       and (not config.question_ids or q.question_id in config.question_ids)
                       and (not config.categories or q.category in config.categories)
                       and (not config.roles or q.role in config.roles)), key=lambda q: q.question_id)
    if config.seed is not None:
        random.Random(config.seed).shuffle(selected)
    selected = selected[:config.limit]
    if not selected:
        raise ValueError('no eligible questions')
    return selected


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


class DeterministicProvider:
    """Hash vectors and whitespace token counts test wiring, not semantic quality."""
    @staticmethod
    def count_tokens(value):
        return len(value.split())

    def embed_texts(self, texts, *, document_title):
        vectors = []
        for value in texts:
            raw = hashlib.shake_256((document_title + '\0' + value).encode()).digest(768 * 2)
            vector = [(int.from_bytes(raw[i:i+2], 'big') + 1) / 65536 for i in range(0, len(raw), 2)]
            norm = math.sqrt(sum(x*x for x in vector))
            vectors.append([x/norm for x in vector])
        return vectors


def mock_generation(query, evidence):
    # No dataset labels, role expectations or facts are available to this callable.
    if not evidence:
        return GroundedGeneration(answer='Insufficient evidence', citation_ids=[])
    return GroundedGeneration(answer='[Offline mock excerpt] ' + evidence[0].text[:160],
                              citation_ids=[evidence[0].source_id])


def resolve_user(session, user_ids, role):
    if role not in user_ids:
        raise BenchmarkAuthorizationError('unprovisioned_role')
    user = session.scalar(select(User).options(selectinload(User.role)).where(User.id == user_ids[role]))
    if user is None or user.role.name != role or not user.is_active or not user.is_verified or user.must_change_password:
        raise BenchmarkAuthorizationError('invalid_evaluation_identity')
    return user


def prepare_corpus(engine, dataset, config, storage, on_provider=None):
    """Called only after owned-container attestation, never with an application URL."""
    with engine.connect() as conn:
        if conn.execute(text('SELECT current_database(), current_user')).one() != ('companyos_benchmark', 'benchmark_runner'):
            raise ValueError('isolated_database_required')
        if conn.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")):
            raise ValueError('fresh_empty_database_required')
    metadata = MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(metadata)
    metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    live = config.provider == 'gemini-live'
    live_model = Settings(DATABASE_URL=None, GEMINI_API_KEY=None).GEMINI_EMBEDDING_MODEL if live else PROVIDER
    settings = Settings(_env_file=None if not live else '.env', DATABASE_URL=None,
                        DOCUMENT_STORAGE_DIR=str(storage), GEMINI_EMBEDDING_MODEL=live_model if live else PROVIDER,
                        DOCUMENT_CHUNK_TARGET_TOKENS=700, DOCUMENT_CHUNK_OVERLAP_TOKENS=100,
                        DOCUMENT_CHUNK_MIN_TOKENS=100, DOCUMENT_CHUNK_MAX_TOKENS=800,
                        DOCUMENT_EMBEDDING_BATCH_SIZE=8, DOCUMENT_MAX_INGESTION_ATTEMPTS=3,
                        DOCUMENT_WORKER_LEASE_SECONDS=300, DOCUMENT_WORKER_LEASE_RENEWAL_SECONDS=60)
    provider = (BudgetedGeminiEmbeddingService(settings=settings, maximum_requests=config.maximum_requests,
                    request_interval_seconds=config.request_interval_seconds,
                    cache_path=Path(__file__).resolve().parents[2]/'evaluation/cache/gemini-embeddings.sqlite3',
                    document_identities={d.title: dict(document_id=d.document_id, version=d.version) for d in dataset.documents})
                if live else DeterministicProvider())
    if on_provider is not None:
        on_provider(provider)
    user_ids = {}
    with factory() as session:
        for label in ('employee', 'hr', 'admin'):
            role = Role(name=label)
            user = User(name='Isolated benchmark ' + label, email=label + '@benchmark.invalid',
                        role=role, password_hash=hash_password(secrets.token_urlsafe(40)),
                        is_active=True, is_verified=True, must_change_password=False)
            session.add(user)
            session.flush()
            user_ids[label] = user.id
        session.commit()
    runtime = []
    for doc in dataset.documents:
        if live and not config.full_development and doc.document_id not in config.smoke_document_ids:
            continue
        # Recheck immediately before upload; no directory crawl or authoring files.
        content = (config.dataset.parent / doc.path).read_bytes()
        if hashlib.sha256(content).hexdigest() != doc.content_sha256:
            raise ValueError('document_changed_before_ingestion')
        with factory() as session:
            admin = resolve_user(session, user_ids, 'admin')
            document, version, job = upload_document(session=session, user=admin, source=io.BytesIO(content),
                filename=Path(doc.path).name, content_type='text/plain', title=doc.title,
                visibility=DocumentVisibility(doc.visibility), settings=settings)
            version.version_number = int(doc.version)
            session.commit()
            runtime.append((doc, document.id, version.id, job.id, content.decode('utf-8-sig')))
    # Existing worker owns leases, extraction, chunk persistence, vector validation,
    # readiness and active-version transitions. Maximum calls are bounded.
    def queue_snapshot():
        rows = []
        with factory() as session:
            for _, doc_id, version_id, job_id, _ in runtime:
                job, version, document = session.get(IngestionJob,job_id), session.get(DocumentVersion,version_id), session.get(Document,doc_id)
                if job is None or version is None or document is None:
                    raise ValueError('benchmark_missing_ingestion_state')
                lease = job.lease_expires_at
                if lease is not None and lease.tzinfo is None:
                    lease = lease.replace(tzinfo=UTC)
                delay = max(0,(lease-datetime.now(UTC)).total_seconds()) if lease else 0
                ready = job.status == 'complete' and version.extraction_status == 'complete' and version.embedding_status == 'complete' and document.active_version_id == version_id
                rows.append((str(job_id),job.status,job.attempt_count,ready,delay))
        return rows
    drain_queue(queue_snapshot, lambda: run_worker_once(factory, settings=settings, embedding_service=provider),
                budget_exhausted=lambda: live and provider.attempted >= config.maximum_requests)
    mappings = []
    with factory() as session:
        for doc, doc_id, version_id, job_id, original in runtime:
            document, version, job = session.get(Document, doc_id), session.get(DocumentVersion, version_id), session.get(IngestionJob, job_id)
            if (document.active_version_id != version_id or document.visibility != doc.visibility
                    or version.extraction_status != 'complete' or version.embedding_status != 'complete'
                    or job.status != 'complete' or version.embedding_model != settings.GEMINI_EMBEDDING_MODEL or version.embedding_dimensions != 768):
                raise ValueError('ingestion_not_complete')
            chunks = list(session.scalars(select(DocumentChunk).where(DocumentChunk.document_version_id == version_id).order_by(DocumentChunk.ordinal)))
            if not chunks or any(c.embedding is None for c in chunks):
                raise ValueError('incomplete_chunk_embeddings')
            for c in chunks:
                # Stable fixture chunk IDs preserve the frozen UUID tie-break reproducibly.
                # No message/evidence dependency exists yet in this empty benchmark DB.
                c.id = uuid.uuid5(uuid.NAMESPACE_URL, dataset.fingerprint + '/' + doc.document_id + '/' + doc.version + '/' + str(c.ordinal))
            session.flush()
            mapping = map_document(document_id=doc.document_id, version=doc.version, original=original,
                extracted=version.extracted_text, sources=[s for s in dataset.sources if s.document_id == doc.document_id],
                chunks=[dict(chunk_id=str(c.id), ordinal=c.ordinal, text=c.text,
                             chunk_text=c.text, chunk_text_sha256=hashlib.sha256(c.text.encode('utf-8')).hexdigest(),
                             runtime_document_id=str(doc_id), runtime_version_id=str(version_id),
                             location=dict(page=c.page_number, paragraph=c.paragraph_number, heading=c.heading)) for c in chunks])
            mapping.update(runtime_document_id=str(doc_id), runtime_version_id=str(version_id),
                           visibility=doc.visibility, checksum=doc.content_sha256)
            mappings.append(mapping)
        session.commit()
    return factory, user_ids, provider, mappings


def repository_metadata():
    root = Path(__file__).resolve().parents[3]
    def git(*args):
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, timeout=30)
    head, status, diff, staged = git('rev-parse', 'HEAD'), git('status', '--porcelain=v1', '-uno'), git('diff', '--binary', 'HEAD'), git('diff', '--cached', '--quiet')
    if head.returncode or status.returncode or diff.returncode or status.stderr or diff.stderr:
        raise ValueError('repository_state_unverifiable')
    return dict(commit=head.stdout.decode().strip(), tracked_dirty=bool(status.stdout),
                tracked_status_sha256=hashlib.sha256(status.stdout).hexdigest(),
                tracked_diff_sha256=hashlib.sha256(diff.stdout).hexdigest(), staged_changes=staged.returncode == 1,
                runner_code_checksums={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                                       sorted(Path(__file__).parent.glob('benchmark_*.py'))})


def serialize_result(result, mapping_by_chunk):
    retrieved = []
    for item in result.retrieved_evidence:
        passages = []
        for passage in item.passages:
            source = passage.source
            mapping = mapping_by_chunk.get(str(source.chunk_id))
            if mapping is None or mapping['runtime_document_id'] != str(source.document_id) or mapping['runtime_version_id'] != str(source.document_version_id):
                raise MappingError('retrieved_identity_mismatch')
            passages.append(dict(runtime_source=asdict(source), mapping=mapping))
        retrieved.append(dict(evidence_id=item.evidence_id, rank=item.rank,
                              score=asdict(item.score) if item.score else None, passages=passages))
    return dict(status='success', outcome=result.status, strategy_id=result.strategy_id,
                retrieved_evidence=retrieved, supplied_evidence=[asdict(e) for e in result.supplied_evidence],
                answer=result.answer, citations=[asdict(c) for c in result.citations], abstained=result.abstained,
                latency_ns={name: getattr(result, name) for name in ('retrieval_ns', 'preparation_ns', 'generation_ns', 'total_ns')})


def execute_questions(factory, user_ids, selected, config, executor, mappings, persist):
    by_chunk = {c['chunk_id']: c for doc in mappings for c in doc['chunks']}
    rows = []
    for repetition in range(1, config.repetitions + 1):
        for question in selected:
            row = dict(question_id=question.question_id, split=question.split, category=question.category,
                       role=question.role, repetition=repetition, strategy_id=config.strategy)
            try:
                # A new session/transaction per attempt; rollback releases executor row locks.
                with factory() as session:
                    try:
                        user = resolve_user(session, user_ids, question.role)
                        result = executor.execute(session, request=BenchmarkExecutionRequest(
                            query=question.text, user=user, top_k=config.top_k, mode=config.mode))
                        row.update(serialize_result(result, by_chunk))
                    finally:
                        session.rollback()
            except (BenchmarkAuthorizationError, MappingError, LLMProviderError, EmbeddingServiceError) as error:
                row.update(status='failed', failure_class=type(error).__name__)
            except DBAPIError:
                # Database faults can undermine corpus validity: record and abort safely.
                row.update(status='failed', failure_class='database_error')
                rows.append(row)
                persist(rows, 'incomplete')
                raise RuntimeError('database_execution_failed') from None
            except Exception:
                row.update(status='failed', failure_class='unexpected_execution_error')
                rows.append(row)
                persist(rows, 'incomplete')
                raise RuntimeError('execution_aborted') from None
            rows.append(row)
            persist(rows, 'running')
    return rows


def run_batch(config: BatchConfig):
    dataset = load_dataset(config.dataset)
    if dataset.fingerprint != config.expected_fingerprint:
        raise ValueError('expected_fingerprint_mismatch')
    if dataset.corpus_metadata.origin != 'synthetic':
        raise ValueError('only_synthetic_artifacts_approved')
    if any(d.format != 'txt' or d.path is None or not re.fullmatch(r'[1-9][0-9]*', d.version) for d in dataset.documents):
        raise ValueError('runner_requires_file_backed_txt_and_positive_integer_versions')
    selected = select_questions(dataset, config)
    preflight = None
    if config.provider == 'gemini-live':
        cache_path = Path(__file__).resolve().parents[2]/'evaluation/cache/gemini-embeddings.sqlite3'
        if cache_path.resolve().is_relative_to(config.dataset.resolve().parent):
            raise ValueError('embedding cache must be outside ingestible corpus')
        if config.full_development:
            if len(dataset.documents) != 30 or len(selected) != 60:
                raise ValueError('full development scope changed')
        else:
            if set(config.smoke_document_ids) - {d.document_id for d in dataset.documents} or len(set(config.smoke_document_ids)) != len(config.smoke_document_ids):
                raise ValueError('invalid smoke document subset')
            if len(selected) != len(config.question_ids) or len(selected) > 3 or len(config.smoke_document_ids) > 2:
                raise ValueError('live smoke scope exceeds two documents or three questions')
        live_settings = Settings(DATABASE_URL=None)
        if live_settings.GEMINI_API_KEY is None or not live_settings.GEMINI_API_KEY.get_secret_value().strip():
            raise ValueError('live embedding credential is not configured')
        selected_docs = [d for d in dataset.documents if config.full_development or d.document_id in config.smoke_document_ids]
        inputs = [embedding_config(chunk.text, d.title, live_settings.GEMINI_EMBEDDING_MODEL)
                  for d in selected_docs for chunk in chunk_extraction(extract_document(config.dataset.parent/d.path, d.format),
                          DeterministicProvider.count_tokens, settings=live_settings.model_copy(update={
                              'DOCUMENT_CHUNK_TARGET_TOKENS': 700, 'DOCUMENT_CHUNK_OVERLAP_TOKENS': 100,
                              'DOCUMENT_CHUNK_MIN_TOKENS': 100, 'DOCUMENT_CHUNK_MAX_TOKENS': 800}))]
        chunk_count = len(inputs)
        if config.full_development and chunk_count != 60:
            raise ValueError('full development chunk count changed; reassess before live calls')
        preflight = estimate_requests(inputs, EmbeddingCache(cache_path, read_only=True), len(selected), config.maximum_requests)
    repo = repository_metadata()
    experimental = config.model_dump(mode='json', exclude={'dataset', 'output'})
    experimental.update(dataset_id=dataset.dataset_id, dataset_version=dataset.dataset_version,
                        request_preflight=preflight,
                        selected_question_ids=[q.question_id for q in selected], chunking=CHUNKING,
                        token_counter='whitespace-offline-v1', embedding_dimensions=768,
                        embedding_model=Settings(DATABASE_URL=None, GEMINI_API_KEY=None).GEMINI_EMBEDDING_MODEL if config.provider == 'gemini-live' else PROVIDER,
                        embedding_task_config=dict(document='title-prefix; task_type-unspecified', query='title-prefix; task_type-unspecified'),
                        ingestion=dict(batch_size=8, maximum_attempts=3, lease_seconds=300, renewal_seconds=60,
                                       extractor='document-extraction-v2', chunk_id_scheme='dataset-fingerprint-document-version-ordinal-uuid5'),
                        generation='mock-first-excerpt-v1' if config.mode == 'retrieval_and_generation' else None,
                        repository=repo, software={name: package_version(name) for name in ('sqlalchemy', 'psycopg', 'pgvector', 'pydantic')},
                        python=platform.python_version())
    artifact = dict(artifact_schema_version=2, chunk_hash_convention='sha256-exact-utf8-no-normalization', run_id=str(uuid.uuid4()), status='incomplete',
                    started_at=datetime.now(UTC).isoformat(), ended_at=None,
                    dataset_fingerprint=dataset.fingerprint, configuration=experimental,
                    source_file_checksums=dataset.source_file_checksums,
                    verification_only=True, timing_boundaries='BenchmarkExecutor: retrieval includes query embedding and SQL; total includes authorization; preparation/generation null in retrieval-only.',
                    results=[])
    config.output.mkdir(parents=True, exist_ok=False)
    path = config.output / 'run.json'
    provider_state = {'value': None}

    def persist(rows, status):
        artifact.update(results=rows, status=status)
        if provider_state['value'] is not None:
            artifact['provider_requests'] = provider_state['value'].budget_metadata()
            artifact['embedding_recovery'] = provider_state['value'].recovery_metadata()
        successes = sum(r['status'] == 'success' for r in rows)
        artifact['counts'] = dict(selected=len(selected), planned=len(selected)*config.repetitions,
                                 executed=len(rows), success=successes, failed=len(rows)-successes,
                                 skipped=len(selected)*config.repetitions-len(rows))
        pending = path.with_suffix('.pending')
        with pending.open('w', encoding='utf-8', newline='\n') as handle:
            json.dump(artifact, handle, indent=2, default=str, allow_nan=False)
            handle.write('\n')
            handle.flush()
        pending.replace(path)  # Only inside the exclusively-created run directory.

    persist([], 'incomplete')
    try:
        with disposable_database() as (engine, isolation), TemporaryDirectory(prefix='companyos-benchmark-') as storage:
            with engine.connect() as conn:
                experimental['database'] = dict(postgresql=conn.scalar(text('SHOW server_version')),
                    pgvector=conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'")), **isolation)
            artifact['configuration_fingerprint'] = fingerprint(experimental)
            preparation_start = perf_counter_ns()
            factory, users, provider, mappings = prepare_corpus(engine, dataset, config, storage,
                on_provider=(lambda p: provider_state.__setitem__('value', p)) if config.provider == 'gemini-live' else None)
            artifact['corpus_preparation_ns'] = perf_counter_ns() - preparation_start
            if config.provider == 'gemini-live':
                artifact['provider_requests'] = provider.budget_metadata()
                if provider.attempted >= config.maximum_requests:
                    raise ValueError('budget_exhausted_during_corpus_preparation')
            artifact['corpus'] = dict(documents=len(mappings), chunks=sum(len(d['chunks']) for d in mappings),
                words=sum(len((config.dataset.parent/d.path).read_text(encoding='utf-8').split()) for d in dataset.documents),
                mapping=mappings,
                chunk_alignment_counts=dict(Counter(c['alignment']['status'] for d in mappings for c in d['chunks'])),
                source_alignment_counts=dict(Counter(s['status'] for d in mappings for s in d['sources'].values())))
            model = experimental['embedding_model']
            if config.provider == 'gemini-live':
                provider.stage = 'query'  # Primary query latency always includes a live embedding.
                provider.reset_deadline()
            executor = BenchmarkExecutor(VectorRetrievalStrategy(embedding_service=provider, embedding_model=model), generate=mock_generation)
            rows = execute_questions(factory, users, selected, config, executor, mappings, persist)
            if config.provider == 'gemini-live':
                artifact['provider_requests'] = provider.budget_metadata()
            with factory() as session:
                artifact['conversation_rows'] = session.scalar(select(func.count()).select_from(Conversation))
                artifact['message_rows'] = session.scalar(select(func.count()).select_from(Message))
                if artifact['conversation_rows'] or artifact['message_rows']:
                    raise RuntimeError('unexpected_conversation_persistence')
            artifact['ended_at'] = datetime.now(UTC).isoformat()
            persist(rows, 'completed_with_failures' if any(r['status'] == 'failed' for r in rows) else 'completed')
        artifact['disposable_database_removed'] = True
        persist(rows, artifact['status'])
    except BaseException as error:
        if provider_state['value'] is not None:
            artifact['provider_requests'] = provider_state['value'].budget_metadata()
        artifact['ended_at'] = datetime.now(UTC).isoformat()
        artifact['failure_class'] = type(error).__name__  # No exception messages/URLs.
        persist(artifact['results'], 'incomplete')
        raise RuntimeError('benchmark_run_incomplete') from None
    return path
