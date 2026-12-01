# Enterprise corpus Veyra Circuit Systems

Verification starting state: branch `feature/rag-benchmark-platform`, HEAD
`be54ec8e40dd0caf4a600a5bb8b38890bab49ba4`, clean tracked working tree.
Final backend regression: 278 passed, 86 subtests, zero skips; the five added
corpus tests account for the increase from 273. Combined dataset, corpus and
dedicated PostgreSQL/evaluation verification: 61 passed (37 existing dataset
tests, 5 corpus tests, and 19 existing integration/evaluation tests).
Python compilation passed for 96 active Python files. Git diff whitespace and
new-file whitespace checks passed. No external model calls were made.
The corpus was exercised only through extraction and an isolated disposable
PostgreSQL test cluster, never ingested into the application database.

Veyra Circuit Systems is a fictional device telemetry technology company. Its chief executive oversees Engineering, People, Finance, Security, and Operations. Engineering includes Edge Systems, Data Systems, and Platform Reliability. All monetary values use fictional credits. Documents are effective 1 April 2028 unless a passage explicitly describes a scenario or historical period. No actual employee identities or credentials appear.

This corpus is a first authoring draft for comparative retrieval. It contains 30 active TXT documents, 180 annotated passages, and 30,695 whitespace-delimited words in the extracted active documents. Classification is 20 COMPANY, 6 HR_ONLY, and 4 PRIVATE. The 30-document inventory matches the requested departmental counts. The onboarding guide is an HR provisioning procedure; the detailed organizational structure is PRIVATE.

## Active inventory

| Document | Policy | Classification | Format |
|---|---|---|---|
| Employee handbook | HR-101 | COMPANY | txt |
| Leave policy | HR-102 | COMPANY | txt |
| Attendance policy | HR-103 | COMPANY | txt |
| Compensation administration | HR-104 | HR_ONLY | txt |
| Performance calibration | HR-105 | HR_ONLY | txt |
| Employee onboarding provisioning guide | HR-106 | HR_ONLY | txt |
| Platform architecture guide | ENG-201 | COMPANY | txt |
| Device registration API | ENG-202 | COMPANY | txt |
| Service incident runbook | ENG-203 | COMPANY | txt |
| Deployment policy | ENG-204 | COMPANY | txt |
| Internal service catalog | ENG-205 | COMPANY | txt |
| Technical troubleshooting guide | ENG-206 | COMPANY | txt |
| Expense policy | FIN-301 | COMPANY | txt |
| Travel reimbursement guide | FIN-302 | COMPANY | txt |
| Procurement policy | FIN-303 | COMPANY | txt |
| Vendor assurance procedure | FIN-304 | HR_ONLY | txt |
| Department budget controls | FIN-305 | HR_ONLY | txt |
| Access control policy | SEC-401 | COMPANY | txt |
| Security incident response | SEC-402 | COMPANY | txt |
| Data classification standard | SEC-403 | COMPANY | txt |
| Password and credential policy | SEC-404 | COMPANY | txt |
| Evidence retention requirements | SEC-405 | HR_ONLY | txt |
| Office facilities guide | OPS-501 | COMPANY | txt |
| Remote work policy | OPS-502 | COMPANY | txt |
| Business continuity plan | OPS-503 | COMPANY | txt |
| Internal support directory | OPS-504 | COMPANY | txt |
| Company strategy brief | EXE-601 | PRIVATE | txt |
| Organizational structure | EXE-602 | PRIVATE | txt |
| Quarterly performance review | EXE-603 | PRIVATE | txt |
| Restructuring scenario plan | EXE-604 | PRIVATE | txt |

## Formats and extraction

The corpus is TXT-first: 30 active UTF-8 TXT files and one historical TXT revision excluded from the active manifest. ReportLab is unavailable, and neither LibreOffice nor Poppler was found for format rendering verification. No dependency was installed solely for document manufacture. PDF and DOCX diversity remains deferred. Byte-preserving .gitattributes rules protect source checksums from Git newline conversion. The existing CompanyOS extractor reads every active file with complete status. Every annotation is tested as an exact substring of actual extracted text, and all file checksums are verified by the existing dataset loader. Source locations preserve section number and heading; the original extractor also provides its own paragraph locations. No annotated text substitutes for extraction.

## Annotations and authoring metadata

Each of the six sections in a document has a stable source ID, parent document ID and version, original source text, section location, and synthetic provenance. Sources cover the decision plus intake procedure. Two broad annotations span four sections in the handbook and architecture guide, intentionally overlapping narrower sources and crossing likely chunk boundaries. Future metrics must deduplicate stable original passages rather than counting repeated support. Boundaries were not aligned to the 700-token chunk configuration.

authoring/facts.json contains 180 stable facts with statements, document versions, supporting source IDs, applicability, effective dates, and cross-document dependencies. Only documents listed in manifest.documents are ingestible. The fact register, lifecycle metadata, generator, README and archived documents must never be crawled into retrieval. Tests assert this separation and check every fact statement against its source. These checks establish literal consistency, not independent human adjudication.

## Relationships and retrieval challenges

The source decisions cover eligibility, numerical thresholds, deadlines, multistep recovery, approvals, exceptions, and technical identifiers. LUM-17 versus LUM-71, LUM-E17 versus LUM-E71, and SUP-17 versus SUP-71 provide lexical distractors. API status codes and service identifiers support exact matching; paraphrased policy questions and linked incident, deployment, continuity, classification and access decisions support broader retrieval experiments. Public references to restricted policies do not grant access to their contents.

Intentional tensions are recorded in authoring/lifecycle.json: normal deployment windows yield to security containment, current Reef ownership differs from the unapproved Cedar restructuring proposal, and the archived 20-day leave entitlement differs from the current 22-day entitlement. The expense document contains an ingestible decision table restating receipt thresholds, approval routing, and alcohol exclusion. The inventory table here is authoring documentation.

## Versioning and review requirements

Schema v1 cannot represent active and superseded revisions in one document identity. Active manifest entries all use version 2. archive/leave-v1.txt is excluded from the active manifest, with checksum and supersession dates in authoring/lifecycle.json. An active-only runner must use the explicit document list and never recursively ingest the dataset directory. The manifest has exactly two schema validation questions, one in each split, labeled for exclusion from future scored evaluation.

Dataset fingerprint: `e9a0ec9e94612b0c688442940644c97b98ccdb1c45f00741bee1f2a11250ec44`.

The documents share an intake and review control structure. This repeated procedural language may reduce linguistic diversity and influence retrieval; an editorial pass should expand domain-specific narrative and remove residual boilerplate before freezing a quality benchmark. All 180 decision facts are distinct, but automated substring checks cannot determine policy realism, exhaustiveness, or inferential consistency. No independent human review is claimed.

## Phase 2.3 authoring instructions

Author questions against original source text and stable source IDs only. Keep the fact register out of model evidence. Independently review expected answers and atomic facts; distinguish approved current rules from scenarios and history. Group related paraphrases into one split, include inaccessible nearest-neighbor cases for employee and HR roles, and verify multi-source applicability before assigning relevance grades. Do not score the two schema validation questions. Review the noted format, table and repeated-language limitations before treating this corpus as a final architecture-neutral control. No question-set construction or runtime mapping was implemented in this phase.
