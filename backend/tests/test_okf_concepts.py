from dataclasses import replace
import json

import pytest

from app.services.okf_concepts import (
    ChunkAnchor, ConceptError, SourceSnapshot, canonical_label, extract_concepts,
    text_digest, verify_concept,
    source_from_extraction,
)
from app.services.okf_serialization import parse_companyos_okf, render_okf, validate_companyos_okf

AT = '2026-12-08T00:00:00Z'


def source(text='# Device registration\nFollow ENG-201 through the API.\n', **kw):
    return SourceSnapshot('synthetic-doc', 'v1', 'Synthetic fixture', 'COMPANY',
                          text, text_digest(text), **kw)


def test_exact_offsets_chunk_anchors_and_no_inferred_definitions():
    s = source();a = s.text.index('ENG-201')
    s = replace(s, chunks=(ChunkAnchor('original-chunk', 0, len(s.text), s.text_sha256),))
    concepts = extract_concepts(s, role='employee')
    assert {(c.kind, c.normalized_label) for c in concepts} == {
        ('Section', 'device registration'), ('Identifier', 'eng-201'), ('Acronym', 'api')}
    c = next(c for c in concepts if c.kind == 'Identifier')
    assert c.mentions[0].start == a and c.mentions[0].end == a+7
    assert c.mentions[0].chunk_ids == ('original-chunk',)
    assert s.text[c.mentions[0].start:c.mentions[0].end] == c.mentions[0].quote
    verify_concept(c, s, role='employee')


@pytest.mark.parametrize('role,visibility,allowed',[
    ('employee','COMPANY',True),('employee','HR_ONLY',False),('employee','PRIVATE',False),
    ('hr','COMPANY',True),('hr','HR_ONLY',True),('hr','PRIVATE',False),
    ('admin','COMPANY',True),('admin','HR_ONLY',True),('admin','PRIVATE',True),
    ('superuser','COMPANY',False),('', 'COMPANY',False), (None,'COMPANY',False),
])
def test_role_matrix_fails_closed(role,visibility,allowed):
    s = replace(source(), visibility=visibility)
    if allowed:
        assert extract_concepts(s, role=role)
    else:
        with pytest.raises(ConceptError, match='authorized'):
            extract_concepts(s, role=role)


def test_no_cross_document_version_visibility_or_content_merging():
    s = source();first = extract_concepts(s, role='admin')
    for changed in [replace(s, document_id='different'),replace(s, version_id='v2'),
                    replace(s, visibility='PRIVATE'),source(s.text+'\nChanged context.')]:
        later = extract_concepts(changed, role='admin')
        assert {c.concept_id for c in first}.isdisjoint(c.concept_id for c in later)
        with pytest.raises(ConceptError):verify_concept(first[0], changed, role='admin')


@pytest.mark.parametrize('mutation',[
    lambda c:replace(c, label='invented'),lambda c:replace(c, concept_id='../index'),
    lambda c:replace(c, visibility='PRIVATE'),lambda c:replace(c, extractor_version='new'),
    lambda c:replace(c, mentions=(replace(c.mentions[0],quote='fabricated'),)),
    lambda c:replace(c, mentions=(replace(c.mentions[0],start=-1),)),
    lambda c:replace(c, mentions=(replace(c.mentions[0],chunk_ids=('missing',)),)),
])
def test_tampered_concepts_are_rejected_before_serialization(mutation):
    s = source();c = extract_concepts(s,role='employee')[0]
    with pytest.raises(ConceptError):render_okf(mutation(c),s,role='employee',generated_at=AT)


@pytest.mark.parametrize('changes',[
    dict(text_sha256='0'*64),dict(document_id='../escape'),dict(version_id='x/y'),
    dict(visibility='public'),dict(visibility=[]),dict(title=''),dict(text=''),
    dict(chunks=(object(),)),dict(chunks=[]),
    dict(chunks=(ChunkAnchor('wrong',0,3,'0'*64),)),
])
def test_invalid_snapshot_or_anchor_never_becomes_a_concept(changes):
    with pytest.raises(ConceptError):replace(source(),**changes)


def test_rules_keep_exact_identifiers_qualifiers_duplicates_and_unicode():
    s = source('"résumé window" means a grace period, except during audit.\r\n'
               'Use LUM-E17, not LUM-71. LUM-E17 is required. API API MUST NOT fail.\r\n')
    concepts = extract_concepts(s,role='employee')
    keys = {(c.kind,c.normalized_label):c for c in concepts}
    assert ('Defined Term','résumé window') in keys
    assert len(keys['Identifier','lum-e17'].mentions)==2
    assert ('Identifier','lum-71') in keys
    assert len(keys['Acronym','api'].mentions)==2
    assert not any(c.label in ('MUST','NOT') for c in concepts)
    for c in concepts:
        for m in c.mentions:
            assert s.text[m.start:m.end]==m.quote
    m=keys['Defined Term','résumé window'].mentions[0]
    assert 'except during audit' in s.text[m.context_start:m.context_end]


def test_code_fences_are_ignored_and_unclosed_fences_do_not_leak():
    s=source('API\n```python\nSECRET-42 SQL\n```\nENG-201\n~~~\nNEVER-99')
    assert {c.label for c in extract_concepts(s,role='employee')}=={'API','ENG-201'}


def test_empty_result_is_explicit_and_limits_fail_without_partial_results(monkeypatch):
    assert extract_concepts(source('plain lowercase prose.'),role='employee')==()
    monkeypatch.setattr('app.services.okf_concepts.MAX_CONCEPTS',1)
    with pytest.raises(ConceptError,match='limit'):extract_concepts(source('API HTTP'),role='employee')


def test_mention_and_source_size_limits_and_utf8_failure(monkeypatch):
    monkeypatch.setattr('app.services.okf_concepts.MAX_MENTIONS',2)
    with pytest.raises(ConceptError,match='limit'):extract_concepts(source('API API API'),role='employee')
    monkeypatch.setattr('app.services.okf_concepts.MAX_SOURCE_CHARACTERS',3)
    with pytest.raises(ConceptError):source('longer than allowed')
    with pytest.raises(ConceptError,match='unicode'):text_digest('\ud800')


def test_partial_chunk_is_not_claimed_as_complete_mention_provenance():
    s=source('ENG-201');s=replace(s,chunks=(ChunkAnchor('partial',0,3,text_digest('ENG')),))
    assert extract_concepts(s,role='employee')[0].mentions[0].chunk_ids==()


def test_bad_or_duplicate_chunk_ids_fail_safely():
    s=source()
    with pytest.raises(ConceptError):replace(s,chunks=(ChunkAnchor([],0,1,text_digest(s.text[:1])),))
    c=ChunkAnchor('duplicate',0,1,text_digest(s.text[:1]))
    with pytest.raises(ConceptError):replace(s,chunks=(c,c))


def test_determinism_and_profile_frontmatter_unknown_key_preservation():
    s=source();a=extract_concepts(s,role='employee');assert a==extract_concepts(s,role='employee')
    text=render_okf(a[0],s,role='employee',generated_at=AT)
    assert text==render_okf(a[0],s,role='employee',generated_at=AT)
    meta,body=parse_companyos_okf(text)
    assert meta['status']=='draft' and 'verified' not in meta
    assert meta['x-companyos-okf-version']=='0.3' and meta['sources'][0]['resource'].startswith('companyos-source:')
    meta['type']='Unknown producer type';meta['x-other']={'keep':True}
    parsed,_=parse_companyos_okf('---\n'+json.dumps(meta)+'\n---\n'+body)
    assert parsed['x-other']=={'keep':True}


def test_reauthorize_at_export_and_preserve_markdown_as_inert_evidence():
    s=replace(source('# [API](../secret.md) ``` <script>\n'),visibility='HR_ONLY')
    c=extract_concepts(s,role='hr')[0]
    with pytest.raises(ConceptError):render_okf(c,s,role='employee',generated_at=AT)
    meta,body=parse_companyos_okf(render_okf(c,s,role='hr',generated_at=AT))
    assert '````text\n' in body and '../secret.md' in body
    assert meta['x-companyos-provenance']['visibility']=='HR_ONLY'


@pytest.mark.parametrize('at',['2026-12-08','2026-12-08T00:00:00','bad','2026-13-08T00:00:00Z'])
def test_invalid_or_implicit_generation_times_rejected(at):
    s=source()
    with pytest.raises(ConceptError):render_okf(extract_concepts(s,role='employee')[0],s,role='employee',generated_at=at)


@pytest.mark.parametrize('value',[
    'type: no-frontmatter','---\n{"type":""}\n---\nbody',
    '---\n{"type":"A","type":"B"}\n---\nbody',
    '---\n{"type":"A","sources":[{}]}\n---\nbody',
    '---\n{"type":"A","x":NaN}\n---\nbody',
    '---\n{"type":"A","x":1e999}\n---\nbody',
])
def test_profile_rejects_invalid_metadata_without_general_yaml_claim(value):
    with pytest.raises(ConceptError):parse_companyos_okf(value)


def test_existing_extraction_adapter_maps_repeated_locations_exactly(tmp_path):
    from app.services.document_extraction import extract_document
    p=tmp_path/'synthetic.txt';p.write_text('API ready.\n\nAPI ready.\n\n1.2 Controls\n\nENG-201 applies.',encoding='utf-8')
    result=extract_document(p,'txt')
    s=source_from_extraction(result,document_id='sample',version_id='v1',title='Sample',visibility='COMPANY')
    api=next(c for c in extract_concepts(s,role='employee') if c.label=='API')
    assert [m.location_indices for m in api.mentions]==[(0,),(1,)]
    assert [s.locations[i].paragraph_number for i in (0,1)]==[1,2]
    out=render_okf(api,s,role='employee',generated_at=AT)
    assert validate_companyos_okf(out.replace('\n','\r\n'),s,role='employee')['type']=='Acronym'


def test_adapter_rejects_incomplete_or_misbound_structures():
    from app.services.document_extraction import ExtractionResult,ExtractedLocation
    for result in (ExtractionResult('API',(), 'needs_ocr'),
                   ExtractionResult('API',(ExtractedLocation('not present'),),'complete')):
        with pytest.raises(ConceptError):source_from_extraction(result,document_id='x',version_id='v1',title='x',visibility='COMPANY')


@pytest.mark.parametrize('mutation',[
    lambda m:m.update(status='stable'),lambda m:m['generated'].update(by='human:unapproved'),
    lambda m:m.update(verified=[{'by':'human:unapproved','at':AT}]),
    lambda m:m['x-companyos-provenance'].update(visibility='PRIVATE'),
    lambda m:m['x-companyos-provenance']['mentions'][0].update(start=999),
])
def test_profile_validator_rejects_false_approval_or_altered_provenance(mutation):
    s=source();m,b=parse_companyos_okf(render_okf(extract_concepts(s,role='employee')[0],s,role='employee',generated_at=AT))
    mutation(m)
    with pytest.raises(ConceptError):validate_companyos_okf('---\n'+json.dumps(m)+'\n---\n'+b,s,role='employee')


def test_profile_body_tamper_and_limits_fail_closed(monkeypatch):
    s=source();out=render_okf(extract_concepts(s,role='employee')[0],s,role='employee',generated_at=AT)
    with pytest.raises(ConceptError):validate_companyos_okf(out+'Invented claim',s,role='employee')
    monkeypatch.setattr('app.services.okf_serialization.MAX_OKF_CHARACTERS',10)
    with pytest.raises(ConceptError):parse_companyos_okf(out)
    with pytest.raises(ConceptError):render_okf(extract_concepts(s,role='employee')[0],s,role='employee',generated_at=AT)
