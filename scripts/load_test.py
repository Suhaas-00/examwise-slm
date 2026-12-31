#!/usr/bin/env python3
"""Concurrent load test harness measuring latency percentiles and error rate against the eligibility pipeline."""
import argparse
import concurrent.futures
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle
from elig.common import load_spec, flatten
from elig.store.sqlite_store import SqliteFactStore


def _worker(args):
    db_path, spec_dir, sid, sem, course = args
    t0 = time.perf_counter()
    try:
        spec = load_spec(spec_dir)
        store = SqliteFactStore(db_path, data_kind='SYNTHETIC_DEMO')
        lk = store.lookup(sid, sem, course)
        res = [oracle.decide(spec, cid, lk.facts, lk.found) for cid in spec['topics']['ese_eligibility']['clauses']]
        _ = oracle.aggregate(spec, 'ese_eligibility', res)
        return time.perf_counter() - t0, None
    except Exception as e:
        return time.perf_counter() - t0, str(e)


def run_load_test(db_path: Path, spec_dir: Path, requests_n: int = 40, concurrency: int = 4) -> dict:
    # Use deterministic demo student lookup benchmark (oracle measures DB + rule path overhead, NOT GGUF CPU latency)
    tasks = [(db_path, spec_dir, 'SYN-0001', '2025-ODD', 'CS301') for _ in range(requests_n)]
    latencies, errors = [], []
    t_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as ex:
        for dt, err in ex.map(_worker, tasks):
            latencies.append(dt)
            if err:
                errors.append(err)
    total_s = time.perf_counter() - t_start
    lat_sorted = sorted(latencies)
    p95_idx = min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))
    return {
        'requests': requests_n,
        'concurrency': concurrency,
        'total_s': round(total_s, 4),
        'throughput_rps': round(requests_n / total_s, 2) if total_s else 0.0,
        'error_count': len(errors),
        'latency_mean_ms': round(statistics.mean(latencies) * 1000, 2),
        'latency_p95_ms': round(lat_sorted[p95_idx] * 1000, 2),
        'latency_max_ms': round(max(latencies) * 1000, 2),
        'note': 'Measures store + rule-evaluation overhead only; GGUF CPU inference latency is measured in reports/gguf_smoke.json (~12.3s mean).',
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default='data/demo.db')
    ap.add_argument('--requests', type=int, default=40)
    ap.add_argument('--concurrency', type=int, default=4)
    ap.add_argument('--out', default='reports/load_test.json')
    a = ap.parse_args(argv)
    rep = run_load_test(ROOT / a.db, ROOT / 'spec', requests_n=a.requests, concurrency=a.concurrency)
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))
    return 0 if rep['error_count'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
