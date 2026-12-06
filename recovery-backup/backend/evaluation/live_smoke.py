"""Run only with explicit approval and an explicitly supplied process key."""
import os
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

from google import genai
from google.genai import types
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from postgres_test_config import create_postgres_test_schema, validate_postgres_test_url


def main():
    if sys.argv[1:] != ["--approved-four-calls"]:
        raise SystemExit("Explicit four-call approval required.")
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise SystemExit("No process key supplied. Zero requests.")
    url = validate_postgres_test_url(os.environ.get("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL"))
    os.environ.update(DATABASE_URL="", GEMINI_MODEL="gemini-3.5-flash-lite", GEMINI_EMBEDDING_MODEL="gemini-embedding-2")
    from app.config import Settings
    from app.database import Base
    from app.models import Document, DocumentVersion, DocumentChunk, User, Role
    from app.services.document_retrieval import DocumentRetrievalService
    from app.services.embedding_service import GeminiEmbeddingService
    from app.services.llm_service import generate_grounded_response, GroundedEvidence

    attempts = 0
    def budget(request):
        nonlocal attempts
        if attempts >= 4 or request.url.host != "generativelanguage.googleapis.com":
            raise RuntimeError("Smoke request budget or destination rejected")
        attempts += 1

    options = types.HttpOptions(timeout=30000, retry_options=types.HttpRetryOptions(attempts=1),
        client_args={"follow_redirects": False, "trust_env": False, "event_hooks": {"request": [budget]}})
    engine = create_engine(url, hide_parameters=True)
    schema = "smoke_" + uuid.uuid4().hex
    fact = "The fictional Marigold crate goes to depot Elm on Tuesday."
    question = "Which depot receives the Marigold crate?"
    with engine.connect() as conn, conn.begin() as tx:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        conn.execution_options(schema_translate_map={None: schema})
        create_postgres_test_schema(conn, Base.metadata)
        with Session(conn) as session, genai.Client(api_key=key, vertexai=False, http_options=options) as client:
            provider = GeminiEmbeddingService(settings=Settings(_env_file=None, DOCUMENT_EMBEDDING_MAX_RETRIES=0), client=client)
            vector, = provider.embed_texts([fact], document_title="Marigold")
            user = User(name="Fixture", email="demo@example.invalid", role=Role(name="employee"), password_hash="unused", is_verified=True)
            for visibility in ("COMPANY", "PRIVATE"):
                doc = Document(title="Marigold", original_filename="demo.txt", owner=user, visibility=visibility)
                version = DocumentVersion(document=doc, version_number=1, content_hash="0"*64, storage_key=uuid.uuid4().hex,
                    file_size=64, extraction_status="complete", embedding_status="complete", embedding_model="gemini-embedding-2", embedding_dimensions=768)
                chunk = DocumentChunk(ordinal=0, text=fact if visibility=="COMPANY" else "Private synthetic marker", embedding=vector)
                version.chunks.append(chunk)
                doc.active_version = version
                session.add(doc)
                session.flush()
                if visibility == "COMPANY":
                    allowed_id = chunk.id
            hits = DocumentRetrievalService(provider).retrieve(session, query=question, user=user)
            if [hit.source.chunk_id for hit in hits] != [allowed_id]:
                raise RuntimeError("Source isolation check failed")
            evidence = [GroundedEvidence(str(allowed_id), "Marigold", hits[0].text, None, 1, None)]
            with patch("app.services.llm_service._get_client", return_value=client):
                answer = generate_grounded_response(question, evidence)
                missing = generate_grounded_response("What is the crate's weight?", evidence)
            if answer.citation_ids != [str(allowed_id)] or "elm" not in answer.answer.casefold() or missing.citation_ids:
                raise RuntimeError("Citation, fixture fact or abstention check failed")
            print("Supported answer:", answer.answer, "\nMissing-fact answer:", missing.answer)
        tx.rollback()
    print("HTTP attempts:", attempts)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Smoke failed: " + type(exc).__name__) from None
