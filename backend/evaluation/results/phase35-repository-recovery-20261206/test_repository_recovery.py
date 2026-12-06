import importlib.util
from pathlib import Path
from types import SimpleNamespace
import hashlib
import os
import pytest

spec=importlib.util.spec_from_file_location('repository_preflight',Path(__file__).with_name('repository_preflight.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
BENIGN=b"warning: in the working copy of 'fixture.py', LF will be replaced by CRLF the next time Git touches it\n"

@pytest.mark.parametrize('stderr',[b'',BENIGN])
def test_success_and_fingerprint_preservation(monkeypatch,stderr):
    content=b'complete binary diff\x00fixture'
    replies=iter([SimpleNamespace(returncode=0,stdout=content,stderr=stderr),SimpleNamespace(returncode=0,stdout=content,stderr=b'')])
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**k:next(replies))
    before=dict(os.environ)
    def metadata():
        count=int(os.environ['GIT_CONFIG_COUNT'])-1
        assert os.environ[f'GIT_CONFIG_KEY_{count}']=='core.safecrlf'
        return {'tracked_diff_sha256':hashlib.sha256(content).hexdigest()}
    monkeypatch.setattr(m,'repository_metadata',metadata)
    result=m.verify()
    assert result['command_stdout_identical'] and dict(os.environ)==before
    assert len(result['recognized_warnings'])==bool(stderr)

@pytest.mark.parametrize('stderr',[b'warning: unexpected\n',BENIGN+b'warning: unexpected\n',b'error: Permission denied\n',b'fatal: bad object HEAD\n'])
def test_unexpected_mixed_permission_and_fatal_stderr_rejected(monkeypatch,stderr):
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout=b'diff',stderr=stderr))
    monkeypatch.setattr(m,'repository_metadata',lambda:pytest.fail('must stop before metadata'))
    with pytest.raises(ValueError,match='stderr'):m.verify()

def test_nonzero_status_rejected_even_with_benign_warning(monkeypatch):
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1,stdout=b'',stderr=BENIGN))
    with pytest.raises(ValueError,match='failed'):m.verify()

def test_changed_scoped_output_rejected(monkeypatch):
    replies=iter([SimpleNamespace(returncode=0,stdout=b'full',stderr=BENIGN),SimpleNamespace(returncode=0,stdout=b'truncated',stderr=b'')])
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**k:next(replies))
    with pytest.raises(ValueError,match='identical'):m.verify()

def test_scope_restored_on_exception():
    before=dict(os.environ)
    with pytest.raises(RuntimeError):
        with m.scoped_line_ending_option():raise RuntimeError('fixture')
    assert dict(os.environ)==before
