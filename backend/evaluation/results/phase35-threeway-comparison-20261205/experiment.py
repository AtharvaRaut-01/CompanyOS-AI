"""Local bounded three-way experiment; invokes existing CLI and evaluator."""
from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

BACKEND = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)
for name in ('DATABASE_URL', 'GEMINI_API_KEY', 'GOOGLE_API_KEY'):
    os.environ[name] = ''
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from app.services import benchmark_runner as runner
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider, SnapshotError

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
DATASET = Path('evaluation/datasets/enterprise_v1/evaluation_manifest.json')
SNAPSHOT = Path('evaluation/results/phase35-semantic-development-20261204')
FINGERPRINT = '99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a'
MANIFEST = '26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448'
SQLITE = 'b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'
RUNS = {'vector': 'exact_pgvector_cosine', 'and': 'hybrid_vector_lexical_rrf',
        'or': 'hybrid_vector_lexical_or_rrf_v1'}
def run_path(label):
    return Path('evaluation/results') / f'phase35-threeway-{label}-20261205'
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def write(name, value):
    (OUT/name).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')
def stable(row):
    return [[(p['mapping']['dataset_document_id'],p['mapping']['dataset_version'],p['mapping']['ordinal'])
             for p in e['passages']] for e in row['retrieved_evidence']]

assert digest(SNAPSHOT/'manifest.json') == MANIFEST
assert digest(SNAPSHOT/'vectors.sqlite3') == SQLITE
assert digest(Path('evaluation/cache/gemini-embeddings.sqlite3')) == '6a62650c26efab09f95ba2b31eadd112cbeb64573d02a4cb74045e3ab5b2fc0e'
preserve = [DATASET, *SNAPSHOT.iterdir(), Path('evaluation/cache/gemini-embeddings.sqlite3')]
for directory in ('phase35-semantic-vector-20261204','phase35-semantic-hybrid-20261204',
                  'phase35-semantic-vector-20261204-evaluation','phase35-semantic-hybrid-20261204-evaluation',
                  'phase35-semantic-comparison-20261204'):
    preserve.extend(p for p in (BASE/directory).iterdir() if p.is_file())
preserved = {str(p):digest(p) for p in preserve}
write('preserved-before.json',preserved)
dataset=load_dataset(DATASET)
assert dataset.fingerprint == FINGERPRINT
cfg=runner.BatchConfig(dataset=DATASET,expected_fingerprint=FINGERPRINT,output=run_path('vector'),
                       provider='semantic-snapshot-v1',embedding_snapshot=SNAPSHOT,snapshot_model='gemini-embedding-2')
selected=runner.select_questions(dataset,cfg)
assert len(selected)==60 and all(q.split=='development' for q in selected)
plan=runner.build_snapshot_plan(dataset,selected,DATASET,'gemini-embedding-2')
compatible=runner.snapshot_replay_spec(SNAPSHOT,plan.spec)
assert dict(compatible.implementation_fingerprints) == {
    **plan.spec.implementation_fingerprints,
    'benchmark_runner.py':'0d55058e6a0203d97b7fa6a5679bb86ad24a5b3aa828a4d338d35d42255430f6'}
replay=SnapshotReplayProvider(SNAPSHOT,spec=compatible)
replay.verify_unchanged()
assert replay.document_count==replay.query_count==60
qhash=runner.fingerprint([asdict(item) for item in plan.spec.queries])
assert qhash=='dbed7967292b094ba14050fac350f8bf4a5630e270bbe855e863a7b44eac5f96'
build=json.loads((SNAPSHOT/'build-report.json').read_text())
assert build['status']=='complete' and build['dimensions']==768 and build['embedding_model']=='gemini-embedding-2'
assert build['validated_documents']==build['validated_queries']==60
for label in RUNS:
    assert not run_path(label).exists() and not Path(str(run_path(label))+'-evaluation').exists()
url=os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL']
assert make_url(url).port==55432
engine=create_engine(url,connect_args={'connect_timeout':5})
with engine.connect() as connection:
    assert connection.scalar(text('SELECT current_database()'))=='companyos_test'
    extension=connection.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
engine.dispose()
write('preflight.json',dict(status='PASS',selected_questions=60,dataset_fingerprint=FINGERPRINT,
    corpus_fingerprint=plan.spec.corpus_fingerprint,question_set_fingerprint=qhash,
    snapshot_manifest_sha256=MANIFEST,snapshot_sqlite_sha256=SQLITE,
    exact_legacy_pin_verified=True,pgvector=extension,live_credentials_disabled=True,
    implementation_fingerprints=dict(plan.spec.implementation_fingerprints)))
print('Preflight PASS',flush=True)
exits={}
for label,strategy in RUNS.items():
    args=[sys.executable,'evaluation/run_benchmark.py','--dataset',str(DATASET),
          '--expected-fingerprint',FINGERPRINT,'--output',str(run_path(label)),
          '--split','development','--strategy',strategy,'--provider','semantic-snapshot-v1',
          '--embedding-snapshot',str(SNAPSHOT),'--snapshot-model','gemini-embedding-2',
          '--mode','retrieval_only','--top-k','5','--repetitions','1']
    if label!='vector':
        args+=['--hybrid-vector-depth','20','--hybrid-lexical-depth','20','--hybrid-rrf-k','60']
    (OUT/f'{label}-command.txt').write_text(subprocess.list2cmdline(args)+'\n')
    started=perf_counter()
    with (OUT/f'{label}.log').open('w') as log:
        process=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT)
    exits[label]=dict(exit_code=process.returncode,wall_seconds=perf_counter()-started)
    write('exits.json',exits)
    assert process.returncode==0, f'{label} CLI failed'
    artifact=json.loads((run_path(label)/'run.json').read_text())
    assert artifact['status']=='completed' and artifact['counts']['success']==60
    assert artifact['counts']['failed']==artifact['counts']['skipped']==0
    assert artifact['disposable_database_removed']
    assert artifact['configuration_fingerprint']==runner.fingerprint(artifact['configuration'])
    assert digest(SNAPSHOT/'manifest.json')==MANIFEST and digest(SNAPSHOT/'vectors.sqlite3')==SQLITE
    if label in ('vector','and'):
        original=BASE/('phase35-semantic-vector-20261204' if label=='vector' else 'phase35-semantic-hybrid-20261204')/'run.json'
        prior=json.loads(original.read_text())
        current_rows={r['question_id']:r for r in artifact['results']}
        prior_rows={r['question_id']:r for r in prior['results']}
        assert current_rows.keys()==prior_rows.keys()
        assert all(stable(current_rows[q])==stable(prior_rows[q]) for q in prior_rows), f'{label} historical mismatch'
        write(f'{label}-reproduction.json',dict(status='PASS',ordered_stable_rankings_reproduced=60))
    print(f'{label} run PASS: 60/60',flush=True)
    args=[sys.executable,'-m','evaluation.evaluate_benchmark','--run',str(run_path(label)/'run.json'),
          '--dataset',str(DATASET),'--output',str(run_path(label))+'-evaluation']
    (OUT/f'{label}-evaluation-command.txt').write_text(subprocess.list2cmdline(args)+'\n')
    with (OUT/f'{label}-evaluation.log').open('w') as log:
        process=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT)
    exits[label]['evaluation_exit']=process.returncode
    write('exits.json',exits)
    assert process.returncode==0
    report=json.loads((Path(str(run_path(label))+'-evaluation')/'evaluation.json').read_text())
    assert report['security']['status']=='verified_safe'
    print(f'{label} evaluation PASS',flush=True)
assert all(digest(Path(path))==value for path,value in preserved.items())
write('preservation.json',dict(status='PASS',preserved_files=len(preserved)))
print('All three runs and evaluations PASS; historical artifacts unchanged',flush=True)
