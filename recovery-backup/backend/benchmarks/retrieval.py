"""Opt-in, transactional benchmark of production permission-aware retrieval."""
import argparse
import hashlib
import ipaddress
import json
import math
import os
import platform
import struct
import uuid
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from time import perf_counter

from sqlalchemy import MetaData, create_engine, event, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ENV = 'COMPANYOS_BENCHMARK_DATABASE_URL'
SIZES = (1000, 10000, 100000)
MODEL = 'synthetic-benchmark-768'


def validate_url(raw):
    try:
        url = make_url(raw or '')
        local = url.host == 'localhost' or ipaddress.ip_address(url.host or '').is_loopback
        if url.drivername != 'postgresql+psycopg' or url.database != 'companyos_bench' or url.query or not local:
            raise ValueError()
        return url
    except Exception:
        raise ValueError('Require a loopback postgresql+psycopg URL for companyos_bench without query parameters.') from None


def vector(seed):
    values = [x - 32767.5 for x in struct.unpack('<768H', hashlib.shake_256(str(seed).encode()).digest(1536))]
    norm = math.sqrt(sum(x*x for x in values))
    return [x/norm for x in values]


class SyntheticEmbeddings:
    def embed_texts(self, texts, *, document_title):
        return [vector(value) for value in texts]


def summarize(samples, counts):
    if not samples or len(samples) != len(counts):
        raise ValueError('Require aligned nonempty measurements.')
    ordered = sorted(samples)
    return dict(mean_ms=mean(samples), p50_ms=ordered[math.ceil(.5*len(samples))-1],
                p95_ms=ordered[math.ceil(.95*len(samples))-1],
                result_counts=counts, samples_ms=samples)


def allowed(role, visibility, deleted, active):
    return not deleted and active and visibility in {
        'employee': ('COMPANY',), 'hr': ('COMPANY', 'HR_ONLY'),
        'admin': ('COMPANY', 'HR_ONLY', 'PRIVATE')}[role]


def assert_results(results, permitted):
    if not results or any(hit.source.chunk_id not in permitted for hit in results):
        raise AssertionError('Retrieval isolation or nonempty-result assertion failed.')


def seed(session, size):
    from app.models import Document, DocumentVersion, DocumentChunk, User, Role
    users = {}
    for role in ('employee', 'hr', 'admin'):
        users[role] = User(name='Synthetic', email=role+'@example.invalid',
                           password_hash='unused', is_verified=True, role=Role(name=role))
        session.add(users[role])
    session.flush()
    permitted = {role: set() for role in users}
    # Ten repeating document categories: 60% company, 20% HR, 20% private;
    # category 8 is deleted; category 9 contains only inactive-version chunks.
    for doc_index in range(size // 100):
        category = doc_index % 10
        visibility = ('COMPANY', 'COMPANY', 'COMPANY', 'HR_ONLY', 'PRIVATE',
                      'COMPANY', 'HR_ONLY', 'PRIVATE', 'COMPANY', 'COMPANY')[category]
        deleted, active = category == 8, category != 9
        doc = Document(owner=users['admin'], title='Synthetic fixture', original_filename='fixture.txt',
                       visibility=visibility, deleted_at=datetime.now(UTC) if deleted else None)
        version = DocumentVersion(document=doc, version_number=1, content_hash='0'*64,
            storage_key=uuid.uuid4().hex, file_size=100, extraction_status='complete',
            embedding_status='complete', embedding_model=MODEL, embedding_dimensions=768)
        doc.active_version = version
        if not active:
            doc.active_version = DocumentVersion(document=doc, version_number=2, content_hash='1'*64,
                storage_key=uuid.uuid4().hex, file_size=0, extraction_status='complete',
                embedding_status='complete', embedding_model=MODEL, embedding_dimensions=768)
        session.add(doc)
        session.flush()
        rows = []
        for ordinal in range(100):
            chunk_id = uuid.uuid4()
            rows.append(dict(id=chunk_id, document_version_id=version.id, ordinal=ordinal,
                             text='Synthetic benchmark passage', embedding=vector(doc_index*100+ordinal)))
            for role in users:
                if allowed(role, visibility, deleted, active):
                    permitted[role].add(chunk_id)
        session.execute(insert(DocumentChunk), rows)
    return users, permitted


def run_size(engine, size, warmup, iterations):
    from app.database import Base
    from app.services.document_retrieval import DocumentRetrievalService
    schema = 'bench_' + uuid.uuid4().hex
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            if conn.scalar(text('SELECT current_database()')) != 'companyos_bench':
                raise ValueError('Connected database is not companyos_bench.')
            extension = conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
            if not extension:
                raise ValueError('Install pgvector in the designated benchmark database first.')
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            conn.execution_options(schema_translate_map={None: schema})
            metadata = MetaData()
            for table in Base.metadata.tables.values():
                table.to_metadata(metadata)
            metadata.create_all(conn)
            with Session(conn) as session:
                users, permitted = seed(session, size)
                for table in ('documents', 'document_versions', 'document_chunks'):
                    conn.execute(text(f'ANALYZE "{schema}"."{table}"'))
                service = DocumentRetrievalService(SyntheticEmbeddings(), embedding_model=MODEL)
                output = dict(chunks=size, pgvector=extension, roles={})
                for role, user in users.items():
                    captured = []
                    def capture(connection, cursor, statement, parameters, context, many):
                        if '<=>' in statement and not statement.startswith('EXPLAIN'):
                            captured[:] = [statement, parameters]
                    event.listen(conn, 'before_cursor_execute', capture)
                    try:
                        # Probe every category, including forbidden nearest neighbours.
                        for category in range(10):
                            assert_results(service.retrieve(session, query=str(category*100), user=user), permitted[role])
                        samples, counts = [], []
                        for i in range(warmup + iterations):
                            started = perf_counter()
                            hits = service.retrieve(session, query=str((i*997) % size), user=user)
                            elapsed = (perf_counter()-started)*1000
                            assert_results(hits, permitted[role])
                            if i >= warmup:
                                samples.append(elapsed)
                                counts.append(len(hits))
                    finally:
                        event.remove(conn, 'before_cursor_execute', capture)
                    plan = conn.exec_driver_sql('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+captured[0], captured[1]).scalar()
                    output['roles'][role] = {**summarize(samples, counts), 'explain': plan}
                output['database_settings'] = {name: conn.scalar(text('SHOW '+name)) for name in
                    ('server_version', 'shared_buffers', 'work_mem', 'effective_cache_size', 'max_parallel_workers_per_gather')}
                return output
        finally:
            tx.rollback()  # Includes DDL, fixtures and ANALYZE, on success or failure.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sizes', nargs='+', type=int, choices=SIZES, default=[1000])
    parser.add_argument('--warmup', type=int, default=20)
    parser.add_argument('--iterations', type=int, default=200)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args()
    if args.warmup < 0 or args.iterations < 1:
        parser.error('warmup must be nonnegative and iterations must be positive')
    engine = None
    try:
        url = validate_url(os.environ.get(ENV))
        engine = create_engine(url, hide_parameters=True, connect_args={
            'connect_timeout': 5, 'hostaddr': '127.0.0.1' if url.host == 'localhost' else url.host})
        result = dict(format_version=1, timestamp_utc=datetime.now(UTC).isoformat(),
            hardware=dict(machine=platform.machine(), platform=platform.system(), logical_cpus=os.cpu_count()),
            warmup=args.warmup, iterations=args.iterations,
            cache='No cache flush; fixture loading, ANALYZE and security probes precede warmup. Single client.',
            latency_scope='Production retrieval service including deterministic local query embedding and ORM materialization.',
            corpora=[run_size(engine, size, args.warmup, args.iterations) for size in args.sizes])
        args.json.parent.mkdir(parents=True, exist_ok=True)
        with args.json.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2)
    except Exception:
        # Never echo connection strings, SQL parameters, or credential-bearing exceptions.
        raise SystemExit('Benchmark failed. Check designated local database, pgvector, permissions and a new output path.') from None
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == '__main__':
    main()
