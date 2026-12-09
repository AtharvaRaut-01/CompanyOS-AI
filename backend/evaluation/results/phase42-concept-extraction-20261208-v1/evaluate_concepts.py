"""Offline evaluation of the pre-existing standalone synthetic extraction fixture.

No benchmark manifest, database, provider, graph, or production hook is used.
Freeze metric definitions and input hashes before evaluating correctness.
"""
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent / 'extraction-evaluation'
sys.path.insert(0, str(ROOT / 'backend'))
for name in ('DATABASE_URL', 'GEMINI_API_KEY', 'GOOGLE_API_KEY'):
    os.environ[name] = ''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def main():
    OUT.mkdir(exist_ok=False)
    fixture = ROOT / 'backend/tests/fixtures/okf_concepts_v1.json'
    modules = ['backend/app/services/okf_concepts.py',
               'backend/app/services/okf_serialization.py',
               'backend/app/services/document_extraction.py']
    supported = ['Section', 'Defined Term', 'Identifier', 'Acronym']
    save(OUT / 'evaluation-protocol.json', dict(
        version='1.0.0', fixture_sha256=digest(fixture),
        implementation_sha256={p: digest(ROOT / p) for p in modules},
        declared_before_scoring=True,
        metric_unit='Document-scoped unique (kind, NFKC-casefold-whitespace label); micro counts across documents.',
        primary='Precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN). Zero denominators remain null.',
        secondary='Same counts restricted to the four supported types; implicit labels of those types remain in the denominator.',
        supported_types=supported, no_fuzzy_matching=True, no_score_driven_tuning=True,
        input='15 pre-existing standalone synthetic documents, through existing TXT extraction and explicit snapshot adapter.',
        gold_review='Implementation-agent authored; independent human adjudication pending.',
        provenance='Every mention exact source quote, line context, containing chunk and extracted location; revalidate each serialized draft.',
        authorization='Every document under employee/hr/admin plus unknown role; deny before extraction and export.',
        reproducibility='Fixed generation time; repeat extraction and serialization for byte equality.',
        heldout_access=False, database_access=False, provider_calls=False,
    ))
    network_attempts = []
    def audit(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo'):
            network_attempts.append(event)
            raise RuntimeError('network_forbidden_in_synthetic_evaluation')
    sys.addaudithook(audit)
    from app.services.document_extraction import extract_document
    from app.services.okf_concepts import (ChunkAnchor, ConceptError, VISIBILITY,
        canonical_label, extract_concepts, source_from_extraction, text_digest, verify_concept)
    from app.services.okf_serialization import render_okf, validate_companyos_okf
    fixture_data = json.loads(fixture.read_text(encoding='utf-8'))
    (OUT / 'synthetic-inputs').mkdir()
    (OUT / 'okf' / 'concepts').mkdir(parents=True)
    rows = []
    totals = dict(tp=0, fp=0, fn=0)
    scope_totals = dict(tp=0, fp=0, fn=0)
    by_type = {}
    checks = dict(concepts=0, mentions=0, exact_quotes=0, exact_contexts=0,
                  verified_chunk_mappings=0, verified_location_mappings=0,
                  serialized_revalidated=0, deterministic_outputs=0,
                  authorized_role_cases=0, denied_role_cases=0, denied_exports=0)
    index = []
    at = '2026-12-09T00:00:00Z'
    for document in fixture_data['documents']:
        path = OUT / 'synthetic-inputs' / (document['id'] + '.txt')
        path.write_bytes(document['text'].encode('utf-8'))
        result = extract_document(path, 'txt')
        chunks = (ChunkAnchor(document['id'] + '-chunk', 0, len(result.text), text_digest(result.text)),)
        source = source_from_extraction(result, document_id=document['id'], version_id='synthetic-v1',
                                        title=document['id'], visibility=document['visibility'], chunks=chunks)
        concepts = extract_concepts(source, role='admin')
        assert concepts == extract_concepts(source, role='admin')
        gold = {(kind, canonical_label(label)) for kind, label in document['gold']}
        predicted = {(c.kind, c.normalized_label) for c in concepts}
        tp, fp, fn = gold & predicted, predicted - gold, gold - predicted
        for key, values in [('tp', tp), ('fp', fp), ('fn', fn)]:
            totals[key] += len(values)
            scope_totals[key] += sum(kind in supported for kind, label in values)
            for kind, label in values:
                by_type.setdefault(kind, dict(tp=0, fp=0, fn=0))[key] += 1
        rows.append(dict(document_id=document['id'], gold=sorted(gold), predicted=sorted(predicted),
                         tp=sorted(tp), fp=sorted(fp), fn=sorted(fn), extracted_text_sha256=source.text_sha256))
        for role in (*VISIBILITY, 'unknown'):
            allowed = role in VISIBILITY and source.visibility in VISIBILITY[role]
            try:
                observed = extract_concepts(source, role=role)
            except ConceptError:
                assert not allowed
                checks['denied_role_cases'] += 1
                if concepts:
                    try:
                        render_okf(concepts[0], source, role=role, generated_at=at)
                    except ConceptError:
                        checks['denied_exports'] += 1
                    else:
                        raise AssertionError('unauthorized_export')
            else:
                assert allowed and observed == concepts
                checks['authorized_role_cases'] += 1
        for concept in concepts:
            checks['concepts'] += 1
            verify_concept(concept, source, role='admin')
            for mention in concept.mentions:
                checks['mentions'] += 1
                assert source.text[mention.start:mention.end] == mention.quote
                checks['exact_quotes'] += 1
                assert source.text[mention.context_start:mention.context_end] == source.text.splitlines()[mention.line_number - 1]
                checks['exact_contexts'] += 1
                assert mention.chunk_ids == (chunks[0].chunk_id,)
                checks['verified_chunk_mappings'] += 1
                assert mention.location_indices and all(source.locations[i].start <= mention.start < mention.end <= source.locations[i].end for i in mention.location_indices)
                checks['verified_location_mappings'] += 1
            rendered = render_okf(concept, source, role='admin', generated_at=at)
            metadata = validate_companyos_okf(rendered, source, role='admin')
            assert metadata['status'] == 'draft' and 'verified' not in metadata
            checks['serialized_revalidated'] += 1
            assert rendered == render_okf(concept, source, role='admin', generated_at=at)
            checks['deterministic_outputs'] += 1
            output = OUT / 'okf' / (concept.concept_id + '.md')
            with output.open('x', encoding='utf-8', newline='\n') as stream:
                stream.write(rendered)
            index.append(dict(document_id=document['id'], kind=concept.kind, label=concept.label,
                              concept=asdict(concept), path=output.relative_to(OUT).as_posix(), sha256=digest(output)))
    def metrics(counts):
        tp, fp, fn = (counts[k] for k in ('tp', 'fp', 'fn'))
        return counts | dict(precision=tp/(tp+fp) if tp+fp else None,
                             recall=tp/(tp+fn) if tp+fn else None,
                             f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)
    save(OUT / 'quality-details.json', rows)
    save(OUT / 'concept-index.json', index)
    save(OUT / 'metrics.json', dict(
        status='PASS', documents=len(rows), gold_concepts=totals['tp']+totals['fn'],
        predicted_concepts=checks['concepts'], overall=metrics(totals),
        supported_type_subset=metrics(scope_totals),
        by_type={kind: metrics(counts) for kind, counts in sorted(by_type.items())},
        provenance_and_security=checks, network_attempts=len(network_attempts),
        graph_edges_created=0, database_calls=0, provider_calls=0,
        limitations=['Agent-authored small synthetic gold set; no independent human review.',
                     'This measures candidate extraction and structural grounding, not semantic truth, retrieval or answer quality.',
                     'One verified full-document synthetic chunk per input; real production chunk alignment requires trusted anchors.']))
    save(OUT / 'artifact-manifest.json', {p.relative_to(OUT).as_posix(): digest(p)
         for p in sorted(OUT.rglob('*')) if p.is_file()})
    print(json.dumps(dict(documents=len(rows), overall=metrics(totals), checks=checks,
                          network_attempts=len(network_attempts))))


if __name__ == '__main__':
    main()
