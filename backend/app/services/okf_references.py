"""Pure, conservative explicit references. No network, files, SQL or semantic matching."""
from dataclasses import dataclass, asdict
import hashlib
import json
import re
from urllib.parse import unquote
from app.services.okf_concepts import SourceSnapshot, ConceptError, canonical_label, extract_concepts
from app.services.okf_graph import construct_graph

DETECTOR_VERSION = '1.0.0'
BUILDER_VERSION = '1.0.0'
MAX_REFERENCES = 1000
MAX_CATALOG = 256
UUID = r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'


@dataclass(frozen=True)
class Reference:
    start: int
    end: int
    quote: str
    kind: str
    locator: str
    value: str
    section: str | None = None
    version: str | None = None


@dataclass(frozen=True)
class Resolution:
    reference: Reference
    status: str
    reason: str
    source_key: str | None = None
    target_document: str | None = None
    target_version: str | None = None
    target_key: str | None = None
    method: str | None = None


def _visible_lines(text):
    offset=0;fence=None
    for raw in text.splitlines(keepends=True):
        line=raw.rstrip('\r\n');marker=re.match(r'^ {0,3}(`{3,}|~{3,})',line)
        if fence:
            if re.fullmatch(r' {0,3}'+re.escape(fence[0])+'{'+str(fence[1])+r',}\s*',line):fence=None
        elif marker:fence=(marker[1][0],len(marker[1]))
        else:
            # Preserve offsets while excluding inline code (including unmatched backticks).
            masked=list(line);i=0
            while i<len(line):
                if line[i]=='`':
                    j=i
                    while j<len(line) and line[j]=='`':j+=1
                    close=line.find(line[i:j],j);end=len(line) if close<0 else close+j-i
                    masked[i:end]=' '*(end-i);i=end
                else:i+=1
            yield offset,line,''.join(masked)
        offset+=len(raw)


def detect_references(source: SourceSnapshot, *, known_titles=()) -> tuple[Reference,...]:
    if not isinstance(source,SourceSnapshot):raise ConceptError('invalid_reference_source')
    found=[]
    for offset,line,visible in _visible_lines(source.text):
        spans=[]
        def add(m,kind,locator,value,section=None,version=None):
            if any(a<m.end() and m.start()<b for a,b in spans):return
            spans.append((m.start(),m.end()))
            found.append(Reference(offset+m.start(),offset+m.end(),line[m.start():m.end()],kind,locator,value,section,version))
        for m in re.finditer(r'(?<![!\\])\[[^\]\r\n]{1,200}\]\(([^()\s]{1,500})\)',visible):
            href=unquote(m[1])
            link=re.fullmatch(r'/api/documents/('+UUID+r')(?:/versions/('+UUID+r'))?(?:#([A-Za-z0-9 _.-]{1,100}))?',href)
            if link:add(m,'explicit','link',link[1].lower(),link[3],link[2].lower() if link[2] else None)
            else:add(m,'unsupported','link',href)
        for m in re.finditer(r'\b(?:Refer to|See|Consult)\s+document\s+id\s+('+UUID+r')(?:\s+section\s+([0-9]+(?:\.[0-9]+)*))?',visible,re.I):
            add(m,'explicit','id',m[1].lower(),m[2])
        # A complete, bounded cue expression; bare titles never generate edges.
        cue=r'\b(?:Refer to|See|Consult)\s+'
        title=r'(?:"(?P<quoted>[^"\r\n]{2,120})"|(?:the\s+)?(?P<named>[\w][\w -]{0,100}?(?:Policy|Guide|Handbook|Procedure)))'
        section=r'(?:\s+[Ss]ection\s+(?:"(?P<heading>[^"\r\n]{1,100})"|(?P<number>\d+(?:\.\d+)*)))?'
        for m in re.finditer(cue+r'Section\s+(?P<number>\d+(?:\.\d+)*)\s+of\s+'+title+r'(?=[.!?;]|\s*$)',visible,re.I):
            add(m,'explicit','title',m['quoted'] or m['named'],m['number'])
        for m in re.finditer(cue+title+section+r'(?:\s+version\s+(?P<history>\d+))?(?=[.!?;]|\s*$)',visible,re.I):
            add(m,'historical' if m['history'] else 'explicit','title',m['quoted'] or m['named'],m['heading'] or m['number'],m['history'])
        for m in re.finditer(cue+r'Section\s+(\d+(?:\.\d+)*)(?=[.!?;]|\s*$)',visible,re.I):
            add(m,'explicit','self',source.document_id,m[1])
        # Preserve unsupported cue expressions privately instead of guessing a title/path.
        for m in re.finditer(cue+r'[^\r\n!?]{1,200}',visible,re.I):add(m,'unsupported','unknown',m[0])
        if not re.match(r'^\s*#',visible):
            for title_value in sorted(set(known_titles)):
                if not title_value or len(title_value)>255:continue
                for m in re.finditer(r'(?<!\w)'+re.escape(title_value)+r'(?!\w)',visible,re.I):
                    add(m,'incidental','title',m[0])
        if len(found)>MAX_REFERENCES:raise ConceptError('reference_limit_exceeded')
    return tuple(sorted(found,key=lambda r:(r.start,r.end,r.locator)))


def _sections(source):
    return tuple(c for c in extract_concepts(source,role='admin') if c.kind=='Section')


def _source_concept(source,ref):
    candidates=[(m.start,c) for c in _sections(source) for m in c.mentions if m.start<ref.start]
    if not candidates:return None
    concept=max(candidates,key=lambda x:x[0])[1]
    return concept if len(concept.mentions)==1 else None


def _target_concepts(source,section):
    sections=_sections(source)
    if section is None:return [c for c in sections if canonical_label(c.label)==canonical_label(source.title)]
    key=canonical_label(section);number=re.sub(r'^section[- ]','',key)
    numeric=bool(re.fullmatch(r'\d+(?:\.\d+)*',number))
    candidates=[]
    for c in sections:
        for m in c.mentions:
            line=source.text[m.context_start:m.context_end]
            explicit=re.match(r'^\s*(?:#{1,6}\s+|SECTION\s+)?(\d+(?:\.\d+)*)\s*[:. -]\s*',line,re.I)
            heading=re.sub(r'^\d+(?:\.\d+)*\s+','',c.label)
            slug=re.sub(r'\s+','-',canonical_label(heading))
            if (numeric and explicit and explicit[1]==number) or (not numeric and key in (canonical_label(c.label),canonical_label(heading),slug)):
                candidates.append(c);break
    return candidates


def resolve_reference(source: SourceSnapshot, ref: Reference, catalog: tuple[SourceSnapshot,...]) -> Resolution:
    if len(catalog)>MAX_CATALOG or len({s.document_id for s in catalog})!=len(catalog):raise ConceptError('invalid_reference_catalog')
    if source.text[ref.start:ref.end]!=ref.quote or ref not in detect_references(source,known_titles=[s.title for s in catalog]):
        raise ConceptError('reference_provenance_mismatch')
    if ref.kind!='explicit':return Resolution(ref,ref.kind,ref.kind)
    origin=_source_concept(source,ref)
    if origin is None:return Resolution(ref,'unresolved','missing_unique_source_concept')
    if ref.locator in ('id','link','self'):
        matches=[s for s in catalog if s.document_id==ref.value]
    else:matches=[s for s in catalog if canonical_label(s.title)==canonical_label(ref.value)]
    if not matches:return Resolution(ref,'unresolved','missing_document',origin.concept_id)
    if len(matches)>1:return Resolution(ref,'ambiguous','duplicate_document_title',origin.concept_id)
    target=matches[0]
    if ref.version and ref.version!=target.version_id:return Resolution(ref,'historical','inactive_or_unknown_version',origin.concept_id)
    candidates=_target_concepts(target,ref.section)
    if not candidates:return Resolution(ref,'unresolved','missing_target_concept',origin.concept_id)
    if len(candidates)>1 or len(candidates[0].mentions)!=1:return Resolution(ref,'ambiguous','duplicate_target_heading',origin.concept_id)
    concept=candidates[0]
    if concept.concept_id==origin.concept_id:return Resolution(ref,'unresolved','same_concept',origin.concept_id)
    return Resolution(ref,'resolved','explicit_reference',origin.concept_id,target.document_id,target.version_id,concept.concept_id,ref.locator+(' + section' if ref.section else ' + title-concept'))


def discover_references(source, catalog):
    return tuple(resolve_reference(source,r,catalog) for r in detect_references(source,known_titles=[s.title for s in catalog]))


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def catalog_fingerprint(catalog):
    return digest(sorted((s.document_id,s.version_id,s.title,s.visibility,s.text_sha256,construct_graph(s,role='admin').fingerprint) for s in catalog))
