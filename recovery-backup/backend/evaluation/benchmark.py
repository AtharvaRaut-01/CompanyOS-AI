"""Single-client warm-cache benchmark of the production authorized query."""
import os
import platform
import sys
import uuid
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from sqlalchemy import create_engine, event, insert, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from postgres_test_config import validate_postgres_test_url, create_postgres_test_schema
from test_rag_evaluation import _FixtureEmbeddings, _deterministic_vector
from app.database import Base
from app.models import Document, DocumentVersion, DocumentChunk, User, Role
from app.services.document_retrieval import DocumentRetrievalService


def benchmark():
    engine = create_engine(validate_postgres_test_url(os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL")))
    schema = "benchmark_" + uuid.uuid4().hex
    with engine.connect() as conn, conn.begin() as tx:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        conn.execution_options(schema_translate_map={None: schema})
        create_postgres_test_schema(conn, Base.metadata)
        print(platform.machine(), os.cpu_count(), conn.execute(text("select version(), extversion from pg_extension where extname='vector'")).one())
        with Session(conn) as db:
            employee = User(role=Role(name="employee"), name="Benchmark", email="bench@example.invalid", password_hash="unused", is_verified=True)
            db.add(employee)
            db.flush()
            service = DocumentRetrievalService(_FixtureEmbeddings(), embedding_model="benchmark")
            previous = 0
            for count in (10, 100, 500):
                for idx in range(previous, count):
                    doc = Document(owner=employee, title=f"Fixture {idx}", original_filename="text.txt",
                                   visibility="COMPANY" if idx % 4 else "PRIVATE")
                    version = DocumentVersion(document=doc, version_number=1, content_hash="0"*64,
                        file_size=64, storage_key=uuid.uuid4().hex, extraction_status="complete",
                        embedding_status="complete", embedding_dimensions=768, embedding_model="benchmark")
                    doc.active_version = version
                    db.add(doc)
                    db.flush()
                    rows = []
                    for ordinal in range(10):
                        passage = f"Depot {idx} protocol {ordinal} requires a blue label."
                        rows.append(dict(document_version_id=version.id, ordinal=ordinal, text=passage, embedding=_deterministic_vector(passage)))
                    db.execute(insert(DocumentChunk), rows)
                previous = count
                for table in ("documents", "document_versions", "document_chunks"):
                    conn.execute(text(f'ANALYZE "{schema}".{table}'))
                timings, hash_ms = [], []
                captured = []
                def capture(connection, cursor, statement, parameters, context, many):
                    if "<=>" in statement:
                        captured[:] = [statement, parameters]
                event.listen(conn, "before_cursor_execute", capture)
                for i in range(31):
                    query = f"Depot {i % count} protocol {i % 10}"
                    start = perf_counter()
                    _deterministic_vector(query)
                    hash_ms.append((perf_counter()-start)*1000)
                    start = perf_counter()
                    results = service.retrieve(db, query=query, user=employee)
                    if i:
                        timings.append((perf_counter()-start)*1000)
                event.remove(conn, "before_cursor_execute", capture)
                plan = conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) "+captured[0], captured[1]).scalar()[0]["Plan"]
                def nodes(node):
                    yield node["Node Type"]
                    for child in node.get("Plans", []):
                        yield from nodes(child)
                size = conn.scalar(text("select pg_total_relation_size(to_regclass(:name))"), {"name": schema+".document_chunks"})
                print(count, count*10, size, round(median(timings),2), round(sorted(timings)[ceil(len(timings)*.95)-1],2),
                      round(median(hash_ms),3), sum(len(x.text.split()) for x in results), list(nodes(plan)))
        tx.rollback()


if __name__ == "__main__":
    benchmark()
