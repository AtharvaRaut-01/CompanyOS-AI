"""Keep the local development database and telemetry sink out of test runs."""
import os

# Applied before test modules import app.database (which constructs its engine).
# PostgreSQL integration tests use DOCUMENT_RETRIEVAL_TEST_DATABASE_URL explicitly.
os.environ['DATABASE_URL'] = ''
os.environ['METRICS_PERSISTENCE_ENABLED'] = 'false'
