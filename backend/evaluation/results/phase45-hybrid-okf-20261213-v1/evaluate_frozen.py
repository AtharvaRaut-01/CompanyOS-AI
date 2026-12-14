"""Replay the development-only Hybrid OR controls and verify exact empty-expansion identity."""
from dataclasses import asdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Document, DocumentVersion, DocumentChunk, User, Role
from app.models.okf_graph import GraphEdge
from app.models.okf_reference import ReferenceEdge
from app.services.benchmark_embedding_cache import EmbeddingCache, embedding_config, canonical
from app.services.document_chunking import chunk_extraction
from app.services.document_extraction import extract_document
from app.services.grounded_vector_evidence import vector_citation_payload
from app.services.hybrid_okf_experiment import HybridOkfExperiment, OfflineQuery
from app.services.hybrid_retrieval_strategy import OrHybridRetrievalStrategy
from app.services.okf_concepts import SourceSnapshot, ChunkAnchor, text_digest
from app.services.okf_experimental_answer import bounded_context
from app.services.okf_experimental_catalog import DevelopmentCatalog
from app.services.okf_graph_store import persist_graph
from app.services.okf_rank_fusion import Ranking
from app.services.okf_reference_store import publish_references
from app.services.retrieval_contracts import RetrievalRequest
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db

RESULTS = Path(__file__).resolve().parents[1]
MODEL = "gemini-embedding-2"


def digest(data):
    return sha256(data).hexdigest()


def verified(cache, config, entry):
    assert config["input_sha256"] == entry["input_sha256"]
    vector = cache.get(config)
    assert vector is not None and digest(canonical(vector).encode()) == entry["vector_sha256"]
    return vector


def inputs():
    directory = RESULTS / "phase35-semantic-development-20261204"
    raw = (directory / "manifest.json").read_bytes()
    assert digest(raw) == "26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448"
    manifest = json.loads(raw)
    db = directory / "vectors.sqlite3"
    assert digest(db.read_bytes()) == manifest["sqlite_sha256"]
    cache = EmbeddingCache(db, read_only=True)
    raw_run = (RESULTS / "phase411-semantic-baseline-20261207-v1/run-or/run.json").read_bytes()
    run = json.loads(raw_run)
    assert run["configuration"]["split"] == manifest["split"] == "development"
    assert run["dataset_fingerprint"] == manifest["dataset_fingerprint"]
    assert all(q["split"] == "development" and q["status"] == "success" for q in run["results"])
    # Resolve prepared input hashes from the blinded development-only question files.
    # No combined manifest, coordinator mappings or judgments are opened.
    folder = RESULTS / "phase35-relevance-review-20261205/reviewer/questions"
    texts = {}
    for file in folder.glob("Q-*.md"):
        question = file.read_text(encoding="utf-8").split("````text", 1)[1].split("````", 1)[0].strip()
        texts[embedding_config(question, "", MODEL, "query")["input_sha256"]] = question
    queries = {}
    for entry in manifest["queries"]:
        question = texts[entry["input_sha256"]]
        config = embedding_config(question, "", MODEL, "query")
        queries[entry["question_id"]] = OfflineQuery(question, tuple(verified(cache, config, entry)))
    assert len(queries) == 60
    return run, manifest, cache, queries, digest(raw_run)


def provision(s, run, manifest, cache):
    users = {name: User(name=name, email=name+"@replay.example.test", password_hash="synthetic",
                        role=Role(name=name), is_verified=True) for name in ("admin","hr","employee")}
    s.add_all(users.values())
    s.flush()
    admin = users["admin"]
    info = {p["mapping"]["dataset_document_id"]: p["runtime_source"] for q in run["results"]
            for item in q["retrieved_evidence"] for p in item["passages"]}
    vectors = {(d["document_id"], d["ordinal"]): d for d in manifest["documents"]}
    settings = Settings(_env_file=None, DATABASE_URL=None, GEMINI_API_KEY=None,
                        DOCUMENT_CHUNK_TARGET_TOKENS=700, DOCUMENT_CHUNK_OVERLAP_TOKENS=100,
                        DOCUMENT_CHUNK_MIN_TOKENS=100, DOCUMENT_CHUNK_MAX_TOKENS=800)
    sources = []
    for mapping in run["corpus"]["mapping"]:
        name = mapping["dataset_document_id"]
        did, vid = UUID(mapping["runtime_document_id"]), UUID(mapping["runtime_version_id"])
        doc = Document(id=did, owner_id=admin.id, title=info[name]["document_title"],
                       original_filename=info[name]["original_filename"], visibility=mapping["visibility"])
        s.add(doc)
        s.flush()
        extraction = extract_document(RESULTS.parent/"datasets/enterprise_v1/documents"/(name+".txt"), "txt")
        body = extraction.text
        version = DocumentVersion(id=vid, document_id=did, version_number=int(mapping["dataset_version"]),
            content_hash=text_digest(body), storage_key="synthetic/replay/"+name, file_size=len(body),
            extracted_text=body, extraction_status="complete", embedding_status="complete",
            embedding_model=MODEL, embedding_dimensions=768)
        s.add(version)
        s.flush()
        doc.active_version_id = vid
        chunks = chunk_extraction(extraction, lambda value: len(value.split()), settings=settings)
        anchors, cursor = [], 0
        for saved, chunk in zip(mapping["chunks"], chunks, strict=True):
            assert chunk.ordinal == saved["ordinal"] and chunk.text == saved["chunk_text"]
            start = body.index(chunk.text, cursor)
            cursor = start + 1
            entry = vectors[name, chunk.ordinal]
            assert str(entry["version"]) == str(mapping["dataset_version"])
            vector = verified(cache, embedding_config(chunk.text, doc.title, MODEL), entry)
            s.add(DocumentChunk(id=UUID(saved["chunk_id"]), document_version_id=vid, ordinal=chunk.ordinal,
                embedding=vector, text=chunk.text, page_number=chunk.page_number, heading=chunk.heading,
                paragraph_number=chunk.paragraph_number, structural_metadata=chunk.structural_metadata))
            anchors.append(ChunkAnchor(saved["chunk_id"], start, start+len(chunk.text), text_digest(chunk.text)))
        s.flush()
        source = SourceSnapshot(str(did), str(vid), doc.title, doc.visibility, body, text_digest(body), tuple(anchors))
        persist_graph(s, source, user=admin)
        sources.append(source)
    for source in sources:
        publish_references(s, source, tuple(sources), user=admin)
    s.flush()
    assert len(sources) == 30 and cache.hits == 120 and not cache.writes
    for edge in (GraphEdge, ReferenceEdge):
        assert s.scalar(select(func.count()).select_from(edge)) == 0
    return DevelopmentCatalog(tuple(sources)), {name:u.id for name,u in users.items()}


def test_frozen_development_identity(reference_db):
    run, manifest, cache, queries, source_hash = inputs()
    engine, _ = reference_db
    with Session(engine) as s, s.begin():
        registry, ids = provision(s, run, manifest, cache)
    rows = [q for q in run["results"] if q["repetition"] == 1]
    assert len(rows) == len(queries) and {q["question_id"] for q in rows} == set(queries)
    measurements = []
    for row in rows:
        query = queries[row["question_id"]]
        control = OrHybridRetrievalStrategy(query, embedding_model=MODEL)
        experiment = HybridOkfExperiment(query, registry, experimental=True)
        with Session(engine) as s:
            req = RetrievalRequest(query=query.query, user=s.get(User, ids[row["role"]]))
            start = perf_counter()
            original = control.retrieve(s, request=req)
            control_ms = (perf_counter()-start)*1000
        for e, saved in zip(original.evidence, row["retrieved_evidence"], strict=True):
            passage, = saved["passages"]
            assert e.evidence_id == saved["evidence_id"] and e.rank == saved["rank"]
            assert asdict(e.score) == saved["score"] and e.text == passage["mapping"]["chunk_text"]
            assert json.loads(json.dumps(asdict(e.passages[0].source), default=str)) == passage["runtime_source"]
        with Session(engine) as s:
            req = RetrievalRequest(query=query.query, user=s.get(User, ids[row["role"]]))
            start = perf_counter()
            result = experiment.retrieve(s, request=req)
            elapsed = (perf_counter()-start)*1000
            assert result.state == "empty" and result.work["passes"][0]["state"] == "complete"
            assert result.ranking.final is result.ranking.baseline and original == result.ranking.final
            assert not result.ranking.paths and not result.ranking.origins
            supplied, prompt, size = bounded_context(result.ranking)
            assert bounded_context(Ranking(original, original)) == (supplied, prompt, size)
            assert [vector_citation_payload(e) for e in original.evidence] == [
                vector_citation_payload(e) for e in result.ranking.final.evidence]
            measurements.append(dict(control_ms=control_ms, experimental_ms=elapsed,
                paired_delta_ms=elapsed-control_ms, chunks=len(original.evidence), supplied=len(supplied)))
    def stats(key):
        data = sorted(m[key] for m in measurements)
        return dict(p50=median(data),p95=data[math.ceil(len(data)*.95)-1],maximum=max(data))
    summary = dict(status="PASS", scope="development only", saved_run_sha256=source_hash,
        documents=30, chunks=60, query_count=len(rows), verified_inputs=cache.hits, writes=cache.writes,
        contains=0, references=0, exact_matches=len(measurements), additional_chunks=0,
        unexpected_fallbacks=0, provider_calls=0, preserved_passages=sum(m["chunks"] for m in measurements),
        supplied_passages=sum(m["supplied"] for m in measurements),
        latency={key:stats(key) for key in ("control_ms","experimental_ms","paired_delta_ms")})
    with Path(os.environ["PHASE45_RESULT"]).open("x", encoding="utf8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
