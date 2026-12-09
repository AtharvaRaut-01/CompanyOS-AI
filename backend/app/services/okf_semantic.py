"""Deterministic source-vector representations. Similarity is never factual confidence."""
from dataclasses import dataclass,asdict
import math
import struct
from app.services.okf_concepts import ConceptError,text_digest,verify_concept
from app.services.okf_references import digest
from app.services.okf_graph import construct_graph

ALGORITHM_VERSION='1.0.0'
MAX_VECTORS=1024

@dataclass(frozen=True)
class EmbeddingSpec:
    provider: str
    model: str
    revision: str
    dimensions: int=768
    input_format: str='title-prefix-v1'
    stage: str='document'
    task_type: None=None
    def __post_init__(self):
        if (self.provider not in ('gemini','fixture') or self.model!='gemini-embedding-2'
            or not isinstance(self.revision,str) or not self.revision.strip() or len(self.revision)>128
            or type(self.dimensions) is not int or self.dimensions!=768
            or self.input_format!='title-prefix-v1' or self.stage!='document' or self.task_type is not None):
            raise ConceptError('incompatible_semantic_embedding_config')

@dataclass(frozen=True)
class ChunkEmbedding:
    chunk_id: str
    input_hash: str
    vector: tuple[float,...]
    spec: EmbeddingSpec

@dataclass(frozen=True)
class ConceptVector:
    concept_key: str
    vector: tuple[float,...]
    fingerprint: str
    method: str
    dependencies: tuple[dict,...]
    skipped: tuple[str,...]

@dataclass(frozen=True)
class CandidateConfig:
    depth: int
    minimum_similarity: float
    neighbours: int
    mutual: bool=False
    scope: str='cross'
    def __post_init__(self):
        if (type(self.depth) is not int or not 1<=self.depth<=100 or type(self.neighbours) is not int
            or not 1<=self.neighbours<=self.depth or type(self.minimum_similarity) not in (float,int)
            or not math.isfinite(self.minimum_similarity) or not -1<=self.minimum_similarity<=1
            or type(self.mutual) is not bool or self.scope not in ('same','cross','all')):
            raise ConceptError('invalid_semantic_candidate_config')

def float32(vector):
    if not isinstance(vector,(tuple,list)) or len(vector)!=768 or any(type(x) not in (int,float) or not math.isfinite(x) for x in vector):
        raise ConceptError('invalid_semantic_vector')
    try:result=tuple(struct.unpack('!f',struct.pack('!f',x))[0] for x in vector)
    except (OverflowError,struct.error):raise ConceptError('invalid_semantic_vector') from None
    if not all(math.isfinite(x) for x in result) or not 0<math.hypot(*result)<math.inf:raise ConceptError('invalid_semantic_vector')
    return result

def vector_hash(vector):return digest(float32(vector))

def normalize(vector):
    vector=float32(vector);norm=math.hypot(*vector)
    return tuple(x/norm for x in vector)

def make_embedding(source,anchor,vector,spec):
    return ChunkEmbedding(anchor.chunk_id,text_digest(f'title: {source.title or "none"} | text: {source.text[anchor.start:anchor.end]}'),float32(vector),spec)

def pool_concept(source,concept,embeddings,*,spec,method='mean'):
    verify_concept(concept,source,role='admin')
    if method not in ('single','mean','coverage'):raise ConceptError('unknown_concept_pooling_method')
    needed={cid for m in concept.mentions for cid in m.chunk_ids}
    if not needed or any(not m.chunk_ids for m in concept.mentions):raise ConceptError('missing_concept_chunk_provenance')
    anchors=sorted((a for a in source.chunks if a.chunk_id in needed),key=lambda a:(a.start,-a.end,a.chunk_id))
    selected=[];seen=set();skipped=[]
    for anchor in anchors:
        content=text_digest(source.text[anchor.start:anchor.end])
        if content in seen or any(anchor.start<a.end and a.start<anchor.end for a in selected):
            skipped.append(anchor.chunk_id);continue
        selected.append(anchor);seen.add(content)
    if method=='single':skipped.extend(a.chunk_id for a in selected[1:]);selected=selected[:1]
    dependencies=[];vectors=[];weights=[]
    for anchor in selected:
        entry=embeddings.get(anchor.chunk_id)
        if entry is None:raise ConceptError('missing_source_embedding')
        expected=make_embedding(source,anchor,entry.vector,spec)
        if entry.spec!=spec or entry.chunk_id!=anchor.chunk_id or entry.input_hash!=expected.input_hash:
            raise ConceptError('incompatible_source_embedding')
        spans=sorted({(max(anchor.start,m.start),min(anchor.end,m.end)) for m in concept.mentions if m.start<anchor.end and anchor.start<m.end})
        merged=[]
        for a,b in spans:
            if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
            else:merged.append((a,b))
        weight=sum(b-a for a,b in merged) if method=='coverage' else 1
        if not weight:raise ConceptError('unverifiable_pooling_weight')
        dependencies.append(dict(chunk_id=anchor.chunk_id,start=anchor.start,end=anchor.end,
            input_hash=entry.input_hash,content_hash=text_digest(source.text[anchor.start:anchor.end]),vector_hash=vector_hash(entry.vector),weight=weight))
        vectors.append(normalize(entry.vector));weights.append(weight)
    try:pooled=tuple(math.fsum(v[i]*w for v,w in zip(vectors,weights))/sum(weights) for i in range(768))
    except (ValueError,OverflowError):raise ConceptError('invalid_pooled_vector') from None
    vector=float32(normalize(pooled))
    fp=digest([ALGORITHM_VERSION,concept.concept_id,asdict(spec),method,dependencies,sorted(skipped),vector])
    return ConceptVector(concept.concept_id,vector,fp,method,tuple(dependencies),tuple(sorted(skipped)))

def dedicated_input(source,concept):
    """Proposed provider document input; original evidence only, no summary generation."""
    verify_concept(concept,source,role='admin');graph=construct_graph(source,role='admin')
    parents={e.target:e.source for e in graph.edges};bykey={c.concept_id:c for c in graph.concepts}
    path=[];key=concept.concept_id if concept.kind=='Section' else None
    while key in bykey:
        path.append(bykey[key].label)
        if key not in parents:break
        key=parents[key]
    spans=sorted({(m.context_start,m.context_end) for m in concept.mentions});merged=[]
    for a,b in spans:
        if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:merged.append((a,b))
    evidence='\n'.join(source.text[a:b] for a,b in merged)
    body='Verified section path: '+(' > '.join(reversed(path)) if path else 'unavailable')+'\nOriginal source text:\n'+evidence
    return f'title: {concept.label} | text: {body}'
