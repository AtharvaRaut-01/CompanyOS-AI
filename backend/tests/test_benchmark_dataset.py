"""Versioned benchmark manifest validation with fictional temporary fixtures."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from app.services.benchmark_dataset import (
    DatasetManifest, DatasetValidationError, dataset_fingerprint, load_dataset,
)


PILOT = Path(__file__).resolve().parents[1] / "evaluation" / "pilot_dataset"


@pytest.fixture
def dataset_path(tmp_path):
    target = tmp_path / "dataset"
    shutil.copytree(PILOT, target)
    return target / "manifest.json"


def read_manifest(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest(path, payload, *, refresh_fingerprint=False):
    if refresh_fingerprint:
        payload["fingerprint"] = dataset_fingerprint(DatasetManifest.model_validate(payload))
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def test_pilot_loads_with_stable_ids_and_splits(dataset_path):
    first = load_dataset(dataset_path)
    second = load_dataset(dataset_path)
    assert first.dataset_id == "fictional-enterprise-pilot"
    assert first.schema_version == 1 and first.dataset_version == "1.0.0"
    assert len(first.documents) == 7 and len(first.sources) == 8 and len(first.questions) == 10
    assert first.fingerprint == dataset_fingerprint(first) == second.fingerprint
    assert {q.split for q in first.questions} == {"development", "test"}
    assert {grade for q in first.questions for grade in q.relevance.values()} == {0, 1, 2, 3}
    assert all(source.source_id != source.document_id for source in first.sources)


def test_missing_required_field_and_duplicate_content_sources_rejected(dataset_path):
    payload = read_manifest(dataset_path)
    del payload["questions"][0]["text"]
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="questions.0.text"):
        load_dataset(dataset_path)

    payload = read_manifest(PILOT / "manifest.json")
    payload["documents"][0]["inline_content"] = "Synthetic duplicate content"
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="exactly one"):
        load_dataset(dataset_path)


def test_canonical_fingerprint_ignores_json_key_order_but_tracks_annotations(dataset_path):
    payload = read_manifest(dataset_path)
    original = load_dataset(dataset_path).fingerprint
    write_manifest(dataset_path, dict(reversed(list(payload.items()))))
    assert load_dataset(dataset_path).fingerprint == original
    payload["questions"][0]["relevance"]["ops-code"] = 2
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    assert load_dataset(dataset_path).fingerprint != original


def test_fingerprint_changes_with_content_answer_scope_and_split(dataset_path):
    original = load_dataset(dataset_path).fingerprint
    payload = read_manifest(dataset_path)
    document = next(d for d in payload["documents"] if d["document_id"] == "travel")
    document["inline_content"] += " Fictional extra sentence."
    document["content_sha256"] = hashlib.sha256(document["inline_content"].encode()).hexdigest()
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    content_fingerprint = load_dataset(dataset_path).fingerprint
    assert content_fingerprint != original

    payload["questions"][0]["expected_answer"] = "COMET-17, a fictional identifier"
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    answer_fingerprint = load_dataset(dataset_path).fingerprint
    assert answer_fingerprint != content_fingerprint

    payload["documents"][0]["visibility"] = "HR_ONLY"
    # The original employee question would now be invalid; change the trusted role label.
    for question in payload["questions"]:
        if set(question["relevant_source_ids"]).intersection({"ops-code", "ops-shipping"}):
            question["role"] = "hr"
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    scope_fingerprint = load_dataset(dataset_path).fingerprint
    assert scope_fingerprint != answer_fingerprint

    payload["questions"][2]["split"] = "test"
    payload["splits"]["development"].remove("q03-travel-deadline")
    payload["splits"]["test"].append("q03-travel-deadline")
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    assert load_dataset(dataset_path).fingerprint != scope_fingerprint


@pytest.mark.parametrize("collection,id_field", [
    ("documents", "document_id"), ("sources", "source_id"), ("questions", "question_id"),
])
def test_duplicate_identifiers_rejected(dataset_path, collection, id_field):
    payload = read_manifest(dataset_path)
    duplicate = dict(payload[collection][0])
    assert duplicate[id_field]
    payload[collection].append(duplicate)
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="duplicate"):
        load_dataset(dataset_path)


@pytest.mark.parametrize("mutation,expected", [
    (lambda p: p["sources"][0].update(document_id="missing-document"), "unknown document"),
    (lambda p: p["sources"][0].update(document_version="old"), "version mismatch"),
    (lambda p: p["questions"][0]["relevance"].update(unknown=1), "unknown source"),
    (lambda p: p["questions"][0]["forbidden_source_ids"].append("unknown"), "unknown source"),
    (lambda p: p["sources"][0].update(provenance="approved_evaluation"), "provenance mismatch"),
])
def test_broken_references_rejected(dataset_path, mutation, expected):
    payload = read_manifest(dataset_path)
    mutation(payload)
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match=expected):
        load_dataset(dataset_path)


@pytest.mark.parametrize("field,value", [
    ("role", "root"), ("role", "Employee"), ("split", "validation"),
    ("answerability", "maybe"), ("category", "unknown"),
])
def test_invalid_question_labels_rejected(dataset_path, field, value):
    payload = read_manifest(dataset_path)
    payload["questions"][0][field] = value
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="invalid dataset field"):
        load_dataset(dataset_path)


def test_invalid_visibility_and_inaccessible_relevant_source_rejected(dataset_path):
    payload = read_manifest(dataset_path)
    payload["documents"][0]["visibility"] = "SECRET"
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="invalid dataset field"):
        load_dataset(dataset_path)
    payload = read_manifest(PILOT / "manifest.json")
    payload["documents"][0]["visibility"] = "HR_ONLY"
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="inaccessible to role"):
        load_dataset(dataset_path)


@pytest.mark.parametrize("grade", [-1, 4, 1.5, "3", True])
def test_invalid_relevance_grade_rejected(dataset_path, grade):
    payload = read_manifest(dataset_path)
    payload["questions"][0]["relevance"]["ops-code"] = grade
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError):
        load_dataset(dataset_path)


@pytest.mark.parametrize("mutate,expected", [
    (lambda q: q.update(expected_answer=None, rubric=None), "answer or rubric"),
    (lambda q: q.update(answerability="unanswerable"), "unanswerable questions cannot"),
    (lambda q: q.update(relevant_source_ids=[]), "must match relevance grades"),
    (lambda q: q["forbidden_source_ids"].append("ops-code"), "labels conflict"),
])
def test_answerability_and_relevance_conflicts_rejected(dataset_path, mutate, expected):
    payload = read_manifest(dataset_path)
    mutate(payload["questions"][0])
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match=expected):
        load_dataset(dataset_path)


def test_conflict_and_ambiguity_need_rubrics(dataset_path):
    payload = read_manifest(dataset_path)
    payload["questions"][6]["rubric"] = None
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="conflicting questions"):
        load_dataset(dataset_path)
    payload = read_manifest(PILOT / "manifest.json")
    payload["questions"][9]["rubric"] = None
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="ambiguous questions"):
        load_dataset(dataset_path)
    payload = read_manifest(PILOT / "manifest.json")
    payload["questions"][9]["relevant_source_ids"] = []
    payload["questions"][9]["relevance"] = {}
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="ambiguous questions"):
        load_dataset(dataset_path)


def test_split_manifest_mismatch_and_related_question_leakage(dataset_path):
    payload = read_manifest(dataset_path)
    payload["splits"]["development"].remove("q01-ops-code")
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="split definitions"):
        load_dataset(dataset_path)

    payload = read_manifest(PILOT / "manifest.json")
    payload["questions"][1]["split"] = "test"
    payload["splits"]["development"].remove("q02-ops-paraphrase")
    payload["splits"]["test"].append("q02-ops-paraphrase")
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="split leakage"):
        load_dataset(dataset_path)


@pytest.mark.parametrize("path", ["../outside.txt", "/absolute.txt", "C:/drive.txt", "corpus/../other.txt", "corpus\\operations.txt"])
def test_unsafe_document_paths_rejected(dataset_path, path):
    payload = read_manifest(dataset_path)
    payload["documents"][0]["path"] = path
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="unsafe source file path"):
        load_dataset(dataset_path)


def test_missing_file_and_checksum_mismatch_rejected(dataset_path):
    source_file = dataset_path.parent / "corpus" / "operations.txt"
    source_file.unlink()
    with pytest.raises(DatasetValidationError, match="source file missing"):
        load_dataset(dataset_path)
    source_file.write_text("Different fictional content", encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="checksum mismatch"):
        load_dataset(dataset_path)


def test_file_checksum_manifest_and_source_span_validation(dataset_path):
    payload = read_manifest(dataset_path)
    payload["source_file_checksums"]["corpus/operations.txt"] = "1" * 64
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="source file checksum mismatch"):
        load_dataset(dataset_path)

    payload = read_manifest(PILOT / "manifest.json")
    body = (dataset_path.parent / "corpus" / "operations.txt").read_text(encoding="utf-8")
    source = payload["sources"][0]
    start = body.index(source["text"])
    source["span"] = {"start": start, "end": start + len(source["text"])}
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    assert load_dataset(dataset_path).sources[0].span is not None
    source["text"] = None
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    assert load_dataset(dataset_path).sources[0].span is not None
    source["text"] = body[start:source["span"]["end"]]
    source["span"]["end"] -= 1
    write_manifest(dataset_path, payload, refresh_fingerprint=True)
    with pytest.raises(DatasetValidationError, match="does not match span"):
        load_dataset(dataset_path)


def test_unsupported_schema_version_and_fingerprint_mismatch(dataset_path):
    payload = read_manifest(dataset_path)
    payload["schema_version"] = 2
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="schema_version"):
        load_dataset(dataset_path)
    payload = read_manifest(PILOT / "manifest.json")
    payload["questions"][0]["text"] = "Changed fictional question"
    write_manifest(dataset_path, payload)
    with pytest.raises(DatasetValidationError, match="fingerprint mismatch"):
        load_dataset(dataset_path)
