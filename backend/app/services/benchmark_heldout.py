"""Explicit held-out harness boundaries. No provider, database or scoring imports.

Projection skips forbidden JSON values lexically, rather than loading and then
deleting labels. The canonical byte hash authenticates the unchanged input
against the trusted frozen protocol; no new dataset fingerprint is fabricated.
"""
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from app.services.benchmark_dataset import CorpusMetadata, SourceDocument, SourcePassageAnnotation
from app.services.benchmark_embedding_snapshot import SnapshotSpec

TRUSTED_PROTOCOL_SHA256 = '5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d'
ROOT = Path(__file__).resolve().parents[3]
COMPATIBILITY_FILES = (
    'backend/app/services/benchmark_heldout.py', 'backend/app/services/benchmark_live_provider.py',
    'backend/app/services/benchmark_snapshot_builder.py', 'backend/app/services/benchmark_runner.py',
    'backend/app/services/benchmark_reporting.py', 'backend/evaluation/build_semantic_snapshot.py',
    'backend/evaluation/run_benchmark.py', 'backend/evaluation/evaluate_benchmark.py',
    'backend/app/services/benchmark_heldout_scoring.py',
)

def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()

def implementation_hashes():
    return {name: digest(ROOT/name) for name in COMPATIBILITY_FILES}

@dataclass(frozen=True)
class ProtocolAccess:
    protocol: dict = field(repr=False)
    protocol_sha256: str
    readiness_sha256: str
    action: str

    @property
    def binding(self):
        return dict(protocol_sha256=self.protocol_sha256, readiness_sha256=self.readiness_sha256)

def authorize(*, protocol_path, expected_protocol_sha256, readiness_receipt,
              expected_readiness_sha256, explicit, action):
    if explicit is not True or action not in ('prepare', 'replay', 'score'):
        raise ValueError('explicit_test_authorization_required')
    if expected_protocol_sha256 != TRUSTED_PROTOCOL_SHA256 or digest(protocol_path) != expected_protocol_sha256:
        raise ValueError('frozen_protocol_hash_mismatch')
    protocol = json.loads(Path(protocol_path).read_text(encoding='utf-8'))
    if (protocol.get('protocol_version') != '1.0.0' or protocol.get('decision_status') != 'FROZEN'
            or protocol['shared_configuration']['embedding_model'] != 'gemini-embedding-2'
            or protocol['shared_configuration']['dimensions'] != 768):
        raise ValueError('unsupported_frozen_protocol')
    if not expected_readiness_sha256 or digest(readiness_receipt) != expected_readiness_sha256:
        raise ValueError('readiness_receipt_hash_mismatch')
    receipt = json.loads(Path(readiness_receipt).read_text(encoding='utf-8'))
    if (receipt.get('status') != 'PASS' or receipt.get('protocol_sha256') != expected_protocol_sha256
            or receipt.get('implementation_hashes') != implementation_hashes()):
        raise ValueError('implementation_readiness_mismatch')
    for group in protocol['implementation_review']['immutable_groups']:
        for name, sha in protocol['implementation_review']['current_code_groups_sha256'][group].items():
            if digest(ROOT/name) != sha:
                raise ValueError('frozen_semantic_implementation_changed')
    return ProtocolAccess(protocol, expected_protocol_sha256, expected_readiness_sha256, action)

def config_access(config, action):
    return authorize(protocol_path=config.protocol, expected_protocol_sha256=config.expected_protocol_sha256,
        readiness_receipt=config.readiness_receipt, expected_readiness_sha256=config.expected_readiness_sha256,
        explicit=getattr(config, 'authorize_test_'+('preparation' if action=='prepare' else 'replay')), action=action)

def _space(stream):
    while True:
        ch=stream.read(1)
        if not ch or ch not in b' \t\r\n':
            return ch

def _value(stream, first, capture=False):
    result=bytearray(first) if capture else None
    quoted=first==b'"'; depth=1 if first in (b'[',b'{') else 0; escaped=False
    if not first:
        raise ValueError('invalid_projected_json')
    while quoted or depth:
        ch=stream.read(1)
        if not ch:
            raise ValueError('invalid_projected_json')
        if capture: result.extend(ch)
        if quoted:
            if escaped: escaped=False
            elif ch==b'\\': escaped=True
            elif ch==b'"': quoted=False
        elif ch==b'"': quoted=True
        elif ch in (b'[',b'{'): depth+=1
        elif ch in (b']',b'}'): depth-=1
    if first not in (b'"',b'[',b'{'):
        while True:
            ch=stream.read(1)
            if not ch or ch in b' \r\n\t,}]':
                if ch in (b',',b'}',b']'): stream.seek(-1,1)
                break
            if capture: result.extend(ch)
    return bytes(result) if capture else None

def _object(stream, allowed, questions=None):
    result={}; seen=set()
    if _space(stream)!=b'{': raise ValueError('invalid_projected_json')
    while True:
        ch=_space(stream)
        if ch==b'}': return result
        if ch!=b'"': raise ValueError('invalid_projected_json')
        key=json.loads(_value(stream,ch,True))
        if key in seen: raise ValueError('duplicate_projected_key')
        seen.add(key)
        if _space(stream)!=b':': raise ValueError('invalid_projected_json')
        if key=='questions' and questions is not None:
            if _space(stream)!=b'[': raise ValueError('invalid_projected_json')
            records=[]
            while True:
                ch=_space(stream)
                if ch==b']': break
                stream.seek(-1,1)
                records.append(_object(stream, questions))
                ch=_space(stream)
                if ch==b']': break
                if ch!=b',': raise ValueError('invalid_projected_json')
            result[key]=records
        else:
            raw=_value(stream,_space(stream),key in allowed)
            if key in allowed: result[key]=json.loads(raw)
        ch=_space(stream)
        if ch==b'}': return result
        if ch!=b',': raise ValueError('invalid_projected_json')

@dataclass(frozen=True)
class RetrievalQuestion:
    question_id: str
    text: str = field(repr=False)
    split: str
    role: str | None = None
    category: str | None = None

def project_inputs(path, access, *, replay=False):
    if access.action != ('replay' if replay else 'prepare'):
        raise ValueError('wrong_projection_authorization')
    policy=access.protocol['dataset']; path=Path(path)
    if digest(path)!=policy['canonical_manifest_sha256']:
        raise ValueError('dataset_byte_hash_mismatch')
    allowed={'dataset_id','dataset_version','fingerprint','documents','splits','source_file_checksums','corpus_metadata'}
    if replay: allowed.add('sources')
    fields={'question_id','text','split'} | ({'role','category'} if replay else set())
    try:
        with path.open('rb') as stream:
            data=_object(stream,allowed,questions=fields)
        if data['fingerprint']!=policy['fingerprint'] or data['source_file_checksums']!=policy['source_file_checksums']:
            raise ValueError('dataset_metadata_mismatch')
        ids=data['splits']['test']
        if len(ids)!=140 or len(set(ids))!=140 or fingerprint(sorted(ids))!=policy['held_out_id_set_sha256'] or set(ids)&set(data['splits']['development']):
            raise ValueError('test_identity_scope_mismatch')
        all_ids=[q['question_id'] for q in data['questions']]
        if len(all_ids)!=len(set(all_ids)): raise ValueError('duplicate_question_identity')
        selected=[RetrievalQuestion(**q) for q in data['questions'] if q['question_id'] in ids]
        if len(selected)!=140 or any(q.split!='test' or not q.text.strip() for q in selected):
            raise ValueError('test_question_scope_mismatch')
        if replay and any(q.role not in ('employee','hr','admin') or not q.category for q in selected):
            raise ValueError('invalid_retrieval_context')
        documents=[SourceDocument.model_validate(d) for d in data['documents']]
        if len(documents)!=30 or len({d.document_id for d in documents})!=30:
            raise ValueError('test_corpus_scope_mismatch')
        for doc in documents:
            target=(path.parent/doc.path).resolve() if doc.path else None
            if target is None or not target.is_relative_to(path.parent.resolve()) or digest(target)!=doc.content_sha256 or data['source_file_checksums'].get(doc.path)!=doc.content_sha256:
                raise ValueError('document_input_mismatch')
        sources=[SourcePassageAnnotation.model_validate(s) for s in data.get('sources',[])]
        return SimpleNamespace(dataset_id=data['dataset_id'],dataset_version=data['dataset_version'],fingerprint=data['fingerprint'],
            corpus_metadata=CorpusMetadata.model_validate(data['corpus_metadata']),documents=documents,sources=sources,
            source_file_checksums=data['source_file_checksums'],questions=sorted(selected,key=lambda q:q.question_id))
    except (KeyError,TypeError,ValueError,OSError):
        raise ValueError('label_free_input_projection_rejected') from None

@dataclass(frozen=True,kw_only=True)
class TestSnapshotSpec:
    """Test-only view; leaves the legacy development SnapshotSpec bytes unchanged."""
    dataset_fingerprint: str
    corpus_fingerprint: str
    embedding_model: str
    documents: tuple
    queries: tuple
    implementation_fingerprints: dict
    split: str = 'test'

    def __post_init__(self):
        if self.split!='test' or len(self.documents)!=60 or len(self.queries)!=140 or self.embedding_model!='gemini-embedding-2':
            raise ValueError('invalid_test_snapshot_specification')
        validated=SnapshotSpec(dataset_fingerprint=self.dataset_fingerprint,corpus_fingerprint=self.corpus_fingerprint,
            embedding_model=self.embedding_model,documents=self.documents,queries=self.queries,implementation_fingerprints=self.implementation_fingerprints)
        for name in ('documents','queries','implementation_fingerprints'):
            object.__setattr__(self,name,getattr(validated,name))

def validate_replay_snapshot(directory, access, manifest_sha256, sqlite_sha256):
    if access.action!='replay' or not manifest_sha256 or not sqlite_sha256:
        raise ValueError('explicit_snapshot_pins_required')
    directory=Path(directory)
    if digest(directory/'manifest.json')!=manifest_sha256 or digest(directory/'vectors.sqlite3')!=sqlite_sha256:
        raise ValueError('approved_snapshot_hash_mismatch')
    binding=json.loads((directory/'preparation_binding.json').read_text())
    if binding != access.binding | dict(status='complete',manifest_sha256=manifest_sha256,sqlite_sha256=sqlite_sha256):
        raise ValueError('snapshot_preparation_binding_mismatch')

def _validate_run(raw, access):
    cfg=raw.get('configuration',{}); rows=raw.get('results',[])
    approved={s['strategy_id']:s for s in access.protocol['strategies']}
    if (raw.get('status')!='completed' or cfg.get('strategy') not in approved or cfg.get('split')!='test'
            or cfg.get('held_out_binding')!=access.binding or cfg.get('top_k')!=5 or cfg.get('mode')!='retrieval_only'
            or cfg.get('repetitions')!=1 or len(rows)!=140 or raw.get('dataset_fingerprint')!=access.protocol['dataset']['fingerprint']
            or fingerprint(sorted(cfg.get('selected_question_ids',[])))!=access.protocol['dataset']['held_out_id_set_sha256']):
        raise ValueError('incomplete_or_incompatible_test_run')
    if raw.get('configuration_fingerprint')!=fingerprint(cfg): raise ValueError('run_configuration_hash_mismatch')
    if len({r.get('question_id') for r in rows})!=140 or any(r.get('status')!='success' or r.get('repetition')!=1 or r.get('split')!='test' or r.get('strategy_id')!=cfg['strategy'] for r in rows):
        raise ValueError('failed_or_missing_test_attempts')
    expected_counts=dict(selected=140,planned=140,executed=140,success=140,failed=0,skipped=0)
    if (raw.get('counts')!=expected_counts or raw.get('disposable_database_removed') is not True
            or raw.get('conversation_rows')!=0 or raw.get('message_rows')!=0):
        raise ValueError('test_completion_or_cleanup_not_verified')
    if {r['question_id'] for r in rows}!=set(cfg['selected_question_ids']): raise ValueError('test_attempt_identity_mismatch')
    if cfg['strategy']!='exact_pgvector_cosine':
        expected=approved[cfg['strategy']]; actual=cfg.get('strategy_configuration',{})
        if any(actual.get(k)!=expected[k] for k in ('vector_depth','lexical_depth','rrf_k','weights','lexical_query_mode')):
            raise ValueError('frozen_strategy_configuration_mismatch')
    snap=cfg.get('snapshot_replay',{})
    if snap.get('document_entries')!=60 or snap.get('query_entries')!=140 or snap.get('external_embedding_requests')!=0:
        raise ValueError('test_snapshot_run_mismatch')
    return dict(strategy=cfg['strategy'],manifest_sha256=snap.get('manifest_sha256'),sqlite_sha256=snap.get('sqlite_sha256'))

def lock_raw_run(path, access):
    if access.action!='replay': raise ValueError('replay_authorization_required_to_lock')
    path=Path(path); raw=json.loads(path.read_text()); identity=_validate_run(raw,access)
    value=access.binding | identity | dict(status='locked',run_sha256=digest(path))
    with path.with_name('run.lock.json').open('x',encoding='utf-8') as stream:
        json.dump(value,stream,sort_keys=True,indent=2);stream.write('\n')
    return value

def verify_raw_locks(paths, access):
    if access.action!='score' or len(paths)!=3 or len({Path(p).resolve() for p in paths})!=3:
        raise ValueError('separate_scoring_authorization_and_three_locks_required')
    found=[]
    for path in map(Path,paths):
        if not path.is_file() or not path.with_name('run.lock.json').is_file():
            raise ValueError('three_completed_raw_run_locks_required')
        raw=json.loads(path.read_text()); identity=_validate_run(raw,access)
        expected=access.binding | identity | dict(status='locked',run_sha256=digest(path))
        if json.loads(path.with_name('run.lock.json').read_text())!=expected:
            raise ValueError('raw_run_lock_mismatch')
        found.append(identity)
    if len({x['strategy'] for x in found})!=3 or len({(x['manifest_sha256'],x['sqlite_sha256']) for x in found})!=1 or any(not x['manifest_sha256'] or not x['sqlite_sha256'] for x in found):
        raise ValueError('three_strategy_snapshot_identity_mismatch')
    return found
