"""Evaluate saved development artifacts without database or provider access."""
import argparse
from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['DATABASE_URL'] = ''
from app.services.benchmark_reporting import evaluate_artifact, write_report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path)
    parser.add_argument('--locked-run',type=Path,action='append',default=[])
    parser.add_argument('--protocol',type=Path)
    parser.add_argument('--expected-protocol-sha256')
    parser.add_argument('--readiness-receipt',type=Path)
    parser.add_argument('--expected-readiness-sha256')
    parser.add_argument('--authorize-test-scoring',action='store_true')
    parser.add_argument('--dataset',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.locked_run or args.authorize_test_scoring:
            from app.services.benchmark_heldout import authorize
            from app.services.benchmark_heldout_scoring import score_locked_runs
            if args.run: raise ValueError('Choose development run or three locked test runs')
            access=authorize(protocol_path=args.protocol,expected_protocol_sha256=args.expected_protocol_sha256,
                readiness_receipt=args.readiness_receipt,expected_readiness_sha256=args.expected_readiness_sha256,
                explicit=args.authorize_test_scoring,action='score')
            report=score_locked_runs(args.locked_run,args.dataset,args.output,access)
            print('Held-out scoring status='+report['status'])
            return 0 if report['status']=='PASS' else 1
        if args.run is None: raise ValueError('A run is required')
        report=evaluate_artifact(args.run,args.dataset)
        write_report(report,args.output)
    except (ValueError,OSError,KeyError,TypeError):
        parser.exit(1,'Evaluation rejected: check schema, fingerprint, provenance structure, question metadata and unused output directory.\n')
    print(f"Evaluated {report['execution']['attempted']} executions; security={report['security']['status']}; output={args.output}")


if __name__=='__main__':
    main()
