"""Build a bounded development-only semantic embedding snapshot; no database."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = ""  # Never connect to an application database.

from app.services.benchmark_snapshot_builder import SnapshotBuilderConfig, run_snapshot_builder


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        super().error("Invalid snapshot command arguments.")


def main(argv=None):
    parser = SafeArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--expected-fingerprint", required=True)
    parser.add_argument("--output", type=Path, required=True,
                        help="New snapshot directory; existing paths are refused")
    parser.add_argument("--split", choices=["development", "test"], required=True)
    parser.add_argument('--protocol', type=Path)
    parser.add_argument('--expected-protocol-sha256')
    parser.add_argument('--readiness-receipt', type=Path)
    parser.add_argument('--expected-readiness-sha256')
    parser.add_argument('--authorize-test-preparation', action='store_true')
    parser.add_argument("--model", required=True)
    parser.add_argument("--expected-document-embeddings", type=int, default=60)
    parser.add_argument("--expected-query-embeddings", type=int, default=60)
    parser.add_argument("--maximum-requests", type=int, default=132)
    parser.add_argument("--request-interval-seconds", type=float, default=1.0)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute-live", action="store_true")
    try:
        config = SnapshotBuilderConfig(**vars(parser.parse_args(argv)))
    except ValueError:
        parser.error("Invalid snapshot configuration; check development scope, model, output and budget.")
    try:
        result = run_snapshot_builder(config)
    except (Exception, KeyboardInterrupt):
        parser.exit(1, "Snapshot build did not complete. Check configuration and the incomplete build report.\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
