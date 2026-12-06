# Phase 3.5.3b.3b — live development semantic snapshot

**Verdict: PASS.** One user-authorized, bounded Gemini embedding build
completed on 2026-12-04. Branch: `feature/rag-benchmark-platform`; HEAD:
`3299e83efbf784a63721ab645462890ec370d0cf`. No generation-model call,
comparative benchmark, held-out query embedding, dataset edit, production
change, commit or push occurred. No additional live build was started.

## Commands and authorization boundary

Working directory was the repository root. The exact dry-run CLI command was:

```powershell
$env:DATABASE_URL=''; $env:GEMINI_API_KEY=''
backend/.venv/Scripts/python.exe backend/evaluation/build_semantic_snapshot.py --dataset backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output backend/evaluation/results/phase35-semantic-development-20261204 --split development --model gemini-embedding-2 --expected-document-embeddings 60 --expected-query-embeddings 60 --maximum-requests 132 --dry-run
```

Dry-run exit 0 (`dry-run.exit.txt`), with safe JSON in `dry-run.log`.
It reported development split, 768 dimensions, 60 document inputs, 60 query
inputs, 120 base requests, zero cache hits, and a 132-attempt ceiling. The
snapshot output path did not exist. The approved `backend/.env` credential
was verified as present without printing it. The process environment had no
credential, so the live invocation loaded only the key from that file into
the builder process. The exact live builder arguments were:

```text
--dataset backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json
--expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a
--output backend/evaluation/results/phase35-semantic-development-20261204
--split development --model gemini-embedding-2
--expected-document-embeddings 60 --expected-query-embeddings 60
--maximum-requests 132 --execute-live
```

The single live process was invoked without putting the credential in a
command argument or log, using this PowerShell/Python bootstrap around the
existing CLI `main`:

```powershell
@'
import os
import sys
from pathlib import Path
sys.path.insert(0, 'backend')
from app.config import Settings
approved = Settings(_env_file=str(Path('backend/.env')), DATABASE_URL=None)
credential = approved.GEMINI_API_KEY
if credential is None or not credential.get_secret_value().strip():
    raise SystemExit('Credential unavailable; no build started.')
os.environ['GEMINI_API_KEY'] = credential.get_secret_value()
os.environ['DATABASE_URL'] = ''
from evaluation.build_semantic_snapshot import main
raise SystemExit(main([
    '--dataset', 'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json',
    '--expected-fingerprint', '99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a',
    '--output', 'backend/evaluation/results/phase35-semantic-development-20261204',
    '--split', 'development', '--model', 'gemini-embedding-2',
    '--expected-document-embeddings', '60', '--expected-query-embeddings', '60',
    '--maximum-requests', '132', '--execute-live',
]))
'@ | backend/.venv/Scripts/python.exe -
```

The actual process output was redirected to `live-run.log`; its exit code
and wall duration are in `live-run.exit.txt`. Live exit was 0. Total elapsed
wall time, including preflight, provider pacing, generation of embeddings,
serialization and verification, was **158.164 seconds**.

## Snapshot and validation

Snapshot directory:
`backend/evaluation/results/phase35-semantic-development-20261204`.
It contains only `manifest.json`, `vectors.sqlite3`, and `build-report.json`.

- Status: complete; replay accepted the exact development-only spec and all
  120 planned identity lookups. No held-out query input was planned or embedded.
- Model: `gemini-embedding-2`; 768 dimensions; title-prefix-v1 prepared input;
  60 document entries and 60 development query entries. There are 117 unique
  prepared-input vector keys because some identities share the same input.
  All 120 identities were embedded and validated.
- Requests: 120 embedding inputs, **123 outbound attempts**, 120 successful
  provider responses, 3 failed attempts, 3 retries, 0 prevented attempts.
  **9 attempts remained** under the authorized maximum of 132.
- Dataset fingerprint:
  `99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.
- Corpus fingerprint:
  `5b652fe9240d43c5ae5f8b60f8ac6eda04e573e860cb986aa2ba69aaabda616d`.
- Selected development question-set fingerprint:
  `dbed7967292b094ba14050fac350f8bf4a5630e270bbe855e863a7b44eac5f96`.
- Manifest SHA-256:
  `26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448`.
- SQLite SHA-256:
  `b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152`.

Read-only validation exit 0 (`validation.exit.txt` and `validation.json`).
`SnapshotReplayProvider` checked schema/model/input compatibility, every
individual vector checksum, SQLite file checksum and integrity, and absence
of extra rows. Every replayed vector was finite, nonzero and 768-dimensional.
Manifest/report/log/SQLite bytes contained no approved credential; manifest
and report contained no raw development query text. Historical document-cache
SHA-256 remained
`6a62650c26efab09f95ba2b31eadd112cbeb64573d02a4cb74045e3ab5b2fc0e`.
The provider reports embedding calls, but no token-usage count is available;
no token total is inferred. Read-only Git branch, HEAD and status checks
exited 0 (`git-state.txt`); no source files were changed for this phase.

## Next boundary

The snapshot is ready for the next separately authorized development-only
offline comparison in Phase 3.5.3c. That comparison, any held-out evaluation,
parameter tuning and production activation remain outside this run. No
remaining snapshot-generation blocker was found.
