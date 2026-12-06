import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services import benchmark_isolation as isolation


def test_owned_loopback_container_is_only_cleanup_target(monkeypatch):
    monkeypatch.setattr(isolation.uuid, 'uuid4', lambda: SimpleNamespace(hex='ownership'))
    container = 'a' * 64
    calls = []

    def docker(*args):
        calls.append(args)
        if args[0] == 'run':
            return container
        if args[0] == 'inspect':
            return json.dumps([{'Config': {'Labels': {'companyos.benchmark.owner': 'ownership'}},
                'Name': '/companyos-benchmark-ownership', 'Image': 'image-sha',
                'NetworkSettings': {'Ports': {'5432/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '54321'}]}}}])
        return ''

    monkeypatch.setattr(isolation, 'docker', docker)
    engine = Mock()
    from unittest.mock import MagicMock
    connection = Mock()
    connection.execute.return_value.one.return_value = ('companyos_benchmark', 'benchmark_runner')
    connection.scalar.return_value = 0
    engine.begin.return_value = MagicMock()
    engine.begin.return_value.__enter__.return_value = connection
    create = Mock(return_value=engine)
    monkeypatch.setattr(isolation, 'create_engine', create)
    monkeypatch.setenv('DATABASE_URL', 'do-not-use-application-url')
    with isolation.disposable_database() as (actual, metadata):
        assert actual is engine and metadata['isolation'] == 'owned-disposable-container'
    assert calls[-1] == ('rm', '--force', container)
    assert '127.0.0.1::5432' in calls[0] and '--tmpfs' in calls[0] and '--pull=never' in calls[0]
    assert create.call_args.args[0].database == 'companyos_benchmark'
    assert create.call_args.args[0].host == '127.0.0.1'
    engine.dispose.assert_called_once()


def test_existing_database_connection_cannot_be_supplied():
    with pytest.raises(TypeError):
        with isolation.disposable_database('postgresql://application'):
            pass


def test_docker_error_message_is_sanitized(monkeypatch):
    monkeypatch.setattr(isolation.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout='', stderr='private-key-canary'))
    with pytest.raises(isolation.IsolationError) as error:
        isolation.docker('version')
    assert 'private-key-canary' not in str(error.value)
