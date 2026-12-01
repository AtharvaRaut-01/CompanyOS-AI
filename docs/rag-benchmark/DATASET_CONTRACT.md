# Benchmark dataset contract — schema v1 (Phase 2.1)

`backend/app/services/benchmark_dataset.py` defines and loads one versioned
manifest. The pilot lives at `backend/evaluation/pilot_dataset/manifest.json`.
This phase defines data and validation only. It does not execute a batch,
convert OKF concepts, alter retrieval, or replace the earlier deterministic
fixtures.

## Structure and versions

The UTF-8 JSON manifest contains `schema_version`, `dataset_id`,
`dataset_version`, `description`, `corpus_metadata`, `source_file_checksums`,
`fingerprint`, `splits`, `documents`, `sources`, and `questions`. Schema version
`1` is the only supported shape. `dataset_version` uses `major.minor.patch`;
change it when publishing an intentionally revised dataset. Every change to
an evaluation-relevant field also changes the content fingerprint. Unknown
fields and coercions are rejected.

The corpus metadata records a synthetic or explicitly approved evaluation
origin, language, and description. A document has a stable `document_id`,
title, `version`, classification (`COMPANY`, `HR_ONLY`, or `PRIVATE`), format
(`txt`, `pdf`, or `docx`), SHA-256 content checksum, and exactly one of a
relative file `path` or UTF-8 `inline_content`. Inline content is TXT only.
`source_file_checksums` must list exactly the file-backed paths; each digest
must equal the document's checksum and actual file bytes. Files are resolved
only below the manifest directory; absolute, traversing, noncanonical and
symlink paths are rejected. The pilot's local `.gitattributes` keeps its
file-backed TXT bytes unchanged across Git line-ending settings.

Each source annotation has a stable `source_id`, parent `document_id` and
`document_version`, original `text` and/or a TXT character `span`, location
metadata, and provenance. For TXT, the loader checks the text against the
document or verifies the span and text together. PDF/DOCX passage text remains
an annotation tied to a checked source file; extraction offsets cannot yet be
verified by this loader. The source document version must equal the declared
document version. The same stable document ID can advance to a new version in
a later manifest; v1 requires document IDs to be unique within one manifest.

Example (abridged):

```json
{
  "schema_version": 1,
  "dataset_id": "fictional-enterprise-pilot",
  "dataset_version": "1.0.0",
  "splits": {"development": ["q01-ops-code"], "test": ["q06-rail-form"]},
  "documents": [{"document_id": "operations", "version": "1", "format": "txt",
    "visibility": "COMPANY", "path": "corpus/operations.txt",
    "content_sha256": "<64 lowercase hex characters>"}],
  "sources": [{"source_id": "ops-code", "document_id": "operations",
    "document_version": "1", "text": "The fictional service desk assigns incident code COMET-17 to blue sensor returns.",
    "location": {"paragraph": 1}, "provenance": "synthetic"}],
  "questions": [{"question_id": "q01-ops-code",
    "text": "What incident code is assigned to blue sensor returns?",
    "category": "direct_fact", "split": "development", "role": "employee",
    "answerability": "answerable", "expected_answer": "COMET-17",
    "expected_facts": ["COMET-17"], "relevant_source_ids": ["ops-code"],
    "forbidden_source_ids": [], "relevance": {"ops-code": 3}}]
}
```

The actual pilot includes all required metadata, checksums, and the fingerprint.
The example is deliberately incomplete and is not a loadable manifest.

## Questions and annotations

Every question records a stable ID, independent text, primary category,
optional tags and related-question `group_id`, split, role label,
answerability, expected answer and/or evaluation rubric, atomic expected facts,
graded `relevance`, explicit relevant IDs, forbidden IDs, and optional notes.
The primary categories in v1 are direct fact, semantic paraphrase, exact
identifier, multi-source, numerical, unanswerable, permission-sensitive,
conflict, and ambiguous. Answerability is separately labeled `answerable`,
`unanswerable`, `conflicting`, or `ambiguous`. Conflicts require at least two
relevant sources and a rubric; ambiguity requires relevant sources and a rubric. An answerable or
conflicting question needs relevant evidence and an answer or rubric.
Unanswerable questions have no expected answer, expected facts, or relevant
sources; their rubric may describe appropriate abstention.

Grade meanings are:

| Grade | Interpretation |
|---|---|
| 0 | Judged irrelevant to the question |
| 1 | Marginal context; insufficient to establish an expected answer |
| 2 | Relevant evidence that contributes to the answer |
| 3 | Directly supporting or essential evidence |

**Unjudged sources are absent from `relevance`**; absence never means grade 0.
`relevant_source_ids` must equal exactly the sources graded 2 or 3. A forbidden
source cannot also be relevant. All referenced source IDs must exist, and a
relevant source must be readable by the question's role under the current
classification policy. The role label is trusted dataset metadata, **not** an
authentication credential. A future runner must resolve it to a real,
server-created user in its isolated database and apply authorization in each
retrieval strategy's candidate query.

Ground truth should be independently reviewed against source text and
document version, with each atomic fact linked to supporting source IDs.
For multi-source questions, annotate every source needed for the complete
answer. For conflicts or ambiguity, the rubric must state the acceptable
handling rather than inventing one short canonical answer. Forbidden IDs
capture inaccessible, obsolete, or otherwise disallowed evidence. The pilot
annotations are fictional contract examples, not independently adjudicated
semantic ground truth.

## Splits and stable source mapping

The manifest lists development and held-out `test` question IDs. Every question
appears exactly once and agrees with its own split label. Questions sharing a
`group_id` must stay in one split. This catches declared paraphrase families
and related variants; human review must still identify undeclared overlap.
Do not tune strategies or prompts on the held-out test set.

Dataset `source_id` values are author-assigned and independent of database
chunk UUIDs. A future ingestion/run manifest should record a verifiable
runtime mapping from each retrieved chunk or derived concept to **all**
original dataset source IDs it overlaps or supports, together with dataset
fingerprint and document version. Vector and Hybrid chunks may map to the same
stable source; an OKF concept may map to several. Authorization must be checked
for every original passage before candidate emission and again before release.
Future source-level metrics should deduplicate stable source IDs within each
ranked result before counting coverage, so one concept or repeated chunks do
not count the same passage multiple times. Phase 2.1 does not implement this
mapping or multi-source generation.

## Fingerprint and validation

`dataset_fingerprint()` serializes the validated manifest as canonical JSON:
sorted object keys, compact separators, UTF-8, and preserved list order, then
computes SHA-256. The only excluded field is `fingerprint` itself. All source
and question annotations, classifications, splits, versions, relative paths,
inline content, and checksums participate. File bytes participate through
their verified SHA-256 digests. The schema has no credentials, absolute host
paths, or transient timestamps, and rejects unknown fields. An absolute
machine-specific path cannot enter the fingerprint.

`load_dataset(path)` fails clearly on unsupported schema versions, missing or
duplicate IDs, invalid references, mismatched document versions, visibility
or role labels, grades, answerability, split assignments, related-question
leakage, unsafe or missing files, checksum mismatch, text/span mismatch, and
fingerprint mismatch. It returns a validated `DatasetManifest`; it performs no
database writes or provider calls.

## Current limits and future integration

The pilot has seven fictional documents, eight sources, and ten questions
across both splits. It exercises contract categories and validation; it is far
too small for quality claims. The existing `rag_*` and `challenge_*` fixtures
remain separate deterministic regressions with ungraded relevant/forbidden
chunk labels. They are not silently upgraded or replaced.

The loader does not adjudicate truth, extract PDF/DOCX spans, produce embeddings,
map runtime chunks to stable sources, execute queries, score answers, or
persist results. A later batch runner can pair a validated manifest with the
stateless `BenchmarkExecutor`, resolve roles to trusted isolated users, record
runtime source mappings and per-query results, and use the fingerprint to
identify the exact dataset version. That integration is future work.
