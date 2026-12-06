import pytest

from app.services.benchmark_dataset import SourcePassageAnnotation, TextSpan
from app.services.benchmark_mapping import MappingError, align, map_document, normalized


def source(sid='s', text='alpha beta gamma delta', **kwargs):
    return SourcePassageAnnotation(source_id=sid, document_id='doc', document_version='2',
                                   text=text, location={}, provenance='synthetic', **kwargs)


def mapping(body, sources, chunks):
    return map_document(document_id='doc', version='2', original=body, extracted=body,
                        sources=sources, chunks=[{'chunk_id': str(i), 'text': text} for i, text in enumerate(chunks)])


def test_exact_and_whitespace_alignment():
    assert normalized(' alpha\n beta  ') == 'alpha beta'
    span = align('prefix alpha beta suffix', 'alpha\n\nbeta')
    assert (span.status, span.start, span.end) == ('mapped', 7, 17)


def test_partial_overlaps_union_without_double_counting():
    result = mapping('alpha beta gamma delta', [source()], ['alpha beta gamma', 'beta gamma delta'])
    assert all(not c['source_overlaps'][0]['complete_source_coverage'] for c in result['chunks'])
    assert result['sources']['s']['complete_corpus_coverage']
    assert result['sources']['s']['corpus_coverage'] == 1


def test_one_chunk_can_cover_multiple_overlapping_sources():
    result = mapping('alpha beta gamma delta', [source(), source('short', 'beta gamma')], ['alpha beta gamma delta'])
    assert len(result['chunks'][0]['source_overlaps']) == 2
    assert all(x['complete_source_coverage'] for x in result['chunks'][0]['source_overlaps'])


def test_trivial_overlap_is_partial_not_complete():
    result = mapping('alpha beta gamma delta', [source()], ['alpha'])
    overlap = result['chunks'][0]['source_overlaps'][0]
    assert overlap['source_coverage'] < .3 and not overlap['complete_source_coverage']


def test_repeated_source_and_chunk_are_ambiguous():
    result = mapping('alpha beta alpha beta', [source(text='alpha beta')], ['alpha beta'])
    assert result['sources']['s']['status'] == 'ambiguous'
    assert result['chunks'][0]['alignment']['status'] == 'ambiguous'
    assert not result['chunks'][0]['source_overlaps']


def test_verified_span_disambiguates_repeated_source():
    result = mapping('alpha beta alpha beta', [source(text='alpha beta', span=TextSpan(start=11, end=21))], ['beta alpha beta'])
    assert result['sources']['s']['start'] == 11
    assert result['sources']['s']['complete_corpus_coverage']


@pytest.mark.parametrize('field,value', [('document_id', 'other'), ('document_version', '3'), ('provenance', 'approved_evaluation')])
def test_invalid_source_identity_fails_closed(field, value):
    bad = source().model_copy(update={field: value})
    with pytest.raises(MappingError, match='identity'):
        mapping('alpha beta gamma delta', [bad], ['alpha'])


def test_unmapped_source_and_chunk_are_reported():
    result = mapping('alpha beta', [source()], ['missing'])
    assert result['sources']['s']['status'] == 'unmapped'
    assert result['chunks'][0]['alignment']['status'] == 'unmapped'


def test_changed_extraction_is_not_semantically_aligned():
    with pytest.raises(MappingError, match='extraction'):
        map_document(document_id='doc', version='2', original='alpha', extracted='ALPHA', sources=[], chunks=[])
