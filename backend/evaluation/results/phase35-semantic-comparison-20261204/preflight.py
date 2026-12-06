"""Read-only development snapshot and isolated database preflight."""
import hashlib
import json
import os
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_runner import BatchConfig, build_snapshot_plan, fingerprint, select_questions
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider


base = Path(__file__).resolve().parent.parent
snapshot = base / 'phase35-semantic-development-20261204'
dataset_path = Path(__file__).resolve().parents[2] / 'datasets/enterprise_v1/evaluation_manifest.json'
expected_dataset = '99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a'
expected_manifest = '26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448'
expected_sqlite = 'b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'
assert not os.getenv('GEMINI_API_KEY') and not os.getenv('GOOGLE_API_KEY')
assert hashlib.sha256((snapshot / 'manifest.json').read_bytes()).hexdigest() == expected_manifest
assert hashlib.sha256((snapshot / 'vectors.sqlite3').read_bytes()).hexdigest() == expected_sqlite
report = json.loads((snapshot / 'build-report.json').read_text(encoding='utf-8'))
assert report['status'] == 'complete' and report['validated_documents'] == report['validated_queries'] == 60
assert report['snapshot']['manifest_sha256'] == expected_manifest
assert report['snapshot']['sqlite_sha256'] == expected_sqlite
assert report['provider_requests']['successful'] == 120 and report['provider_requests']['attempted'] <= 132
assert report['embedding_model'] == 'gemini-embedding-2' and report['dimensions'] == 768
for name in ('phase35-semantic-vector-20261204', 'phase35-semantic-hybrid-20261204',
             'phase35-semantic-vector-20261204-evaluation', 'phase35-semantic-hybrid-20261204-evaluation'):
    assert not (base / name).exists(), name
cfg = BatchConfig(dataset=dataset_path, expected_fingerprint=expected_dataset,
                  output=base / 'phase35-semantic-vector-20261204', split='development',
                  provider='semantic-snapshot-v1', embedding_snapshot=snapshot,
                  snapshot_model='gemini-embedding-2', mode='retrieval_only', top_k=5,
                  repetitions=1)
dataset = load_dataset(dataset_path)
assert dataset.fingerprint == expected_dataset
selected = select_questions(dataset, cfg)
assert len(selected) == 60 and len({q.question_id for q in selected}) == 60
assert all(q.split == 'development' for q in selected)
plan = build_snapshot_plan(dataset, selected, dataset_path, 'gemini-embedding-2')
assert len(plan.documents) == len(plan.queries) == 60
assert plan.spec.dataset_fingerprint == report['dataset_fingerprint']
assert plan.spec.corpus_fingerprint == report['corpus_fingerprint']
qhash = fingerprint([asdict(q) for q in plan.spec.queries])
assert qhash == 'dbed7967292b094ba14050fac350f8bf4a5630e270bbe855e863a7b44eac5f96'
replay = SnapshotReplayProvider(snapshot, spec=plan.spec)
replay.verify_unchanged()
assert replay.embedding_model == 'gemini-embedding-2' and replay.document_count == replay.query_count == 60
assert replay.manifest_sha256 == expected_manifest and replay.sqlite_sha256 == expected_sqlite
for identity, value, title in plan.documents:
    assert len(replay.embed_texts([value], document_title=title)[0]) == 768
replay.stage = 'query'
for identity, value in plan.queries:
    assert len(replay.embed_texts([value], document_title='')[0]) == 768
url = os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL']
assert make_url(url).port == 55432
engine = create_engine(url)
with engine.connect() as connection:
    database = connection.scalar(text('SELECT current_database()'))
    pgvector = connection.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
assert database == 'companyos_test' and pgvector
engine.dispose()
summary = dict(status='PASS', database=database, pgvector=pgvector,
               development_questions=len(selected), roles=dict(Counter(q.role for q in selected)),
               document_embeddings=len(plan.documents), query_embeddings=len(plan.queries),
               dataset_fingerprint=expected_dataset, corpus_fingerprint=plan.spec.corpus_fingerprint,
               question_set_fingerprint=qhash, embedding_model='gemini-embedding-2',
               dimensions=768, snapshot_manifest_sha256=expected_manifest,
               snapshot_sqlite_sha256=expected_sqlite, replay_compatible=True,
               live_gemini_credentials_disabled=True, new_output_directories=True)
(Path(__file__).with_name('preflight.json')).write_text(json.dumps(summary, sort_keys=True, indent=2) + '\n',
                                                       encoding='utf-8')
print(json.dumps(summary, sort_keys=True))
