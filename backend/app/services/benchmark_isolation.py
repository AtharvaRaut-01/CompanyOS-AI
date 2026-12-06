"""Own a new disposable Docker database. Never accepts an application URL."""
from contextlib import contextmanager
import json
import re
import secrets
import subprocess
import time
import uuid

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

IMAGE = 'pgvector/pgvector:pg18-trixie'


class IsolationError(RuntimeError):
    pass


def docker(*args):
    try:
        result = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        raise IsolationError('docker_unavailable') from None
    if result.returncode:
        raise IsolationError('docker_operation_failed')
    return result.stdout.strip()


@contextmanager
def disposable_database():
    """No existing container/volume is accepted; cleanup uses the returned ID only."""
    owner = uuid.uuid4().hex
    name = 'companyos-benchmark-' + owner
    password = secrets.token_hex(24)
    container = docker('run', '--detach', '--rm', '--pull=never', '--name', name,
                       '--label', 'companyos.benchmark.owner=' + owner,
                       '--tmpfs', '/var/lib/postgresql',
                       '-e', 'POSTGRES_DB=companyos_benchmark', '-e', 'POSTGRES_USER=benchmark_runner',
                       '-e', 'POSTGRES_PASSWORD=' + password, '-p', '127.0.0.1::5432', IMAGE)
    if not re.fullmatch('[a-f0-9]{64}', container):
        raise IsolationError('invalid_created_container_id')
    engine = None
    try:
        info = json.loads(docker('inspect', container))[0]
        if info['Config']['Labels'].get('companyos.benchmark.owner') != owner or info['Name'] != '/' + name:
            raise IsolationError('container_ownership_mismatch')
        bindings = info['NetworkSettings']['Ports']['5432/tcp']
        if len(bindings) != 1 or bindings[0]['HostIp'] != '127.0.0.1':
            raise IsolationError('unsafe_port_binding')
        for _ in range(60):
            try:
                docker('exec', container, 'pg_isready', '-h', '127.0.0.1', '-U', 'benchmark_runner', '-d', 'companyos_benchmark')
                break
            except IsolationError:
                time.sleep(.25)
        else:
            raise IsolationError('database_not_ready')
        engine = create_engine(URL.create('postgresql+psycopg', username='benchmark_runner', password=password,
                                          host='127.0.0.1', port=int(bindings[0]['HostPort']), database='companyos_benchmark'))
        with engine.begin() as conn:
            if conn.execute(text('SELECT current_database(), current_user')).one() != ('companyos_benchmark', 'benchmark_runner'):
                raise IsolationError('database_identity_mismatch')
            if conn.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema NOT IN ('pg_catalog','information_schema')")):
                raise IsolationError('database_not_empty')
            conn.execute(text('CREATE EXTENSION vector'))
        yield engine, dict(isolation='owned-disposable-container', image=IMAGE, image_id=info['Image'])
    finally:
        if engine is not None:
            engine.dispose()
        # Only this invocation's newly created container ID; no name/volume enumeration.
        docker('rm', '--force', container)
