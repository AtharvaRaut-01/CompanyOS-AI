import hashlib
import json
from pathlib import Path

import pytest

from app.services.benchmark_reporting import evaluate_artifact

ROOT=Path(__file__).resolve().parents[1]
DATASET=ROOT/'evaluation/datasets/enterprise_v1/evaluation_manifest.json'


def test_v1_retains_explicit_legacy_status():
    report=evaluate_artifact(ROOT/'evaluation/results/phase24-retrieval-final/run.json',DATASET)
    assert report['provenance_integrity'].startswith('legacy')


def test_v2_runtime_hashes_and_tamper_detection(tmp_path):
    path=ROOT/'evaluation/results/phase26-deterministic-dev-v2/run.json'
    raw=json.loads(path.read_text())
    assert raw['artifact_schema_version']==2
    for doc in raw['corpus']['mapping']:
        for chunk in doc['chunks']:
            assert hashlib.sha256(chunk['chunk_text'].encode('utf-8')).hexdigest()==chunk['chunk_text_sha256']
    report=evaluate_artifact(path,DATASET)
    assert report['security']['status']=='verified_safe'
    passage=raw['results'][0]['retrieved_evidence'][0]['passages'][0]
    passage['mapping']['chunk_text']='altered text'
    changed=tmp_path/'changed.json';changed.write_text(json.dumps(raw))
    assert evaluate_artifact(changed,DATASET)['security']['status']=='unverifiable'


@pytest.mark.parametrize('corruption', ['hash', 'text_and_hash', 'missing_hash'])
def test_v2_rejects_consistently_tampered_corpus_and_result(tmp_path, corruption):
    raw = json.loads((ROOT/'evaluation/results/phase26-deterministic-dev-v2/run.json').read_text())
    mapping = raw['results'][0]['retrieved_evidence'][0]['passages'][0]['mapping']
    chunk_id = mapping['chunk_id']
    if corruption == 'hash':
        mapping['chunk_text_sha256'] = '0' * 64
    elif corruption == 'text_and_hash':
        mapping['chunk_text'] = 'Fictional replacement not in the original document.'
        mapping['chunk_text_sha256'] = hashlib.sha256(mapping['chunk_text'].encode('utf-8')).hexdigest()
    else:
        del mapping['chunk_text_sha256']
    for doc in raw['corpus']['mapping']:
        for index, chunk in enumerate(doc['chunks']):
            if chunk['chunk_id'] == chunk_id:
                doc['chunks'][index] = mapping.copy()
    for row in raw['results']:
        for candidate in row['retrieved_evidence']:
            for passage in candidate['passages']:
                if passage['mapping']['chunk_id'] == chunk_id:
                    passage['mapping'] = mapping.copy()
    path = tmp_path/'corrupted.json'
    path.write_text(json.dumps(raw), encoding='utf-8')
    assert evaluate_artifact(path, DATASET)['security']['status'] == 'unverifiable'
