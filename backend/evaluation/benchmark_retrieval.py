"""Reproducible exact-cosine benchmark over a disposable PostgreSQL schema.

Run from backend with DOCUMENT_RETRIEVAL_TEST_DATABASE_URL set to the dedicated
loopback companyos_test database. This tool writes only to a unique schema and
drops that schema on exit. All rows and vectors are synthetic and deterministic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import statistics
import sys
import uuid
from datetime import UTC, datetime
from math import ceil, sqrt
from pathlib import Path
from time import perf_counter_ns

if __package__ in {None, ""}:
    _backend_root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(_backend_root))
    sys.path.insert(0, str(_backend_root / "tests"))

# This runner never uses the application database or Gemini provider.
os.environ["DATABASE_URL"] = ""
os.environ["GEMINI_API_KEY"] = ""

from pgvector.sqlalchemy import Vector
from sqlalchemy import MetaData, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, joinedload

from app.database import Base
from app.models import Document, DocumentChunk, DocumentVersion, Role, User
from app.services.document_retrieval import (
    DEFAULT_TOP_K,
    DocumentRetrievalService,
    _build_retrieval_statement,
)
from app.services.embedding_service import EMBEDDING_DIMENSIONS
from postgres_test_config import create_postgres_test_schema, validate_postgres_test_url


MODEL = "deterministic-phase7-benchmark"
VISIBILITIES = ("COMPANY", "HR_ONLY", "PRIVATE")
ROLE_VISIBILITY = {
    "employee": {"COMPANY"},
    "hr": {"COMPANY", "HR_ONLY"},
    "admin": {"COMPANY", "HR_ONLY", "PRIVATE"},
}
QUERY_VECTOR = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
SYNTHETIC_NAMESPACE = uuid.UUID("75235a1a-fc81-4a27-91b6-1f82c193ae25")


class FixedEmbeddings:
    """A deterministic query embedding provider; never calls Gemini."""

    def embed_texts(self, texts, *, document_title):
        if document_title != "" or len(texts) != 1:
            raise ValueError("Unexpected benchmark embedding request.")
        return [QUERY_VECTOR.copy()]


def vector_for(index: int, visibility: str, special: bool) -> list[float]:
    if special:
        similarity = {"COMPANY": 0.98, "HR_ONLY": 0.99, "PRIVATE": 1.0}[visibility]
        return [similarity, sqrt(1.0 - similarity * similarity)] + [0.0] * (
            EMBEDDING_DIMENSIONS - 2
        )

    seed = hashlib.sha256(f"phase7:{visibility}:{index}".encode()).digest()
    vector = [0.0] * EMBEDDING_DIMENSIONS
    for slot in range(24):
        digest = hashlib.sha256(seed + slot.to_bytes(2, "big")).digest()
        coordinate = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
        vector[coordinate] += 1.0 if digest[4] & 1 else -1.0
    norm = sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


def percentile(values: list[float], fraction: float) -> float:
    return sorted(values)[ceil(fraction * len(values)) - 1]


def plan_summary(plan: dict) -> dict:
    nodes = []

    def visit(node: dict) -> None:
        nodes.append(
            {
                "node_type": node.get("Node Type"),
                "relation": node.get("Relation Name"),
                "actual_rows": node.get("Actual Rows"),
                "actual_total_time_ms": node.get("Actual Total Time"),
                "shared_hit_blocks": node.get("Shared Hit Blocks"),
                "shared_read_blocks": node.get("Shared Read Blocks"),
            }
        )
        for child in node.get("Plans", []):
            visit(child)

    visit(plan["Plan"])
    return {
        "planning_time_ms": plan.get("Planning Time"),
        "execution_time_ms": plan.get("Execution Time"),
        "nodes": nodes,
    }


def create_schema(connection, schema: str) -> None:
    connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    connection.commit()
    connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    connection.commit()
    connection.execute(text(f'SET search_path TO "{schema}", public'))
    connection.commit()
    connection.execution_options(schema_translate_map={None: schema})
    create_postgres_test_schema(connection, Base.metadata)


def add_fixture(session: Session, size: int) -> tuple[dict[str, User], dict[uuid.UUID, str]]:
    roles: dict[str, Role] = {}
    users: dict[str, User] = {}
    documents: dict[str, Document] = {}
    versions: dict[str, DocumentVersion] = {}
    for role_name in ROLE_VISIBILITY:
        role = Role(id=uuid.uuid5(SYNTHETIC_NAMESPACE, f"role:{role_name}"), name=role_name)
        user = User(
            id=uuid.uuid5(SYNTHETIC_NAMESPACE, f"user:{role_name}"),
            name=f"Synthetic {role_name.title()}",
            email=f"{role_name}@phase7.invalid",
            password_hash="unused-synthetic-benchmark",
            role=role,
            is_verified=True,
        )
        roles[role_name] = role
        users[role_name] = user
        session.add_all([role, user])

    for visibility in VISIBILITIES:
        owner_role = {"COMPANY": "employee", "HR_ONLY": "hr", "PRIVATE": "admin"}[visibility]
        document = Document(
            id=uuid.uuid5(SYNTHETIC_NAMESPACE, f"document:{visibility}"),
            owner=users[owner_role],
            title=f"Synthetic {visibility} benchmark document",
            original_filename=f"synthetic-{visibility.lower()}.txt",
            visibility=visibility,
            active_version_id=None,
        )
        version = DocumentVersion(
            id=uuid.uuid5(SYNTHETIC_NAMESPACE, f"version:{visibility}"),
            document_id=document.id,
            version_number=1,
            content_hash=hashlib.sha256(visibility.encode()).hexdigest(),
            storage_key=f"synthetic/phase7/{visibility.lower()}.txt",
            file_size=1,
            extraction_status="complete",
            embedding_status="complete",
            embedding_model=MODEL,
            embedding_dimensions=EMBEDDING_DIMENSIONS,
            extractor_version="synthetic-benchmark-v1",
        )
        documents[visibility] = document
        versions[visibility] = version
        session.add(document)
        session.flush()
        session.add(version)
        session.flush()
        document.active_version_id = version.id

    session.commit()
    chunk_table = DocumentChunk.__table__
    counts = {visibility: 0 for visibility in VISIBILITIES}
    visibility_by_chunk: dict[uuid.UUID, str] = {}
    batch: list[dict] = []
    for index in range(size):
        visibility = VISIBILITIES[index % len(VISIBILITIES)]
        ordinal = counts[visibility]
        counts[visibility] += 1
        chunk_id = uuid.uuid5(SYNTHETIC_NAMESPACE, f"chunk:{size}:{visibility}:{ordinal}")
        batch.append(
            {
                "id": chunk_id,
                "document_version_id": versions[visibility].id,
                "ordinal": ordinal,
                "text": f"Synthetic benchmark chunk {index} in {visibility} visibility.",
                "page_number": None,
                "paragraph_number": None,
                "heading": None,
                "structural_metadata": {},
                "token_count": 8,
                "embedding": vector_for(ordinal, visibility, ordinal == 0),
            }
        )
        visibility_by_chunk[chunk_id] = visibility
        if len(batch) >= 250:
            session.execute(chunk_table.insert(), batch)
            batch.clear()
    if batch:
        session.execute(chunk_table.insert(), batch)
    session.commit()
    session.execute(text("ANALYZE document_chunks"))
    session.execute(text("ANALYZE document_versions"))
    session.execute(text("ANALYZE documents"))
    session.commit()
    return users, visibility_by_chunk


def explain_query(connection, user: User, top_k: int) -> dict:
    statement = _build_retrieval_statement(user, QUERY_VECTOR, top_k, MODEL)
    compiled = statement.compile(
        dialect=postgresql.dialect(),
        compile_kwargs={"render_postcompile": True},
    )
    sql = compiled.string
    params = dict(compiled.params)
    vector_key = next(
        key for key, bind in compiled.binds.items()
        if key in params and isinstance(bind.type, Vector)
    )
    vector_processor = Vector(EMBEDDING_DIMENSIONS).bind_processor(postgresql.dialect())
    params[vector_key] = vector_processor(QUERY_VECTOR) if vector_processor else str(QUERY_VECTOR)
    sql = re.sub(
        rf"%\({re.escape(vector_key)}\)s",
        f"%({vector_key})s::vector",
        sql,
        count=1,
    )
    row = connection.exec_driver_sql(
        f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", params
    ).scalar_one()
    if isinstance(row, str):
        row = json.loads(row)
    return row[0]


def run_size(session: Session, connection, size: int, *, warmup: int, iterations: int, top_k: int) -> list[dict]:
    users, visibility_by_chunk = add_fixture(session, size)
    service = DocumentRetrievalService(FixedEmbeddings(), top_k=top_k, embedding_model=MODEL)
    output = []
    for role_name, user in users.items():
        statement = _build_retrieval_statement(user, QUERY_VECTOR, top_k, MODEL)
        plan = explain_query(connection, user, top_k)
        service_samples: list[float] = []
        sql_samples: list[float] = []
        last_results = []
        for sample_index in range(warmup + iterations):
            started = perf_counter_ns()
            last_results = service.retrieve(
                session,
                query="synthetic deterministic benchmark query",
                user=user,
            )
            service_ms = (perf_counter_ns() - started) / 1_000_000

            started = perf_counter_ns()
            session.execute(statement).mappings().all()
            sql_ms = (perf_counter_ns() - started) / 1_000_000
            if sample_index >= warmup:
                service_samples.append(service_ms)
                sql_samples.append(sql_ms)

        returned_visibilities = [
            visibility_by_chunk[result.source.chunk_id] for result in last_results
        ]
        unauthorized = sum(
            visibility not in ROLE_VISIBILITY[role_name]
            for visibility in returned_visibilities
        )
        if unauthorized:
            raise AssertionError(f"{role_name} received an unauthorized synthetic chunk")
        if len(last_results) != min(top_k, sum(
            1 for visibility in visibility_by_chunk.values()
            if visibility in ROLE_VISIBILITY[role_name]
        )):
            raise AssertionError(f"Unexpected result count for {role_name}")
        expected_best_visibility = {"employee": "COMPANY", "hr": "HR_ONLY", "admin": "PRIVATE"}[role_name]
        if returned_visibilities and returned_visibilities[0] != expected_best_visibility:
            raise AssertionError(f"Nearest visible synthetic chunk mismatch for {role_name}")

        output.append(
            {
                "corpus_size": size,
                "role": role_name,
                "top_k": top_k,
                "authorized_candidate_count": sum(
                    visibility in ROLE_VISIBILITY[role_name]
                    for visibility in visibility_by_chunk.values()
                ),
                "returned_count": len(last_results),
                "unauthorized_return_count": unauthorized,
                "warmup_iterations": warmup,
                "measured_iterations": iterations,
                "application_service_latency_ms": {
                    "p50": statistics.median(service_samples),
                    "p95": percentile(service_samples, 0.95),
                },
                "sql_client_round_trip_latency_ms": {
                    "p50": statistics.median(sql_samples),
                    "p95": percentile(sql_samples, 0.95),
                },
                "postgres_explain_analyze": plan_summary(plan),
                "execution_plan": plan,
            }
        )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL"),
        help="Dedicated loopback companyos_test URL (or DOCUMENT_RETRIEVAL_TEST_DATABASE_URL).",
    )
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 1_000, 10_000, 50_000])
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if any(size < 3 for size in args.sizes) or args.warmup < 0 or args.iterations < 1:
        parser.error("sizes must be >= 3, warmup >= 0, and iterations >= 1")
    test_url = validate_postgres_test_url(args.database_url)

    from sqlalchemy import create_engine

    engine = create_engine(test_url)
    connection = engine.connect()
    result = {
        "schemas_created": [],
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "logical_cpus": os.cpu_count(),
            "postgresql_version": connection.scalar(
                text("SELECT current_setting('server_version')")
            ),
            "pgvector_version": connection.scalar(
                text(
                    "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
                )
            ),
        },
        "strategy": "exact_pgvector_cosine",
        "embedding_model": MODEL,
        "dimensions": EMBEDDING_DIMENSIONS,
        "query_vector_seed": "fixed unit vector e0",
        "top_k": args.top_k,
        "warmup": args.warmup,
        "iterations": args.iterations,
        "synthetic_data_only": True,
        "observations": [],
    }
    created_schemas: list[str] = []
    session = None
    try:
        for size in args.sizes:
            schema = f"phase7_bench_{uuid.uuid4().hex}"
            created_schemas.append(schema)
            result["schemas_created"].append(schema)
            create_schema(connection, schema)
            session = Session(connection, expire_on_commit=False)
            try:
                result["observations"].extend(
                    run_size(
                        session,
                        connection,
                        size,
                        warmup=args.warmup,
                        iterations=args.iterations,
                        top_k=args.top_k,
                    )
                )
            finally:
                session.close()
                session = None
            connection.rollback()
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            connection.commit()
            created_schemas.remove(schema)
            print(
                json.dumps(
                    [
                        {key: value for key, value in row.items() if key != "execution_plan"}
                        for row in result["observations"][-3:]
                    ],
                    sort_keys=True,
                ),
                flush=True,
            )
        output = args.output or (
            Path(__file__).resolve().parent
            / "results"
            / f"phase7_retrieval_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps({"result_file": str(output), "schemas_cleaned": True}))
    finally:
        if session is not None:
            session.close()
        for schema in created_schemas:
            connection.rollback()
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            connection.commit()
        connection.close()
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
