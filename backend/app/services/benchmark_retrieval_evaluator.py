"""Conservative per-query evaluation of verified original source coverage."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping, Sequence

from app.services.benchmark_dataset import EvaluationQuestion, SourceDocument, SourcePassageAnnotation
from app.services.benchmark_metrics import RankingMetrics, ranking_metrics

VISIBILITY = {'employee': {'COMPANY'}, 'hr': {'COMPANY', 'HR_ONLY'},
              'admin': {'COMPANY', 'HR_ONLY', 'PRIVATE'}}


@dataclass(frozen=True)
class PerQueryEvaluation:
    question_id: str
    strategy_id: str
    role: str
    category: str
    answerability: str
    outcome: str
    k: int
    candidate_count: int
    known_relevant_sources: int
    complete_relevant_sources: tuple[str, ...]
    partial_relevant_sources: tuple[str, ...]
    known_relevant_recall_at_k: float | None
    essential_source_coverage: float | None
    all_essential_sources_retrieved: bool | None
    fact_coverage: None
    candidate_metrics: RankingMetrics | None
    supplied_complete_sources: tuple[str, ...]
    supplied_partial_sources: tuple[str, ...]
    forbidden_retrieved: tuple[str, ...]
    inaccessible_retrieved: tuple[str, ...]
    forbidden_supplied: tuple[str, ...]
    inaccessible_supplied: tuple[str, ...]
    unverifiable_retrieved: tuple[str, ...]
    unverifiable_supplied: tuple[str, ...]
    security_status: str
    mapping_status: str
    undefined_reasons: tuple[str, ...]


def _coverage(candidates: Sequence[Mapping], source_ids: set[str], provenance: Mapping[str, tuple[str, str]]) -> tuple[set[str], set[str], set[str]]:
    spans: dict[str, list[tuple[int, int]]] = {sid: [] for sid in source_ids}
    sizes: dict[str, int] = {}
    unknown: set[str] = set()
    for candidate in candidates:
        eid = candidate.get('evidence_id', '<missing>')
        passages = candidate.get('passages')
        if not isinstance(passages, list) or not passages:
            unknown.add(eid)
            continue
        for passage in passages:
            raw, mapping = passage.get('runtime_source', {}), passage.get('mapping', {})
            if not mapping or mapping.get('runtime_document_id') != str(raw.get('document_id')) or mapping.get('runtime_version_id') != str(raw.get('document_version_id')) or mapping.get('alignment', {}).get('status') != 'mapped':
                unknown.add(eid)
                continue
            for overlap in mapping.get('source_overlaps', []):
                sid = overlap.get('source_id')
                if sid not in provenance or provenance[sid] != (mapping.get('dataset_document_id'), mapping.get('dataset_version')):
                    unknown.add(eid)
                    continue
                if sid not in source_ids:
                    continue
                start, end, size = overlap.get('overlap_start'), overlap.get('overlap_end'), overlap.get('source_characters')
                if not all(type(x) is int for x in (start, end, size)) or not 0 <= start < end or size < end-start:
                    unknown.add(eid)
                    continue
                if sid in sizes and sizes[sid] != size:
                    unknown.add(eid)
                    continue
                sizes[sid] = size
                spans[sid].append((start, end))
    complete, partial = set(), set()
    for sid, intervals in spans.items():
        if not intervals:
            continue
        covered, right = 0, -1
        first_start = min(start for start, _ in intervals)
        for start, end in sorted(intervals):
            covered += max(0, end-max(start, right))
            right = max(right, end)
        if covered == sizes[sid] and right-first_start == sizes[sid]:
            complete.add(sid)
        else:
            partial.add(sid)
    return complete, partial, unknown


def evaluate_query(*, question: EvaluationQuestion, row: Mapping,
                   documents: Sequence[SourceDocument], sources: Sequence[SourcePassageAnnotation],
                   k: int, supplied_evidence_ids: Sequence[str] | None = None,
                   essential_source_ids: Sequence[str] | None = None) -> PerQueryEvaluation:
    """K counts retrieved candidates. Fact alternatives are not inferred from prose."""
    if type(k) is not int or k < 1:
        raise ValueError('invalid_candidate_cutoff')
    docs = {d.document_id: d for d in documents}
    source_map = {s.source_id: s for s in sources}
    provenance = {s.source_id: (s.document_id, s.document_version) for s in sources}
    if len(docs) != len(documents) or len(source_map) != len(sources):
        raise ValueError('duplicate_dataset_identity')
    known = {sid for sid, grade in question.relevance.items() if grade >= 2}
    if known != set(question.relevant_source_ids) or known-set(source_map):
        raise ValueError('invalid_question_judgments')
    outcome = row.get('outcome', 'failed')
    if row.get('status') != 'success':
        return PerQueryEvaluation(question.question_id, row.get('strategy_id', '<unknown>'), question.role,
            question.category, question.answerability, 'failed', k, 0, len(known), (), (), None, None,
            None, None, None, (), (), (), (), (), (), (), (), 'unverifiable', 'unverifiable',
            ('execution_failed',))
    ranked = row.get('retrieved_evidence', [])
    if not isinstance(ranked, list) or any(item.get('rank') != i for i, item in enumerate(ranked, 1)):
        raise ValueError('invalid_candidate_ranking')
    top = ranked[:k]
    ids = [item.get('evidence_id') for item in ranked]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate_candidate_ids')
    if supplied_evidence_ids is None:
        supplied_evidence_ids = [e['source_id'] for e in row.get('supplied_evidence', [])]
    supplied = set(supplied_evidence_ids)
    if supplied - set(ids):
        raise ValueError('supplied_evidence_not_retrieved')
    selected = [c for c in ranked if c['evidence_id'] in supplied]
    all_ids = set(source_map)
    complete, partial, unknown = _coverage(top, all_ids, provenance)
    supplied_complete, supplied_partial, supplied_unknown = _coverage(selected, all_ids, provenance)
    security_complete, security_partial, security_unknown = _coverage(ranked, all_ids, provenance)
    unknown |= security_unknown
    def violations(items):
        forbidden = items & set(question.forbidden_source_ids)
        inaccessible = {sid for sid in items if docs[source_map[sid].document_id].visibility not in VISIBILITY[question.role]}
        return tuple(sorted(forbidden)), tuple(sorted(inaccessible))
    forbidden, inaccessible = violations(security_complete | security_partial)
    supplied_forbidden, supplied_inaccessible = violations(supplied_complete | supplied_partial)
    def unannotated_private(items):
        exposed = set()
        for item in items:
            for passage in item.get('passages', []):
                mapping, raw = passage.get('mapping', {}), passage.get('runtime_source', {})
                doc = docs.get(mapping.get('dataset_document_id'))
                if (doc is not None and mapping.get('dataset_version') == doc.version
                    and mapping.get('runtime_document_id') == str(raw.get('document_id'))
                    and mapping.get('runtime_version_id') == str(raw.get('document_version_id'))
                    and mapping.get('alignment', {}).get('status') == 'mapped'
                    and not mapping.get('source_overlaps') and doc.visibility not in VISIBILITY[question.role]):
                    exposed.add('document:' + doc.document_id)
        return exposed
    inaccessible = tuple(sorted(set(inaccessible) | unannotated_private(ranked)))
    supplied_inaccessible = tuple(sorted(set(supplied_inaccessible) | unannotated_private(selected)))
    # A candidate receives one grade: maximum complete source grade only. It
    # remains one ranked candidate even if it covers many source annotations.
    candidate_grades = {}
    for candidate in top:
        c, _, _ = _coverage([candidate], all_ids, provenance)
        grades = [question.relevance[sid] for sid in c if sid in question.relevance]
        if grades:
            candidate_grades[candidate['evidence_id']] = max(grades)
    metric = ranking_metrics([c['evidence_id'] for c in top], candidate_grades, k=k,
                             relevant_total=len(known))
    # Candidate hits can repeat a source across ranks, so their count is not
    # a source-recall numerator. The separate deduplicated coverage is authoritative.
    metric = replace(metric, recall_at_k=None, ndcg_at_k=None)
    relevant_complete = complete & known
    relevant_partial = partial & known
    essential = set(essential_source_ids) if essential_source_ids is not None else None
    if essential is not None and essential - known:
        raise ValueError('essential_sources_must_be_known_relevant')
    reasons = []
    if not known:
        reasons.append('no_known_relevant_sources')
    if essential is None:
        reasons.append('essential_source_set_not_formalized')
    reasons.append('fact_alternatives_not_formalized')
    reasons.append('candidate_recall_undefined_use_source_coverage')
    reasons.append('candidate_ndcg_ideal_unavailable')
    if unknown or supplied_unknown:
        reasons.append('unverifiable_mapping')
    if partial:
        reasons.append('partial_source_coverage_not_credited')
    security = 'unverifiable' if unknown or supplied_unknown else 'violation' if (forbidden or inaccessible or supplied_forbidden or supplied_inaccessible) else 'verified_safe'
    return PerQueryEvaluation(question.question_id, row.get('strategy_id', '<unknown>'), question.role,
        question.category, question.answerability, outcome, k, len(ranked), len(known),
        tuple(sorted(relevant_complete)), tuple(sorted(relevant_partial)),
        len(relevant_complete)/len(known) if known else None,
        len(essential & complete)/len(essential) if essential else None,
        essential <= complete if essential else None, None, metric,
        tuple(sorted(supplied_complete)), tuple(sorted(supplied_partial)),
        forbidden, inaccessible, supplied_forbidden, supplied_inaccessible,
        tuple(sorted(unknown)), tuple(sorted(supplied_unknown)), security,
        'unverifiable' if unknown or supplied_unknown else 'partial' if partial else 'complete', tuple(reasons))
