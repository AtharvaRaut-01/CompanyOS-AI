from dataclasses import replace
import uuid
import pytest
from app.services.okf_concepts import SourceSnapshot,ChunkAnchor,text_digest,ConceptError
from app.services.okf_references import detect_references,discover_references,resolve_reference,catalog_fingerprint

def snapshot(title,text,n,visibility='COMPANY'):
    return SourceSnapshot(str(uuid.UUID(int=n)),str(uuid.UUID(int=n+1000)),title,visibility,text,text_digest(text),
        (ChunkAnchor(str(uuid.UUID(int=n+2000)),0,len(text),text_digest(text)),))

def corpus(body):
    src=snapshot('Operations Guide','# Operations Guide\n'+body+'\n',1)
    dst=snapshot('Payroll Policy','# Payroll Policy\n## 3 Approval\nUse API.\n',2,'HR_ONLY')
    return src,(src,dst)

@pytest.mark.parametrize('body',[
    'See Payroll Policy.', 'Refer to Section 3 of the Payroll Policy.',
    'Consult "payroll   policy" section "Approval".',
    'Read [payroll](/api/documents/00000000-0000-0000-0000-000000000002#section-3).',
    'See document id 00000000-0000-0000-0000-000000000002 section 3.',
])
def test_supported_detection_resolution_and_exact_spans(body):
    src,cat=corpus(body);a=discover_references(src,cat)
    assert len(a)==1 and a[0].status=='resolved'
    assert src.text[a[0].reference.start:a[0].reference.end]==a[0].reference.quote
    assert a[0].target_document==cat[1].document_id
    assert a==discover_references(src,cat)

@pytest.mark.parametrize('body,status',[
    ('Payroll Policy appears in a glossary.','incidental'),
    ('See Missing Policy.','unresolved'),('See "Payroll Policy" section "Missing".','unresolved'),
    ('See "Payroll Policy" version 1.','historical'),
    ('[x](../../secret)','unsupported'),('[x](file:///etc/passwd)','unsupported'),
    ('[x](javascript:alert)','unsupported'),('[x](https://example.test/policy)','unsupported'),
    ('[x](/api/documents/00000000-0000-0000-0000-000000000002/versions/00000000-0000-0000-0000-000000009999)','historical'),
    ('See Operations Guide.','unresolved'),
])
def test_non_edges(body,status):
    src,cat=corpus(body);assert discover_references(src,cat)[0].status==status

@pytest.mark.parametrize('body',['`See Payroll Policy.`','```\nSee Payroll Policy.\n```','~~~\nSee Payroll Policy.','![x](/api/documents/00000000-0000-0000-0000-000000000002)'])
def test_code_images_and_unclosed_fences_not_followed(body):
    src,cat=corpus(body)
    assert not any(r.kind=='explicit' for r in detect_references(src,known_titles=[s.title for s in cat]))

def test_duplicate_titles_headings_similar_titles_and_no_arbitrary_root():
    src,cat=corpus('See Payroll Policy.')
    dup=snapshot('Payroll Policy','# Payroll Policy\n',3)
    assert discover_references(src,cat+(dup,))[0].status=='ambiguous'
    other=snapshot('Payroll Policies','# Payroll Policies\n',4)
    assert discover_references(src,cat+(other,))[0].status=='resolved'
    renamed=replace(cat[1],title='Payroll Guide')
    assert discover_references(src,(src,renamed))[0].reason=='missing_document'
    unbound=snapshot('Payroll Policy','# An unrelated heading\n',5)
    assert discover_references(src,(src,unbound))[0].reason=='missing_target_concept'
    src,cat=corpus('See "Payroll Policy" section "Approval".')
    duplicate=snapshot('Payroll Policy','# Payroll Policy\n## Approval\n## Approval\n',6)
    assert discover_references(src,(src,duplicate))[0].status=='ambiguous'

def test_same_document_sections_historical_and_tamper_fail_closed():
    src,cat=corpus('See Section 2.\n## 2 Review\n')
    result=discover_references(src,cat)[0]
    assert result.status=='resolved' and result.target_document==src.document_id
    with pytest.raises(ConceptError):resolve_reference(src,replace(result.reference,start=0),cat)
    assert catalog_fingerprint(cat)==catalog_fingerprint(tuple(reversed(cat)))
    with pytest.raises(ConceptError):resolve_reference(src,result.reference,cat+(cat[0],))

def test_reference_cycles_do_not_require_containment_dag():
    a=snapshot('A Guide','# A Guide\nSee B Policy.\n',1)
    b=snapshot('B Policy','# B Policy\nSee A Guide.\n',2)
    assert all(discover_references(s,(a,b))[0].status=='resolved' for s in (a,b))

def test_identifier_priority_and_missing_or_ambiguous_source_sections():
    src,cat=corpus('See document id 00000000-0000-0000-0000-000000000002.')
    dup=snapshot('Payroll Policy','# Payroll Policy\n',3)
    assert discover_references(src,cat+(dup,))[0].target_document==cat[1].document_id
    plain=snapshot('Operations Guide','See Payroll Policy.',1)
    assert discover_references(plain,(plain,cat[1]))[0].reason=='missing_unique_source_concept'
    repeated=snapshot('Operations Guide','# Operations Guide\n# Operations Guide\nSee Payroll Policy.',1)
    assert discover_references(repeated,(repeated,cat[1]))[0].reason=='missing_unique_source_concept'

def test_limits_and_no_public_integration(monkeypatch):
    import app.services.okf_references as module
    from pathlib import Path
    src,cat=corpus('See Payroll Policy.\nSee Payroll Policy.')
    monkeypatch.setattr(module,'MAX_REFERENCES',1)
    with pytest.raises(ConceptError):detect_references(src)
    root=Path(__file__).resolve().parents[1]/'app'
    assert not any('okf_reference' in p.read_text(encoding='utf-8') for d in ('routes','workers') for p in (root/d).glob('*.py'))
