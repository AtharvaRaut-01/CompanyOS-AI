"""OKF v0.3 producer profile. JSON mappings are a YAML 1.2 core-schema subset.

No general YAML consumer, bundle graph, file writer or access-control service.
Serialization verifies against the caller's current authorized source snapshot.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
import json
import math
import re
from urllib.parse import quote

from app.services.okf_concepts import Concept, ConceptError, SourceSnapshot, extract_concepts, verify_concept

OKF_VERSION = '0.3'
SPEC_COMMIT = '527e81aff55992be21507e97004286789126f88c'
MAX_OKF_CHARACTERS = 4_000_000


def _timestamp(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)', value):
        raise ConceptError('explicit_rfc3339_generation_time_required')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ConceptError('invalid_generation_time') from None
    if parsed.utcoffset() is None:
        raise ConceptError('explicit_rfc3339_generation_time_required')
    return value


def source_resource(source: SourceSnapshot) -> str:
    return 'companyos-source:/documents/'+quote(source.document_id, safe='')+'/versions/'+quote(source.version_id, safe='')


def render_okf(concept: Concept, source: SourceSnapshot, *, role: str, generated_at: str) -> str:
    """Render one draft; structural verification never asserts human/fact approval."""
    verify_concept(concept, source, role=role)
    at = _timestamp(generated_at)
    source_id = 'source-'+source.text_sha256[:16]
    metadata = dict(type=concept.kind, title=concept.label, status='draft',
                    sources=[dict(id=source_id, resource=source_resource(source), title=source.title)],
                    generated=dict(by='companyos-concept-extractor/'+concept.extractor_version, at=at),
                    **{'x-companyos-okf-version': OKF_VERSION,
                       'x-companyos-spec-commit': SPEC_COMMIT,
                       'x-companyos-concept-id': concept.concept_id,
                       'x-companyos-provenance': dict(document_id=source.document_id, version_id=source.version_id,
                           extracted_text_sha256=source.text_sha256, visibility=source.visibility,
                           offset_unit='unicode-codepoint', offset_end='exclusive',
                           locations=[asdict(location) for location in source.locations],
                           mentions=[asdict(m) for m in concept.mentions]),
                       'x-companyos-review': 'unverified deterministic candidate; no semantic or human approval'})
    body = ['# Original-source evidence', '', 'Candidate mentions and verbatim line context; not an inferred definition.', '']
    size = 0
    for mention in concept.mentions:
        context = source.text[mention.context_start:mention.context_end]
        size += len(context) + 200
        if size > MAX_OKF_CHARACTERS:
            raise ConceptError('serialized_concept_limit_exceeded')
        # Fence untrusted Markdown/HTML/links; never mint concept-to-concept links.
        fence = '`' * max(3, 1+max((len(m[0]) for m in re.finditer(r'`+', context)), default=0))
        body += [fence+'text', context, fence, f'Original source, line {mention.line_number}.[^{source_id}]', '']
    body += [f'[^{source_id}]: Versioned source recorded in frontmatter; offsets refer to extracted text.', '']
    result = '---\n'+json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False)+'\n---\n'+'\n'.join(body)
    if len(result) > MAX_OKF_CHARACTERS:
        raise ConceptError('serialized_concept_limit_exceeded')
    return result


def parse_companyos_okf(value: str) -> tuple[dict, str]:
    """Read this producer's JSON-frontmatter subset, retaining extension keys.

    Intentionally not an OKF-wide YAML parser/validator. Unknown concept types
    and metadata keys are retained; source entries must still have resource.
    """
    if not isinstance(value, str) or len(value) > MAX_OKF_CHARACTERS:
        raise ConceptError('invalid_profile_frontmatter')
    value = value.replace('\r\n', '\n')
    if not value.startswith('---\n') or '\n---\n' not in value[4:]:
        raise ConceptError('invalid_profile_frontmatter')
    front, body = value[4:].split('\n---\n', 1)
    def unique(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise ConceptError('duplicate_frontmatter_key')
            result[key] = item
        return result
    def finite(value):
        result = float(value)
        if not math.isfinite(result):
            raise ConceptError('nonfinite_metadata')
        return result
    try:
        metadata = json.loads(front, object_pairs_hook=unique, parse_float=finite,
                              parse_constant=lambda _: (_ for _ in ()).throw(ConceptError('nonfinite_metadata')))
    except (ValueError, TypeError, RecursionError):
        raise ConceptError('invalid_profile_frontmatter') from None
    if not isinstance(metadata, dict) or not isinstance(metadata.get('type'), str) or not metadata['type'].strip():
        raise ConceptError('nonempty_concept_type_required')
    if 'sources' in metadata:
        if not isinstance(metadata['sources'], list) or any(not isinstance(s, dict) or not isinstance(s.get('resource'), str) or not s['resource'].strip() for s in metadata['sources']):
            raise ConceptError('source_resource_required')
    return metadata, body


def validate_companyos_okf(value: str, source: SourceSnapshot, *, role: str) -> dict:
    """Verify our emitted profile against a CURRENT trusted source, not arbitrary OKF.

    Retains unknown extensions but does not accept added approval/lifecycle claims
    or altered evidence. A successful check is structural, not factual approval.
    """
    metadata, body = parse_companyos_okf(value)
    cid = metadata.get('x-companyos-concept-id')
    generated = metadata.get('generated')
    if not isinstance(generated, dict):
        raise ConceptError('profile_generation_required')
    candidates = extract_concepts(source, role=role)
    concept = next((c for c in candidates if c.concept_id == cid), None)
    if concept is None:
        raise ConceptError('profile_source_mismatch')
    expected, expected_body = parse_companyos_okf(render_okf(concept, source, role=role,
                                                           generated_at=generated.get('at')))
    if any(metadata.get(k) != v for k, v in expected.items()) or body != expected_body:
        raise ConceptError('profile_evidence_mismatch')
    # These are valid general OKF features, but this draft-only producer never emits them.
    if any(k in metadata for k in ('verified', 'stale_after', 'superseded_by', 'computation', 'executor', 'attester')):
        raise ConceptError('unsupported_profile_claim')
    return metadata
