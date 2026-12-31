"""Compare search/recommend processing with fixed seller latency and disposable data."""
import argparse
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
import time

SELLER_SECONDS = .02
REPEATS = 10
RECOMMENDATION = {'budget': 3000000, 'game': 'cyberpunk2077', 'resolution': '1440'}
# Few parts per category keep the ranking itself small and repeatable.
CHOSEN_PARTS = {
    'gpu': {'gpu_rtx5060', 'gpu_rtx5070', 'gpu_rtx5080'},
    'cpu': {'cpu_r5_7600', 'cpu_r7_9800x3d'},
    'ram': {'ram_32_ddr5', 'ram_64_ddr5'},
}


def seller_inventory(catalogs):
    """Return reference parts as if a shop had just listed them."""
    observed = datetime.now(timezone.utc).isoformat()
    inventory = {}
    for kind in ('cpu', 'gpu', 'ram', 'mb', 'storage', 'psu'):
        rows = [row for row in copy.deepcopy(catalogs[kind]) if kind not in CHOSEN_PARTS or row['id'] in CHOSEN_PARTS[kind]]
        if kind == 'mb':
            rows = [row for row in rows if row.get('socket') == 'AM5' and row.get('ram_type') == 'DDR5']
        inventory[kind] = [
            dict(row, product_name=row['name'], price_status='verified', price_source='danawa_live',
                 price_checked_at=observed, url=f'https://prod.danawa.com/info/?pcode={index + 100}',
                 image_url=f'https://img.danuri.io/fixture-{index}.jpg')
            for index, row in enumerate(rows)]
    return inventory


def timed(action):
    """Return the first result, and the milliseconds of the first and the median repeated run."""
    times = []
    for _ in range(REPEATS + 1):
        start = time.perf_counter()
        result = action()
        times.append((time.perf_counter() - start) * 1000)
        if len(times) == 1:
            first = result
    return first, round(times[0], 3), round(statistics.median(times[1:]), 3)


def measure(server, patch_backend, patch_saved_products):
    inventory = seller_inventory(server.CATALOGS)
    calls = []

    def seller(kind, _query, _page, _limit, provider, *_rest):
        calls.append(provider)
        time.sleep(SELLER_SECONDS)
        return {'items': inventory[kind], 'status': 'live', 'has_more': False,
                'source_url': 'https://example.com/fixture', 'cached': False}

    with patch_backend(server, 'market_source_page', side_effect=seller), patch_saved_products():
        search, search_first, search_again = timed(
            lambda: server.market_products_response('cpu', 'Ryzen', source='all', persist=False))
    server.RECOMMENDATION_CACHE.clear()
    with patch_backend(server, 'verified_recommendation_inventory', return_value=inventory) as retailer:
        recommendation, recommend_first, recommend_again = timed(lambda: server.recommend(dict(RECOMMENDATION)))
    plans = recommendation['results']
    return {
        'fixture_provider_latency_ms': round(SELLER_SECONDS * 1000), 'search_first_ms': search_first,
        'search_warm_median_ms': search_again,
        'search_items': len(search['items']), f'search_seller_calls_for_{REPEATS + 1}_requests': len(calls),
        'recommend_first_ms': recommend_first, 'recommend_warm_median_ms': recommend_again,
        f'recommend_inventory_calls_for_{REPEATS + 1}_requests': retailer.call_count,
        'tier_totals': {tier: plan.get('totalPrice') for tier, plan in plans.items()},
        'tier_high_fps': {tier: plan.get('fps', {}).get('fps_by_option', {}).get('high') for tier, plan in plans.items()},
        'tier_parts': {tier: {kind: part['id'] for kind, part in plan.get('parts', {}).items()}
                       for tier, plan in plans.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    sys.path[:0] = [str(args.project.resolve()), str(Path(__file__).resolve().parents[1] / 'tests')]
    from backend_patch import patch_backend, patch_saved_products
    from pcbuilder.performance import game_database
    from pcbuilder.prices import database
    from pcbuilder import runtime
    import services as server

    with tempfile.TemporaryDirectory(prefix='pc-request-bench-') as directory:
        path = Path(directory) / 'pc.db'
        shutil.copy2(args.project / 'data/pc.db', path)
        runtime.DB_PATH = game_database.DB_PATH = path
        database.load_db_cache()
        result = json.dumps(measure(server, patch_backend, patch_saved_products), indent=2)
    if args.output:
        args.output.write_text(result + '\n', encoding='utf-8')
    print(result)


if __name__ == '__main__':
    main()
