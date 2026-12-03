"""Bounded benchmark queue orchestration; production worker owns transitions."""
import time


def drain_queue(snapshot, work, *, budget_exhausted=lambda: False,
                maximum_calls=120, maximum_seconds=900, stall_seconds=60,
                clock=time.monotonic, sleep=time.sleep):
    started = changed = clock()
    previous = None
    calls = 0
    while True:
        rows = snapshot()  # (id, status, attempts, ready, seconds_until_lease_expiry)
        now = clock()
        if now-started >= maximum_seconds:
            raise ValueError('benchmark_preparation_time_limit')
        if not rows:
            raise ValueError('benchmark_missing_ingestion_jobs')
        if all(row[3] for row in rows):
            return calls
        if any(row[1] == 'failed' for row in rows):
            raise ValueError('benchmark_permanent_ingestion_failure')
        if budget_exhausted():
            raise ValueError('benchmark_request_budget_exhausted')
        signature = tuple(row[:4] for row in rows)
        if signature != previous:
            previous, changed = signature, now
        delayed = any(row[1] == 'running' and row[4] > 0 for row in rows)
        if delayed:
            changed = now  # Lease waiting is expected inactivity, bounded by total time.
        eligible = any(not row[3] and (row[1] in ('pending', 'complete') or
                      row[1] == 'running' and row[4] <= 0) for row in rows)
        if not delayed and now-changed >= stall_seconds:
            raise ValueError('benchmark_ingestion_no_progress')
        if eligible:
            if calls >= maximum_calls:
                raise ValueError('benchmark_worker_invocation_limit')
            calls += 1
            work()
        # An empty claim is not completion. Re-read state after a bounded wait.
        sleep(min(1.0, max(0, maximum_seconds-(clock()-started))))
