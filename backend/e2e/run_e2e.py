from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url


BACKEND_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_ROOT = BACKEND_ROOT.parent / "frontend"
DATABASE_NAME_PATTERN = re.compile(r"^companyos_e2e_[0-9a-f]{12}$")
ADMIN_EMAIL = "e2e.admin@example.com"
ADMIN_PASSWORD = "E2E-Admin-Login-2026!"
HR_EMAIL = "e2e.hr@example.com"
HR_PASSWORD = "E2E-Hr-Login-2026!"
COMPANY_DOCUMENT_ID = uuid.UUID("acb9ce27-33c8-40aa-8ac4-07b9e7200001")
HR_DOCUMENT_ID = uuid.UUID("acb9ce27-33c8-40aa-8ac4-07b9e7200002")
PRIVATE_DOCUMENT_ID = uuid.UUID("acb9ce27-33c8-40aa-8ac4-07b9e7200003")


def _loopback_only_admin_url() -> URL:
    raw_url = os.environ.get("COMPANYOS_E2E_ADMIN_DATABASE_URL", "").strip()
    if not raw_url:
        raise RuntimeError(
            "Set COMPANYOS_E2E_ADMIN_DATABASE_URL to a local PostgreSQL "
            "maintenance URL for database 'postgres'. The E2E runner never "
            "falls back to the application's DATABASE_URL."
        )
    url = make_url(raw_url)
    if url.get_backend_name() != "postgresql":
        raise RuntimeError("The E2E admin URL must use PostgreSQL.")
    if url.database != "postgres":
        raise RuntimeError(
            "The E2E admin URL must target the PostgreSQL maintenance database 'postgres'."
        )
    host = (url.host or "").strip("[]").casefold()
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if not loopback:
        raise RuntimeError("E2E database creation is restricted to a local PostgreSQL server.")

    test_raw_url = os.environ.get("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL", "").strip()
    if not test_raw_url:
        raise RuntimeError(
            "Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL to anchor E2E setup to the dedicated test cluster."
        )
    try:
        test_url = make_url(test_raw_url)
    except Exception as error:
        raise RuntimeError("The dedicated PostgreSQL test URL is malformed.") from error
    admin_host = (url.host or "").strip("[]").casefold()
    test_host = (test_url.host or "").strip("[]").casefold()
    if (
        test_url.get_backend_name() != "postgresql"
        or test_url.database != "companyos_test"
        or test_host != admin_host
        or (test_url.port or 5432) != (url.port or 5432)
        or test_url.username != url.username
        or test_url.query
        or url.query
    ):
        raise RuntimeError(
            "The E2E maintenance URL must use the same local host, port, and role as the companyos_test URL."
        )
    return url


def _create_disposable_database(admin_url: URL, database_name: str) -> None:
    engine = create_engine(admin_url, pool_pre_ping=True)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            can_create = connection.scalar(
                text(
                    "SELECT rolcreatedb OR rolsuper "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            )
            if not can_create:
                raise RuntimeError(
                    "The local PostgreSQL role needs CREATEDB for the disposable E2E database."
                )
            if connection.scalar(
                text("SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname = :name)"),
                {"name": database_name},
            ):
                raise RuntimeError(
                    "The generated E2E database name already exists; refusing to reuse it."
                )
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
    finally:
        engine.dispose()


def _drop_disposable_database(admin_url: URL, database_name: str) -> None:
    if not DATABASE_NAME_PATTERN.fullmatch(database_name):
        raise RuntimeError("Refusing to drop a database without the generated E2E name.")
    engine = create_engine(admin_url, pool_pre_ping=True)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :database_name AND pid <> pg_backend_pid()"
                ),
                {"database_name": database_name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
    finally:
        engine.dispose()


def _seed_database(database_url: str) -> dict[str, str]:
    sys.path.insert(0, str(BACKEND_ROOT))
    os.environ["DATABASE_URL"] = database_url

    from sqlalchemy.orm import Session

    from app.config import get_settings
    from app.database import Base
    from app.models import Document, DocumentChunk, DocumentVersion, Role, User
    from app.services.embedding_service import EMBEDDING_DIMENSIONS
    from app.services.auth import hash_password
    import app.models  # noqa: F401

    get_settings.cache_clear()
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with Session(engine) as session:
            roles = {
                role_name: Role(name=role_name, description=f"E2E {role_name}")
                for role_name in ("admin", "hr", "employee")
            }
            session.add_all(roles.values())
            session.flush()

            admin = User(
                name="E2E Administrator",
                email=ADMIN_EMAIL,
                password_hash=hash_password(ADMIN_PASSWORD),
                role=roles["admin"],
                is_active=True,
                is_verified=True,
                must_change_password=False,
            )
            hr_user = User(
                name="E2E HR User",
                email=HR_EMAIL,
                password_hash=hash_password(HR_PASSWORD),
                role=roles["hr"],
                is_active=True,
                is_verified=True,
                must_change_password=False,
            )
            session.add_all([admin, hr_user])
            session.flush()

            fixtures = [
                (
                    COMPANY_DOCUMENT_ID,
                    "E2E Company Leave Policy",
                    "COMPANY",
                    "Employees receive 18 days of annual leave. Leave accrues on a prorated basis during probation.",
                ),
                (
                    HR_DOCUMENT_ID,
                    "E2E HR Compensation Guide",
                    "HR_ONLY",
                    "Compensation reviews are managed by Human Resources.",
                ),
                (
                    PRIVATE_DOCUMENT_ID,
                    "E2E Private Admin Notes",
                    "PRIVATE",
                    "Private administrative fixture that employees and HR must not access.",
                ),
            ]
            document_metadata: dict[str, str] = {}
            for document_id, title, visibility, excerpt in fixtures:
                version_id = uuid.uuid4()
                chunk_id = uuid.uuid4()
                document = Document(
                    id=document_id,
                    owner_id=admin.id,
                    title=title,
                    original_filename=f"{title}.txt",
                    visibility=visibility,
                    active_version_id=None,
                )
                session.add(document)
                session.flush()
                version = DocumentVersion(
                    id=version_id,
                    document_id=document_id,
                    version_number=1,
                    content_hash=hashlib.sha256(excerpt.encode()).hexdigest(),
                    storage_key=f"e2e-{uuid.uuid4().hex}.txt",
                    file_size=len(excerpt.encode()),
                    extraction_status="complete",
                    embedding_status="complete",
                    embedding_model=get_settings().GEMINI_EMBEDDING_MODEL,
                    embedding_dimensions=EMBEDDING_DIMENSIONS,
                    extracted_text=excerpt,
                    extraction_locations=[],
                )
                session.add(version)
                session.flush()
                document.active_version_id = version.id
                session.add(
                    DocumentChunk(
                        id=chunk_id,
                        document_version_id=version_id,
                        ordinal=0,
                        text=excerpt,
                        page_number=1,
                        paragraph_number=1,
                        heading=title,
                        token_count=len(excerpt.split()),
                        embedding=[1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1),
                    )
                )
                document_metadata[visibility] = ":".join(
                    (str(document_id), str(version_id), str(chunk_id))
                )
            session.commit()
            document_metadata["ADMIN_ID"] = str(admin.id)
        return document_metadata
    finally:
        engine.dispose()


def _free_local_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_api(url: str, timeout_seconds: float = 20) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.2)
    raise RuntimeError("The disposable E2E API server did not become ready.")


def _start_mocked_api(database_url: str, api_port: int):
    os.environ["DATABASE_URL"] = database_url
    os.environ["JWT_SECRET_KEY"] = "companyos-e2e-only-secret-key-32-bytes-minimum"
    os.environ["JWT_ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["CORS_ALLOWED_ORIGINS"] = '["http://127.0.0.1:5173"]'
    os.environ["CHAT_HISTORY_TOKEN_BUDGET"] = "2400"
    os.environ["CHAT_HISTORY_MAX_MESSAGES"] = "24"
    os.environ["COMPANYOS_E2E_API_URL"] = f"http://127.0.0.1:{api_port}"

    sys.path.insert(0, str(BACKEND_ROOT))
    from app.config import get_settings
    from app.routes import chat as chat_route
    from app.services.embedding_service import EMBEDDING_DIMENSIONS
    from app.services.llm_service import GroundedGeneration, LLMRateLimitError

    get_settings.cache_clear()

    def fake_general_response(message: str, *, history=()) -> str:
        return f"E2E general response: {message}"

    def fake_grounded_response(message: str, evidence, *, history=()):
        if message == "Fixture quota check":
            raise LLMRateLimitError("Synthetic quota limit")
        if message == "Fixture missing policy" or not evidence:
            return GroundedGeneration(answer="No evidence supplied.", citation_ids=[])
        first = evidence[0]
        return GroundedGeneration(
            answer=f"E2E grounded response: {first.text}",
            citation_ids=[first.source_id],
        )

    def fake_embeddings(texts, *, document_title=""):
        del document_title
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1) for _ in texts]

    chat_route.generate_response = fake_general_response
    chat_route.generate_grounded_response = fake_grounded_response
    chat_route.document_retrieval_service.embedding_service.embed_texts = fake_embeddings
    chat_route.history_token_counter.count_tokens = lambda value: len(value.split())

    import uvicorn
    from app.main import app

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=api_port,
        log_level="warning",
        access_log=False,
        proxy_headers=False,
        workers=1,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="companyos-e2e-api", daemon=True)
    thread.start()
    try:
        _wait_for_api(f"http://127.0.0.1:{api_port}/health")
    except Exception:
        server.should_exit = True
        thread.join(timeout=10)
        raise
    return server, thread


def _start_synthetic_worker():
    from app.database import SessionLocal
    from app.services.embedding_service import EMBEDDING_DIMENSIONS
    from app.workers.ingest_documents import run_worker_once

    if SessionLocal is None:
        raise RuntimeError("The disposable E2E database session factory is unavailable.")

    class SyntheticEmbeddings:
        def count_tokens(self, value: str) -> int:
            return len(value.split())

        def embed_texts(self, texts, *, document_title: str = ""):
            del document_title
            return [[0.01] * EMBEDDING_DIMENSIONS for _ in texts]

    stop_event = threading.Event()

    def run_worker():
        provider = SyntheticEmbeddings()
        while not stop_event.is_set():
            run_worker_once(embedding_service=provider)
            stop_event.wait(0.1)

    thread = threading.Thread(
        target=run_worker,
        name="companyos-e2e-ingestion-worker",
        daemon=True,
    )
    thread.start()
    return stop_event, thread


def main() -> int:
    try:
        admin_url = _loopback_only_admin_url()
    except Exception as error:
        print(f"E2E safety setup failed: {error}", file=sys.stderr)
        return 2

    database_name = f"companyos_e2e_{uuid.uuid4().hex[:12]}"
    if not DATABASE_NAME_PATTERN.fullmatch(database_name):
        print("Internal safety check rejected the generated database name.", file=sys.stderr)
        return 2

    created_database = False
    server = None
    server_thread = None
    worker_stop_event = None
    worker_thread = None
    storage_directory = None
    result_code = 1
    cleanup_failed = False
    try:
        maintenance_engine = create_engine(admin_url, pool_pre_ping=True)
        try:
            with maintenance_engine.connect() as connection:
                database_names = set(
                    connection.scalars(
                        text("SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate")
                    ).all()
                )
        finally:
            maintenance_engine.dispose()
        unexpected_databases = {
            name for name in database_names
            if name not in {"postgres", "companyos_test"}
            and not DATABASE_NAME_PATTERN.fullmatch(name)
        }
        if "companyos_test" not in database_names or unexpected_databases:
            raise RuntimeError(
                "The maintenance connection is not on the isolated CompanyOS test cluster."
            )

        _create_disposable_database(admin_url, database_name)
        created_database = True
        test_database_url = admin_url.set(database=database_name).render_as_string(
            hide_password=False
        )
        environment = os.environ.copy()
        environment["DATABASE_URL"] = test_database_url
        environment["JWT_SECRET_KEY"] = "companyos-e2e-only-secret-key-32-bytes-minimum"
        environment["GEMINI_API_KEY"] = ""
        migration = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND_ROOT,
            env=environment,
            check=False,
        )
        if migration.returncode:
            raise RuntimeError("Alembic failed to upgrade the disposable E2E database.")

        metadata = _seed_database(test_database_url)
        storage_directory = tempfile.TemporaryDirectory(prefix="companyos-e2e-storage-")
        os.environ["DOCUMENT_STORAGE_DIR"] = storage_directory.name
        api_port = _free_local_port()
        server, server_thread = _start_mocked_api(test_database_url, api_port)
        worker_stop_event, worker_thread = _start_synthetic_worker()

        browser_environment = os.environ.copy()
        browser_environment.update(
            {
                "COMPANYOS_E2E_API_URL": f"http://127.0.0.1:{api_port}",
                "E2E_ADMIN_EMAIL": ADMIN_EMAIL,
                "E2E_ADMIN_PASSWORD": ADMIN_PASSWORD,
                "E2E_HR_EMAIL": HR_EMAIL,
                "E2E_HR_PASSWORD": HR_PASSWORD,
                "E2E_COMPANY_DOCUMENT": metadata["COMPANY"],
                "E2E_HR_DOCUMENT": metadata["HR_ONLY"],
                "E2E_PRIVATE_DOCUMENT": metadata["PRIVATE"],
            }
        )
        node = shutil.which("node")
        if not node:
            raise RuntimeError("Node.js is required to run the Playwright suite.")
        playwright_cli = FRONTEND_ROOT / "node_modules" / "@playwright" / "test" / "cli.js"
        if not playwright_cli.is_file():
            raise RuntimeError("Install frontend dependencies before running E2E tests.")
        result = subprocess.run(
            [node, str(playwright_cli), "test"],
            cwd=FRONTEND_ROOT,
            env=browser_environment,
            check=False,
        )
        result_code = result.returncode
    except KeyboardInterrupt:
        print("E2E run interrupted.", file=sys.stderr)
        result_code = 130
    except Exception as error:
        print(f"E2E run failed: {type(error).__name__}: {error}", file=sys.stderr)
        result_code = 1
    finally:
        if worker_stop_event is not None:
            worker_stop_event.set()
        if worker_thread is not None:
            worker_thread.join(timeout=10)
        if server is not None:
            server.should_exit = True
        if server_thread is not None:
            server_thread.join(timeout=10)
        if storage_directory is not None:
            try:
                storage_directory.cleanup()
            except Exception as error:
                cleanup_failed = True
                print(
                    f"Could not remove temporary E2E storage: {type(error).__name__}.",
                    file=sys.stderr,
                )
        if created_database:
            try:
                _drop_disposable_database(admin_url, database_name)
                print(f"Dropped disposable database {database_name}.")
            except Exception as error:
                cleanup_failed = True
                print(
                    f"CRITICAL: could not drop disposable E2E database "
                    f"{database_name}: {type(error).__name__}.",
                    file=sys.stderr,
                )
    return 1 if cleanup_failed else result_code


if __name__ == "__main__":
    raise SystemExit(main())
