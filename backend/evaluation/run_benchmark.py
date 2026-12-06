"""Offline sequential benchmark CLI. Owns a new disposable pgvector container."""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Before importing application modules: no application engine or provider secret.
os.environ['DATABASE_URL'] = ''

from app.services.benchmark_runner import BatchConfig, run_batch


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--expected-fingerprint', required=True)
    parser.add_argument('--output', type=Path, required=True, help='New run directory; existing directories are refused')
    parser.add_argument('--split', choices=['development', 'test'], default='development')
    parser.add_argument('--allow-held-out', action='store_true')
    parser.add_argument('--protocol', type=Path)
    parser.add_argument('--expected-protocol-sha256')
    parser.add_argument('--readiness-receipt', type=Path)
    parser.add_argument('--expected-readiness-sha256')
    parser.add_argument('--authorize-test-replay', action='store_true')
    parser.add_argument('--expected-snapshot-manifest-sha256')
    parser.add_argument('--expected-snapshot-sqlite-sha256')
    parser.add_argument('--strategy', choices=['exact_pgvector_cosine', 'hybrid_vector_lexical_rrf', 'hybrid_vector_lexical_or_rrf_v1'], default='exact_pgvector_cosine')
    parser.add_argument('--hybrid-vector-depth', type=int)
    parser.add_argument('--hybrid-lexical-depth', type=int)
    parser.add_argument('--hybrid-rrf-k', type=int)
    parser.add_argument('--provider', choices=['shake256-offline-v1', 'gemini-live', 'semantic-snapshot-v1'], default='shake256-offline-v1')
    parser.add_argument('--embedding-snapshot', type=Path, help='Finalized semantic snapshot directory for offline replay')
    parser.add_argument('--snapshot-model', help='Expected embedding model identifier for snapshot replay')
    parser.add_argument('--live-opt-in', action='store_true')
    parser.add_argument('--full-development', action='store_true')
    parser.add_argument('--request-interval-seconds', type=float, default=1.0)
    parser.add_argument('--maximum-requests', type=int)
    parser.add_argument('--smoke-document-id', dest='smoke_document_ids', action='append', default=[])
    parser.add_argument('--mode', choices=['retrieval_only', 'retrieval_and_generation'], default='retrieval_only')
    parser.add_argument('--top-k', type=int, default=5)
    parser.add_argument('--repetitions', type=int, default=1)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--question-id', dest='question_ids', action='append', default=[])
    parser.add_argument('--category', dest='categories', action='append', default=[])
    parser.add_argument('--role', dest='roles', choices=['employee', 'hr', 'admin'], action='append', default=[])
    args = vars(parser.parse_args(argv))
    try:
        config = BatchConfig(**args)
    except ValueError:
        parser.error('Invalid configuration: check fingerprint, limits, output separation and held-out opt-in.')
    try:
        result = run_batch(config)
    except (ValueError, RuntimeError, OSError):
        parser.exit(1, 'Benchmark did not complete. Check configuration, Docker availability and any incomplete run artifact.\n')
    print(result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
