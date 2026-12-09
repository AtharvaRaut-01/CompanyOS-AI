from dataclasses import replace
import math
import pytest
from app.services.okf_concepts import SourceSnapshot,ChunkAnchor,text_digest,extract_concepts,ConceptError
from app.services.okf_semantic import EmbeddingSpec,CandidateConfig,make_embedding,pool_concept,vector_hash,normalize,dedicated_input

SPEC=EmbeddingSpec('fixture','gemini-embedding-2','fixture-v1')
def vec(a=1,b=0):return (a,b)+tuple(0.0 for _ in range(766))
def source():
    text='API first.\nAPI second longer.\n'
    a=ChunkAnchor('a',0,10,text_digest(text[:10]));b=ChunkAnchor('b',11,len(text)-1,text_digest(text[11:-1]))
    return SourceSnapshot('doc','v1','Sample','COMPANY',text,text_digest(text),(a,b))
def test_single_mean_coverage_l2_and_reproducibility():
    s=source();c=extract_concepts(s,role='admin')[0]
    entries={a.chunk_id:make_embedding(s,a,vec(1,0) if a.chunk_id=='a' else vec(0,1),SPEC) for a in s.chunks}
    single=pool_concept(s,c,entries,spec=SPEC,method='single')
    mean=pool_concept(s,c,entries,spec=SPEC,method='mean')
    weighted=pool_concept(s,c,entries,spec=SPEC,method='coverage')
    assert single.vector[:2]==(1,0) and math.isclose(mean.vector[0],2**-.5,rel_tol=1e-6)
    assert mean.vector==weighted.vector and math.isclose(math.hypot(*mean.vector),1,rel_tol=1e-6)
    assert mean==pool_concept(s,c,entries,spec=SPEC)
    assert mean.fingerprint!=single.fingerprint

def test_coverage_weights_and_duplicates_overlap_never_repeat_content():
    s=source();whole=ChunkAnchor('all',0,len(s.text),s.text_sha256)
    s=replace(s,chunks=(whole,*s.chunks,ChunkAnchor('duplicate',0,len(s.text),s.text_sha256)))
    c=extract_concepts(s,role='admin')[0];entries={a.chunk_id:make_embedding(s,a,vec(),SPEC) for a in s.chunks}
    p=pool_concept(s,c,entries,spec=SPEC,method='coverage')
    assert len(p.dependencies)==1 and len(p.skipped)==3 and p.dependencies[0]['weight']==6

def test_weighted_pool_uses_verified_unique_mention_coverage():
    text='API\nAPI API\n';a=ChunkAnchor('a',0,3,text_digest('API'));b=ChunkAnchor('b',4,11,text_digest('API API'))
    s=SourceSnapshot('doc','v1','Sample','COMPANY',text,text_digest(text),(a,b));c=extract_concepts(s,role='admin')[0]
    entries={'a':make_embedding(s,a,vec(),SPEC),'b':make_embedding(s,b,vec(0,1),SPEC)}
    p=pool_concept(s,c,entries,spec=SPEC,method='coverage')
    assert [d['weight'] for d in p.dependencies]==[3,6] and math.isclose(p.vector[1]/p.vector[0],2,rel_tol=1e-6)

@pytest.mark.parametrize('bad',[None,(),(0,)*768,(math.nan,)*768,(math.inf,)*768,(1e300,)*768,(True,)*768])
def test_bad_vectors_rejected(bad):
    with pytest.raises(ConceptError):normalize(bad)

@pytest.mark.parametrize('change',[{'dimensions':4},{'model':'other'},{'input_format':'other'},{'stage':'query'},{'revision':''}])
def test_incompatible_config_rejected(change):
    with pytest.raises(ConceptError):replace(SPEC,**change)

def test_missing_mixed_format_and_cancelled_inputs_fail():
    s=source();c=extract_concepts(s,role='admin')[0]
    a,b=s.chunks;entries={'a':make_embedding(s,a,vec(),SPEC),'b':make_embedding(s,b,vec(-1,0),SPEC)}
    with pytest.raises(ConceptError):pool_concept(s,c,{},spec=SPEC)
    with pytest.raises(ConceptError):pool_concept(s,c,entries,spec=SPEC)
    entries['b']=replace(entries['b'],spec=replace(SPEC,revision='other'))
    with pytest.raises(ConceptError):pool_concept(s,c,entries,spec=SPEC)
    entries['b']=replace(entries['b'],spec=SPEC,input_hash='0'*64)
    with pytest.raises(ConceptError):pool_concept(s,c,entries,spec=SPEC)

@pytest.mark.parametrize('args',[(0,.5,1),(2,math.nan,1),(2,1.1,1),(2,.5,3),(True,.5,1)])
def test_bounded_explicit_candidate_settings(args):
    with pytest.raises(ConceptError):CandidateConfig(*args)

def test_dedicated_input_is_original_evidence_not_summary():
    text='# Policy\n## Review\nAPI MUST NOT bypass approval.\n'
    s=SourceSnapshot('doc','v1','Policy','COMPANY',text,text_digest(text));concept=next(c for c in extract_concepts(s,role='admin') if c.label=='Review')
    prepared=dedicated_input(s,concept)
    assert prepared.startswith('title: Review | text: ') and 'Policy > Review' in prepared and '## Review' in prepared
    assert vector_hash(vec(.1,.2))==vector_hash(tuple(float(x) for x in vec(.1,.2)))

def test_dedicated_identifier_never_claims_an_unverified_section_path():
    text='Refer to ENG-201.\n';s=SourceSnapshot('doc','v1','Sample','COMPANY',text,text_digest(text))
    concept=extract_concepts(s,role='admin')[0]
    assert 'Verified section path: unavailable' in dedicated_input(s,concept)
    assert 'Refer to ENG-201.' in dedicated_input(s,concept)
