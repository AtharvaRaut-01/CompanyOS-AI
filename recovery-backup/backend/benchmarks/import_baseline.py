"""Import only the repository's fixed synthetic baseline into the configured database."""
import json
from pathlib import Path
from app.database import SessionLocal
from app.services.benchmark_import import import_payload

BASELINE = Path(__file__).resolve().parent / 'results' / 'retrieval_baseline.json'


def main():
    if SessionLocal is None:
        raise SystemExit('DATABASE_URL is not configured.')
    try:
        with BASELINE.open(encoding='utf-8') as source:
            payload = json.load(source)
        with SessionLocal() as session:
            run, created = import_payload(session, payload)
            session.commit()
            print('Imported baseline.' if created else 'Baseline already imported.')
    except Exception:
        raise SystemExit('Baseline import failed; inspect artifact and database migration state.') from None


if __name__ == '__main__':
    main()
