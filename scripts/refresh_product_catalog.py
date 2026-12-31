#!/usr/bin/env python3
"""Collect actual retailer SKUs, verify photos, and persist them in data/pc.db."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcbuilder.shops.market_catalog import DATA_DIR, PART_TYPES, saved_products  # noqa: E402
from pcbuilder.shops.quote_rules import retail_quote_valid, verified_price_info  # noqa: E402
from pcbuilder.shops.product_browser import market_products_response  # noqa: E402
from pcbuilder.runtime import DB_PATH  # noqa: E402
from pcbuilder.shops.price_history import record_prices  # noqa: E402
from pcbuilder.products.product_images import fetch_product_image, fetch_product_page_image, retailer_image_url  # noqa: E402
from pcbuilder.products.graphics_names import query_model_name  # noqa: E402
from pcbuilder.shops.retail_database import read_products, save_products  # noqa: E402
from pcbuilder.catalogs.part_catalog import CATALOGS  # noqa: E402

REPORT_PATH = ROOT / 'data' / 'retail_crawl_report.json'
MAX_PAGES = 20
PAUSE_SECONDS = 0.25  # Between the requests of one worker, to go easy on the shops.
CPU_BRANDING = re.compile(r'\b(?:Intel|AMD|Core|Ryzen|[3579])\b', re.I)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages', type=int, default=6)
    parser.add_argument('--start-page', type=int, default=1)
    parser.add_argument('--source', choices=('all', 'danawa', 'compuzone'), default='all')
    parser.add_argument('--types', default='cpu,gpu,mb,ram,storage,psu')
    parser.add_argument('--models', action='store_true', help='Also search reference CPU/GPU models')
    args = parser.parse_args()
    args.kinds = args.types.split(',')
    if any(kind not in PART_TYPES for kind in args.kinds):
        parser.error('Unknown component type')
    return args


def searches(args):
    """List the (kind, query, page) searches: the category pages, then each reference model."""
    pages = range(max(1, args.start_page), min(MAX_PAGES, max(1, args.pages)) + 1)
    tasks = [(kind, '', page) for kind in args.kinds for page in pages]
    if args.models and 'cpu' in args.kinds:
        tasks += [('cpu', CPU_BRANDING.sub(' ', part['name']).strip(), 1) for part in CATALOGS['cpu']]
    if args.models and 'gpu' in args.kinds:
        tasks += [('gpu', query_model_name(part['name']), 1) for part in CATALOGS['gpu']]
    return tasks


def collect(tasks, source):
    """Return the products with a current price by kind and id, and the searches that failed."""
    products, failures = {kind: {} for kind, _query, _page in tasks}, []

    def search(task):
        time.sleep(PAUSE_SECONDS)
        kind, query, page = task
        return market_products_response(kind, query, page, 40, True, source, persist=False)

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(search, task): task for task in tasks}
        for future in as_completed(futures):
            kind, query, page = futures[future]
            response = future.result()
            items = response.get('items', [])
            products[kind].update({
                row['id']: row for row in items
                if row.get('price_status') == 'verified' and verified_price_info(row)
                and retail_quote_valid(kind, row['name'], row)})
            if response.get('status') == 'unavailable':
                failures.append({'type': kind, 'query': query, 'page': page})
            print(f"{kind} {query or 'category'} page {page}: {len(items)}", flush=True)
    return products, failures


def with_photo(row):
    """Return the product with the address of a photo that really loads, or None."""
    for find_url in (lambda: retailer_image_url(row.get('image_url')), lambda: fetch_product_page_image(row['url'])):
        url = find_url()
        if url and fetch_product_image(url):
            return {**row, 'image_url': url, 'image_checked_at': datetime.now(timezone.utc).isoformat()}
    return None


def main():
    args = parse_args()
    before = {kind: len(saved_products(kind)) for kind in args.kinds}
    products, failures = collect(searches(args), args.source)
    report = {'before': before, 'fetched': {}, 'verified': {}, 'photo_failed': {}, 'external_failures': failures}
    for kind, rows in products.items():
        record_prices(DATA_DIR, rows.values())
        with ThreadPoolExecutor(max_workers=6) as pool:
            verified = [row for row in pool.map(with_photo, rows.values()) if row]
        save_products(DB_PATH, kind, verified)
        report['fetched'][kind] = len(rows)
        report['verified'][kind] = len(verified)
        report['photo_failed'][kind] = len(rows) - len(verified)
        print(f'{kind}: {len(verified)}/{len(rows)} price + photo verified and saved', flush=True)
    report['stored'] = {kind: len(rows) for kind, rows in read_products(DB_PATH).items()}
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
