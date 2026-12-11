"""Development-only representation diagnostics; no providers or canonical questions."""
from collections import Counter, defaultdict
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import statistics

from app.services.benchmark_embedding_cache import EmbeddingCache, embedding_config
from app.services.okf_concepts import SourceSnapshot, ChunkAnchor, LocationAnchor
from app.services.okf_graph import construct_graph
from app.services.okf_semantic import EmbeddingSpec, make_embedding, pool_concept, vector_hash

SNAPSHOT_SHA = '26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448'
SQLITE_SHA = 'b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152'
SOURCE_SHA = '0d3de2a6ac503fea2ad05e6a0154fd1850f6cc44ab606e28ca0bf03a5d1542fb'
NEAR_COSINE_TOLERANCE = 1e-6


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_development(root):
    root = Path(root)
    old = root / 'backend/evaluation/results/phase43c-semantic-candidates-20261209-v1/semantic-evaluation'
    snapshot = root / 'backend/evaluation/results/phase35-semantic-development-20261204'
    assert sha(snapshot / 'manifest.json') == SNAPSHOT_SHA
    assert sha(snapshot / 'vectors.sqlite3') == SQLITE_SHA
    assert sha(old / 'synthetic-sources.json') == SOURCE_SHA
    cache = EmbeddingCache(snapshot / 'vectors.sqlite3', read_only=True)
    with cache.connect() as connection:
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    gold = json.loads((root / 'backend/tests/fixtures/okf_semantic_v1.json').read_text())
    bindings = json.loads((old / 'source-cache-bindings.json').read_text())
    catalog = {}
    entries = {}
    spec = EmbeddingSpec('gemini', 'gemini-embedding-2', SNAPSHOT_SHA)
    for value in json.loads((old / 'synthetic-sources.json').read_text()):
        source = SourceSnapshot(**(value | dict(chunks=tuple(ChunkAnchor(**a) for a in value['chunks']), locations=tuple(LocationAnchor(**a) for a in value['locations']))))
        native = next(b['corpus_document'] for b in bindings if b['chunk_id'] == source.chunks[0].chunk_id)
        assert native in gold['documents']
        catalog[native] = source
        for anchor in source.chunks:
            config = embedding_config(source.text[anchor.start:anchor.end], source.title, spec.model)
            vector = cache.get(config)
            assert vector is not None
            binding = next(b for b in bindings if b['chunk_id'] == anchor.chunk_id)
            assert config['input_sha256'] == binding['input_hash']
            entries[anchor.chunk_id] = make_embedding(source, anchor, vector, spec)
    assert set(catalog) == set(gold['documents']) and len(entries) == 32
    concepts = {native: construct_graph(source, role='admin').concepts for native, source in catalog.items()}
    # Same predeclared primary policy identifiers; no score-based node selection.
    import re
    primary = {native: next(c for c in concepts[native] if c.kind == 'Identifier' and c.label == re.search(r'^Policy (\S+) version', source.text, re.M)[1]) for native, source in catalog.items()}
    return catalog, concepts, primary, entries, spec, gold


def cosine(a, b):
    return max(-1.0, min(1.0, math.fsum(x * y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))))


def distribution(values):
    values = sorted(values)
    if not values:
        return None
    return dict(count=len(values), minimum=values[0], maximum=values[-1], mean=statistics.mean(values), median=statistics.median(values), p05=values[int((len(values)-1)*.05)], p95=values[int((len(values)-1)*.95)])


def cap_edge_budget(lists, budget):
    """Offline/admin comparison only: preserve direction/order for selected pairs."""
    if type(budget) is not int or budget < 0:
        raise ValueError('invalid_edge_budget')
    pairs = {}
    for source, values in lists.items():
        for target, score in values:
            key = tuple(sorted((source,target)))
            pairs[key] = max(score,pairs.get(key,-math.inf))
    selected = set(sorted(pairs,key=lambda pair:(-pairs[pair],pair))[:budget])
    return {source:[(target,score) for target,score in values if tuple(sorted((source,target))) in selected] for source,values in lists.items()}


def quality_at(lists, truth, k):
    total = len(truth)
    positive = [source for source, values in truth.items() if values]
    tp = returned = 0
    recalls = []
    reciprocal = []
    for source in truth:
        values = lists.get(source,[])[:k]
        hits = sum(target in truth[source] for target,_ in values)
        tp += hits
        returned += len(values)
        if truth[source]:
            recalls.append(hits/len(truth[source]))
            reciprocal.append(next((1/(i+1) for i,(target,_) in enumerate(values) if target in truth[source]),0))
    known = sum(map(len,truth.values()))
    precision = tp/returned if returned else None
    micro_recall = tp/known if known else None
    return dict(k=k, precision_at_k=tp/(total*k) if total else None, recall_at_k=statistics.mean(recalls) if positive else None, mrr=statistics.mean(reciprocal) if positive else None, precision_returned=precision, micro_recall=micro_recall, micro_f1=2*tp/(returned+known) if returned+known else None, correct=tp, returned=returned, false_positive_rate=(returned-tp)/returned if returned else None, precision_anchors=total, recall_anchors=len(positive), known_relevant_directed=known)


def analyse(catalog, concepts, primary, entries, spec, gold):
    pooled = {c.concept_id: pool_concept(catalog[native], c, entries, spec=spec) for native, values in concepts.items() for c in values}
    groups = defaultdict(list)
    support = defaultdict(set)
    for key, item in pooled.items():
        groups[vector_hash(item.vector)].append(key)
        for dep in item.dependencies:
            support[dep['chunk_id']].add(key)
    exact_pairs = near_pairs = 0
    pair_values = []
    items = sorted(pooled.items())
    for index, (a, va) in enumerate(items):
        for b, vb in items[index+1:]:
            score = cosine(va.vector, vb.vector)
            pair_values.append(score)
            if va.vector == vb.vector:
                exact_pairs += 1
            elif score >= 1 - NEAR_COSINE_TOLERANCE:
                near_pairs += 1
    positives = {tuple(sorted(pair)) for pair in gold['positive_undirected_pairs']}
    pairs = []
    for index, a in enumerate(sorted(primary)):
        for b in sorted(primary)[index+1:]:
            va, vb = pooled[primary[a].concept_id], pooled[primary[b].concept_id]
            pairs.append(dict(source=a, target=b, relevant=tuple(sorted((a,b))) in positives, score=cosine(va.vector, vb.vector), shared_selected_chunks=bool({d['chunk_id'] for d in va.dependencies} & {d['chunk_id'] for d in vb.dependencies})))
    positive = [p['score'] for p in pairs if p['relevant']]
    negative = [p['score'] for p in pairs if not p['relevant']]
    bins = lambda values: Counter(min(199, max(0, int((s+1)*100))) for s in values)
    pb, nb = bins(positive), bins(negative)
    overlap = sum(min(pb[i]/len(positive), nb[i]/len(negative)) for i in range(200))
    separation = statistics.mean(1 if p > n else .5 if p == n else 0 for p in positive for n in negative)
    counts = [len(v) for v in support.values()]
    metrics = dict(total_concepts=len(pooled), supporting_chunk_embeddings=len(entries), selected_support_chunks=len(support), unique_pooled_vectors=len(groups), redundant_exact_vectors=sum(len(v)-1 for v in groups.values()), concepts_in_exact_duplicate_groups=sum(len(v) for v in groups.values() if len(v)>1), exact_duplicate_pairs=exact_pairs, near_duplicate_nonexact_pairs=near_pairs, near_duplicate_cosine_tolerance=NEAR_COSINE_TOLERANCE, exact_definition='Equal float32-compatible normalized vector tuples; redundant count is group_size minus one, pair count is separate.', concepts_sharing_selected_chunk=sum(any(len(support[d['chunk_id']])>1 for d in p.dependencies) for p in pooled.values()), concepts_per_selected_chunk=distribution(counts), all_pairwise_similarity=distribution(pair_values), primary_pair_distribution=dict(positive=distribution(positive), negative=distribution(negative)), primary_similarity_histogram_overlap=overlap, histogram_definition='Sum minimum normalized positive/negative histogram mass, 200 fixed .01-wide bins over [-1,1].', positive_negative_ranking_separation=separation, separation_definition='P(positive cosine > negative cosine) + .5*P(exact tie), descriptive AUC, not significance.', primary_pairs_with_shared_chunk=sum(p['shared_selected_chunks'] for p in pairs), primary_positive_pairs_with_shared_chunk=sum(p['shared_selected_chunks'] and p['relevant'] for p in pairs), primary_representatives=len(primary), independent_gold_review=False)
    return metrics, pairs, pooled
