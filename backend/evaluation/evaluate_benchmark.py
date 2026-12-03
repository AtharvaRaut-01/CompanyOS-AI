"""Evaluate saved development artifacts without database or provider access."""
import argparse
from pathlib import Path
from app.services.benchmark_reporting import evaluate_artifact, write_report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--dataset',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        report=evaluate_artifact(args.run,args.dataset)
        write_report(report,args.output)
    except (ValueError,OSError,KeyError,TypeError):
        parser.exit(1,'Evaluation rejected: check schema, fingerprint, provenance structure, question metadata and unused output directory.\n')
    print(f"Evaluated {report['execution']['attempted']} executions; security={report['security']['status']}; output={args.output}")


if __name__=='__main__':
    main()
