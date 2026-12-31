"""Measure catalog preparation using unchanged local data and no retailer requests."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time


def timed(action):
    """Return the result of the action and how many milliseconds it took."""
    start = time.perf_counter()
    result = action()
    return result, (time.perf_counter() - start) * 1000


def measure(project, iterations):
    sys.path.insert(0, str(project))
    from pcbuilder.web.catalog import catalog_response
    from pcbuilder.prices.database import load_db_cache

    load_db_cache()
    catalog, first = timed(lambda: catalog_response(compact=True))
    repeats = []
    for _ in range(iterations):
        repeated, milliseconds = timed(lambda: catalog_response(compact=True))
        assert repeated == catalog
        repeats.append(milliseconds)
    raw = json.dumps(catalog, ensure_ascii=False, sort_keys=True).encode()
    return {
        'project': str(project), 'iterations': iterations,
        'compact_catalog_cold_ms': round(first, 3),
        'compact_catalog_warm_median_ms': round(statistics.median(repeats), 3),
        'compact_catalog_warm_samples_ms': [round(value, 3) for value in repeats],
        'catalog_sha256': hashlib.sha256(raw).hexdigest(),
        'catalog_raw_bytes': len(raw), 'catalog_gzip_bytes': len(gzip.compress(raw, mtime=0)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--iterations', type=int, default=10)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error('--iterations must be positive')
    result = json.dumps(measure(args.project.resolve(), args.iterations), indent=2)
    if args.output:
        args.output.write_text(result + '\n', encoding='utf-8')
    print(result)


if __name__ == '__main__':
    main()
