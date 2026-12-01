"""Corpus-specific checks complement the existing schema validator."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from app.services.benchmark_dataset import load_dataset, dataset_fingerprint, DatasetValidationError
from app.services.document_extraction import extract_document

ROOT = Path(__file__).resolve().parents[1] / 'evaluation/datasets/enterprise_v1'


def test_inventory_checksums_fingerprint_and_classifications():
    corpus = load_dataset(ROOT / 'manifest.json')
    assert len(corpus.documents) == 30 and len(corpus.sources) == 180
    assert Counter(d.visibility for d in corpus.documents) == {'COMPANY':20,'HR_ONLY':6,'PRIVATE':4}
    assert corpus.fingerprint == dataset_fingerprint(corpus)
    assert len(corpus.questions) == 2
    for document in corpus.documents:
        assert hashlib.sha256((ROOT/document.path).read_bytes()).hexdigest() == document.content_sha256


def test_every_annotation_matches_complete_extraction_and_location():
    corpus = load_dataset(ROOT / 'manifest.json')
    results = {}
    for document in corpus.documents:
        result = extract_document(ROOT/document.path, document.format)
        assert result.status == 'complete' and result.locations
        results[document.document_id] = result
    for source in corpus.sources:
        assert source.text in results[source.document_id].text
        assert source.location['section'] in range(1,7)
        assert source.document_version == '2'
    words = sum(len(result.text.split()) for result in results.values())
    assert 25000 <= words <= 40000


def test_fact_register_matches_sources_and_cross_references():
    corpus = load_dataset(ROOT / 'manifest.json')
    sources = {s.source_id:s for s in corpus.sources}
    documents = {d.document_id:d for d in corpus.documents}
    facts = json.loads((ROOT/'authoring/facts.json').read_text())['facts']
    assert len(facts) == len({f['fact_id'] for f in facts}) == 180
    for fact in facts:
        assert fact['document_id'] in documents
        assert fact['document_version'] == documents[fact['document_id']].version
        assert fact['statement'] in sources[fact['source_ids'][0]].text
        assert all(target in documents for target in fact['relationships'])


def test_authoring_and_archived_files_cannot_enter_ingestible_inventory():
    corpus = load_dataset(ROOT / 'manifest.json')
    paths = {d.path for d in corpus.documents}
    assert all(path.startswith('documents/') for path in paths)
    assert not any('authoring' in path or 'archive' in path for path in paths)
    lifecycle = json.loads((ROOT/'authoring/lifecycle.json').read_text())
    for old in lifecycle['historical']:
        assert old['path'] not in paths
        assert hashlib.sha256((ROOT/old['path']).read_bytes()).hexdigest() == old['sha256']


def test_invalid_document_reference_rejected(tmp_path):
    import shutil
    shutil.copytree(ROOT/'documents',tmp_path/'documents')
    payload=json.loads((ROOT/'manifest.json').read_text())
    payload['sources'][0]['document_id']='missing-document'
    path=tmp_path/'manifest.json'
    path.write_text(json.dumps(payload),encoding='utf-8')
    with pytest.raises(DatasetValidationError,match='unknown document'):
        load_dataset(path)
