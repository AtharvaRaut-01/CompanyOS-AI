"""Keep the local development database out of test runs."""
import os

# Applied before test modules import app.database (which constructs its engine).
# PostgreSQL integration tests use DOCUMENT_RETRIEVAL_TEST_DATABASE_URL explicitly.
os.environ['DATABASE_URL'] = ''
