"""Fill the price database with prices of Danawa and with benchmarks from web pages or a CSV file.

    python3 crawl_data.py crawl-prices --limit 10
    python3 crawl_data.py import-csv measurements.csv
    python3 crawl_data.py crawl

The live search of the server matches names more strictly (`pcbuilder/shops/quote_rules.py`).
"""
from __future__ import annotations

import argparse
from contextlib import closing
import csv
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple
from urllib.parse import urljoin

from pcbuilder.common.downloads import download_source
from pcbuilder.common.markup import read_all
from pcbuilder.paths import DATA_DIR
from pcbuilder.prices.database import create_tables, upsert_component
from pcbuilder.products.product_metadata import part_kind
from pcbuilder.products.product_parsing import (
    model_tokens_from_text,
    normalize_whitespace as clean_text,
    parse_price_value,
    PRODUCT_VARIANT_TOKENS,
    remove_product_marketing_terms,
    strip_html_tags,
)
from pcbuilder.shops.quote_rules import DANAWA_CATEGORY_IDS, danawa_search_url, REJECTED_WORDS
from pcbuilder.shops.retailer_parsing import (
    append_danawa_query_suffix,
    danawa_category_label_matches,
    danawa_gpu_name_rejected,
    danawa_regex_products,
    danawa_soup_products,
    danawa_url_category_id,
)

try:
    from bs4 import BeautifulSoup
except ImportError:  # It is optional.
    BeautifulSoup = None

Product = Dict[str, Any]

DB_PATH = DATA_DIR / 'pc.db'
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (compatible; PCBenchBot/1.0; +contact@example.com)',
    'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.7,en;q=0.6',
}

# Pages with benchmark tables: the kind of page, its address, the component and its type.
# A page of TechPowerUp ('tpu') names its columns differently than others ('generic').
SOURCE_URLS: List[Tuple[str, str, str, str]] = []

PRICE_TARGETS = [(kind, name) for kind, names in {
    'GPU': (
        'NVIDIA GeForce RTX 4090', 'NVIDIA GeForce RTX 4080 Super', 'NVIDIA GeForce RTX 4070 Ti Super',
        'NVIDIA GeForce RTX 4070 Super', 'NVIDIA GeForce RTX 4070', 'NVIDIA GeForce RTX 4060 Ti',
        'NVIDIA GeForce RTX 4060', 'NVIDIA GeForce RTX 3080', 'NVIDIA GeForce RTX 3070', 'NVIDIA GeForce RTX 3060',
        'AMD Radeon RX 7900 XTX', 'AMD Radeon RX 7900 XT', 'AMD Radeon RX 7900 GRE', 'AMD Radeon RX 7800 XT',
        'AMD Radeon RX 7700 XT', 'AMD Radeon RX 7600 XT', 'AMD Radeon RX 7600', 'AMD Radeon RX 6800 XT',
        'AMD Radeon RX 6700 XT', 'AMD Radeon RX 6600',
    ),
    'CPU': (
        'AMD Ryzen 5 5600', 'AMD Ryzen 7 5700X', 'Intel Core i5-12400F', 'Intel Core i5-13600KF', 'Intel Core i9-14900K',
        'Intel Core i7-14700K', 'Intel Core i5-14600K', 'Intel Core i5-14400', 'Intel Core i9-13900K',
        'Intel Core i7-13700K', 'Intel Core i5-13600K', 'Intel Core i5-13400F', 'Intel Core i3-13100F',
        'Intel Core i7-1365U', 'Intel Core i5-1335U', 'Intel Core i3-1315U', 'AMD Ryzen 9 7950X', 'AMD Ryzen 7 7800X3D',
        'AMD Ryzen 7 7700X', 'AMD Ryzen 5 7600X', 'AMD Ryzen 7 9700X', 'AMD Ryzen 5 5600X', 'Intel Core Ultra 5 245K',
    ),
    'RAM': ('DDR4 16GB 3200', 'DDR4 32GB 3200', 'DDR5 32GB 6000', 'DDR5 64GB 6000'),
    'MB': ('B550 ATX', 'B650 ATX', 'B760 ATX DDR4', 'B760 ATX DDR5', 'Z890 ATX'),
    'STORAGE': ('NVMe SSD 1TB', 'NVMe SSD 2TB', 'NVMe SSD 4TB'),
    'PSU': ('650W 80+ Bronze', '750W 80+ Gold', '850W 80+ Gold', '1000W 80+ Gold'),
}.items() for name in names]

# Roughly what a card costs in won. A listing far from it is an accessory or a bundle.
PRICE_HINTS = {
    'nvidia geforce rtx 4090': 2200000, 'nvidia geforce rtx 4080 super': 1060000,
    'nvidia geforce rtx 4070 ti super': 800000, 'nvidia geforce rtx 4070 super': 580000,
    'nvidia geforce rtx 4070': 500000, 'nvidia geforce rtx 4060 ti': 370000, 'nvidia geforce rtx 4060': 260000,
    'nvidia geforce rtx 3080': 600000, 'nvidia geforce rtx 3070': 380000, 'nvidia geforce rtx 3060': 280000,
    'amd radeon rx 7900 xtx': 1100000, 'amd radeon rx 7900 xt': 950000, 'amd radeon rx 7900 gre': 700000,
    'amd radeon rx 7800 xt': 620000, 'amd radeon rx 7700 xt': 430000, 'amd radeon rx 7600 xt': 380000,
    'amd radeon rx 7600': 300000, 'amd radeon rx 6800 xt': 550000, 'amd radeon rx 6700 xt': 330000,
    'amd radeon rx 6600': 190000,
}

# ---------------------------------------------------------------- names, resolutions and settings


# The names under which benchmarks are stored.
GPU_NAMES = (
    'NVIDIA RTX 4090', 'NVIDIA RTX 4080 Super', 'NVIDIA RTX 4080', 'NVIDIA RTX 4070 Ti Super', 'NVIDIA RTX 4070 Ti',
    'NVIDIA RTX 4070 Super', 'NVIDIA RTX 4070', 'NVIDIA RTX 4060 Ti', 'NVIDIA RTX 4060', 'NVIDIA RTX 3090',
    'NVIDIA RTX 3080 12GB', 'NVIDIA RTX 3080', 'NVIDIA RTX 3070', 'NVIDIA RTX 3060 Ti', 'NVIDIA RTX 3060',
    'NVIDIA GTX 1660 Super', 'NVIDIA GTX 1660',
    'AMD RX 7900 XTX', 'AMD RX 7900 XT', 'AMD RX 7900 GRE', 'AMD RX 7800 XT', 'AMD RX 7700 XT', 'AMD RX 7600 XT',
    'AMD RX 7600', 'AMD RX 6900 XT', 'AMD RX 6800 XT', 'AMD RX 6800', 'AMD RX 6700 XT', 'AMD RX 6600 XT',
    'AMD RX 6600', 'AMD RX 6500 XT',
)
_GPU_NAME_BY_MODEL = {name.split(' ', 1)[1].lower(): name for name in GPU_NAMES}
_MAKER_PREFIX = re.compile(r'^(?:nvidia\s+)?(?:geforce\s+)?(?:amd\s+)?(?:radeon\s+)?')
_RESOLUTIONS = {
    '1080p': '1080', 'fhd': '1080', '1920x1080': '1080', 'full hd': '1080',
    '1440p': '1440', 'qhd': '1440', '2560x1440': '1440',
    '4k': '2160', 'uhd': '2160', '3840x2160': '2160',
}
_SETTINGS = {
    'ultra': 'ultra', 'max': 'ultra', 'high': 'high', 'medium': 'medium', 'mid': 'medium', 'low': 'low', 'min': 'low',
}


def normalize_gpu_name(raw: str) -> str:
    """Return the name under which a card is stored, or the name itself for another card."""
    model = _MAKER_PREFIX.sub('', clean_text(raw).lower())
    return _GPU_NAME_BY_MODEL.get(model, raw.strip())


def normalize_resolution(raw: str) -> str:
    text = raw.lower()
    known = next((resolution for name, resolution in _RESOLUTIONS.items() if name in text), None)
    stated = re.search(r'\d{3,4}\s*x\s*(\d{3,4})', text) or re.search(r'(\d{3,4})', text)
    height = int(stated[1]) if stated else 0
    return known or ('2160' if height >= 2000 else '1440' if height >= 1350 else '1080')


def normalize_setting(raw: str) -> str:
    text = raw.lower()
    return next((setting for name, setting in _SETTINGS.items() if name in text), 'high')


def to_float(text: str) -> Optional[float]:
    number = re.search(r'\d[\d,]*\.?\d*', text.replace(' ', ''))
    return float(number[0].replace(',', '')) if number else None

# ---------------------------------------------------------------- which listing of Danawa is the wanted part


def danawa_category_matches(part_type: str, category: str) -> bool:
    return danawa_category_label_matches(clean_text(part_type).lower(), clean_text(category).lower(), extended_types=False)


def danawa_url_category_matches(part_type: str, url: str) -> bool:
    kind, category = part_kind(part_type), danawa_url_category_id(url)
    if kind == 'gpu':
        return category in DANAWA_CATEGORY_IDS['gpu']
    return kind != 'storage' or not category or category in DANAWA_CATEGORY_IDS['storage']


def danawa_query_for_part(query: str, part_type: str) -> str:
    return append_danawa_query_suffix(clean_text(query), clean_text(part_type).lower())


def danawa_name_rejected(part_type: str, product_name: str, category: str = '') -> bool:
    """Tell whether a name is that of an accessory or a complete computer."""
    kind, name = part_kind(part_type), clean_text(product_name).lower()
    if kind == 'gpu':
        return danawa_gpu_name_rejected(name)
    if kind not in ('ram', 'storage', 'psu') or clean_text(category) and danawa_category_matches(part_type, category):
        return False
    return any(word in name for word in REJECTED_WORDS[kind])


def product_model_tokens(name: str) -> set:
    return model_tokens_from_text(clean_text(name.lower()))


def _variant_tokens(name: str) -> set:
    return PRODUCT_VARIANT_TOKENS & set(re.sub(r'[^a-z0-9]+', ' ', name.lower()).split())


def compatible_product_name(query: str, product_name: str) -> bool:
    """Tell whether two names may mean the same model, as far as both state one."""
    wanted, offered = product_model_tokens(query), product_model_tokens(product_name)
    if not wanted or not offered:
        return True
    return bool(wanted & offered) and _variant_tokens(query) == _variant_tokens(product_name)


def _words(name: str) -> set:
    return set(clean_text(remove_product_marketing_terms(name)).split())


def usual_price(query: str) -> int:
    """Return roughly what a card costs, by the most similar known name, or 0."""
    name = clean_text(query).lower()
    if name in PRICE_HINTS:
        return PRICE_HINTS[name]
    wanted = _words(name)
    similarity = {known: len(wanted & _words(known)) / max(1, len(wanted | _words(known))) for known in PRICE_HINTS}
    best = max(similarity, key=similarity.__getitem__)
    return PRICE_HINTS[best] if similarity[best] >= 0.4 else 0


def price_sane_for_part(part_type: str, price: int, query: str) -> bool:
    if part_kind(part_type) != 'gpu':
        return price >= 1000
    usual = usual_price(query)
    return max(70000, int(usual * 0.45)) <= price <= int(usual * 1.85) if usual else price >= 80000


def danawa_candidate_valid(part_type: str, query: str, product_name: str, category: str, url: str, price: int) -> bool:
    kind = part_kind(part_type)
    labelled, linked = danawa_category_matches(part_type, category), danawa_url_category_matches(part_type, url)
    # A graphics card must be known as one. For other parts only a category that contradicts counts.
    if not (labelled or linked if kind == 'gpu' else labelled and linked):
        return False
    if kind == 'storage' and 'nvme' in query.lower() and not any(
            word in product_name.lower() for word in ('nvme', 'm.2', 'm2')):
        return False
    return (not danawa_name_rejected(part_type, product_name, category)
            and (not query or not product_name or compatible_product_name(query, product_name))
            and price_sane_for_part(part_type, price, query))


def _cheapest(products: Iterable[Product], query: str, part_type: str) -> Optional[Product]:
    valid = [product for product in products if danawa_candidate_valid(
        part_type, query, product['name'], product['category'], product['url'], product['price'])]
    return min(valid, default=None, key=lambda product: (product['price'], len(product['name'])))


def _price_in_text(text: str, search_url: str) -> Optional[Product]:
    price = re.search(r'(\d[\d,]{4,})\s*원', text)
    return {'name': '', 'price': parse_price_value(price[1]), 'url': search_url} if price else None


def parse_danawa_top_product_regex(html: str, search_url: str, query: str = '', part_type: str = '') -> Optional[Product]:
    """Return the cheapest valid product of a result page. Without a type, any price on the page is better than none."""
    cheapest = _cheapest(danawa_regex_products(html, search_url, clean_text=clean_text), query, part_type)
    return cheapest or (None if part_type else _price_in_text(clean_text(strip_html_tags(html)), search_url))


def parse_danawa_top_product(html: str, search_url: str, query: str = '', part_type: str = '') -> Optional[Product]:
    """Do the same with BeautifulSoup, where it is installed: it also understands the page of a single product."""
    if BeautifulSoup is None:
        return parse_danawa_top_product_regex(html, search_url, query, part_type)
    soup = BeautifulSoup(html, 'html.parser')
    cheapest = _cheapest(danawa_soup_products(soup, search_url, clean_text=clean_text), query, part_type)
    if cheapest:
        return cheapest
    shown = soup.select_one('.price_sect strong, .prod_pricelist strong, .prod_price strong')
    price = parse_price_value(shown.get_text(' ')) if shown else None
    if price:
        link = soup.select_one(".prod_name a, a[name='productName'], a")
        href, name = (link.get('href'), clean_text(link.get_text(' '))) if link else ('', '')
        url = urljoin(search_url, href) if href else search_url
        if danawa_candidate_valid(part_type, query, name, '', url, price):
            return {'name': name, 'price': price, 'url': url}
    return (None if part_type else _price_in_text(soup.get_text(' '), search_url)) or parse_danawa_top_product_regex(
        html, search_url, query, part_type)

# ---------------------------------------------------------------- tables with benchmarks


class BenchmarkRow(NamedTuple):
    game: str
    resolution: str
    setting: str
    avg_fps: float
    low1_fps: Optional[float]


_TABLE = re.compile(r'<table\b', re.I)
# What the title of a column contains.
_COLUMNS = {
    'game': ('game', 'title'), 'resolution': ('res',), 'setting': ('setting', 'quality', 'preset'),
    'average': ('average', 'avg'), 'low': ('1%', 'minimum'),
}
_TPU_COLUMNS = {**_COLUMNS, 'resolution': ('resol', '1080', '1440'), 'low': ('1%', 'min', 'low')}


def _tables(html: str) -> Iterator[Tuple[List[str], List[List[str]]]]:
    """Yield the titles of the columns and the other rows of each table."""
    for table in read_all(html, _TABLE):
        rows = [[cell.text(' ') for cell in row.inside('td', 'th')] for row in table.inside('tr')]
        if rows:
            yield [title.lower() for title in rows[0]], rows[1:]


def parse_benchmark_tables(html: str, page_kind: str = 'generic') -> List[BenchmarkRow]:
    """Read every row with an average frame rate."""
    # TechPowerUp has a "Low Quality" before the "1% Low": there the last matching column counts.
    words, chosen = (_TPU_COLUMNS, -1) if page_kind == 'tpu' else (_COLUMNS, 0)
    found = []
    for titles, rows in _tables(html):
        matching = {field: [index for index, title in enumerate(titles) if any(name in title for name in names)]
                    for field, names in words.items()}
        columns = {field: indexes[chosen] for field, indexes in matching.items() if indexes}
        for cells in rows:
            values = {field: cells[index] for field, index in columns.items() if index < len(cells)}
            average = to_float(values.get('average', ''))
            if average is not None:
                found.append(BenchmarkRow(
                    values.get('game', 'Unknown'), normalize_resolution(values.get('resolution', '1080p')),
                    normalize_setting(values.get('setting', 'High')), average, to_float(values.get('low', ''))))
    return found

# ---------------------------------------------------------------- storing


def fetch_html(url: str) -> str:
    """Download a page, with two more attempts if the connection fails."""
    for pause in (1, 2):
        try:
            return download_source(url, headers=HEADERS, timeout=20).text()
        except OSError:
            time.sleep(pause)
    return download_source(url, headers=HEADERS, timeout=20).text()


def store_benchmarks(conn: sqlite3.Connection, part_type: str, name: str, rows: Iterable[BenchmarkRow], source_url: str) -> None:
    component = upsert_component(conn, part_type, name)
    conn.executemany("""
        INSERT OR REPLACE INTO benchmarks(component_id, game, resolution, setting, avg_fps, low1_fps, source_url)
        VALUES (?,?,?,?,?,?,?)
    """, ((component, *row, source_url) for row in rows))


def import_csv(path: Path, db_path: Path = DB_PATH) -> int:
    """Store the measurements of a CSV file, all of them or none, and return how many there were.

    The columns component_name, game and avg_fps are required, while component_type, resolution, setting,
    low1_fps and source_url are optional:

        component_name,component_type,game,resolution,setting,avg_fps,low1_fps,source_url
        "NVIDIA RTX 4090",GPU,valorant,1080,low,540,480,https://...
    """
    count = 0
    with closing(sqlite3.connect(db_path)) as conn, conn, open(path, newline='', encoding='utf-8-sig') as file:
        for line in csv.DictReader(file):
            values = {column: text.strip() for column, text in line.items() if column and text and text.strip()}
            name, game = normalize_gpu_name(values.get('component_name', '')), clean_text(values.get('game', ''))
            average = to_float(values.get('avg_fps', ''))
            if not name or not game or average is None:
                continue
            row = BenchmarkRow(game, normalize_resolution(values.get('resolution', '1080p')),
                               normalize_setting(values.get('setting', 'high')), average, to_float(values.get('low1_fps', '')))
            store_benchmarks(conn, values.get('component_type', 'GPU'), name, [row], values.get('source_url', 'csv_import'))
            count += 1
    print(f'[import-csv] Imported {count} rows from {path}')
    return count


def crawl_all(db_path: Path = DB_PATH) -> None:
    """Store the benchmarks of all pages in SOURCE_URLS."""
    if not SOURCE_URLS:
        print('[warn] SOURCE_URLS in crawl_data.py is empty, so there is no page to read.')
        print('       Add pages with benchmark tables to it, or use import-csv to load a CSV file.')
        return
    create_tables(db_path)
    total = 0
    with closing(sqlite3.connect(db_path)) as conn:
        for page_kind, url, name, part_type in SOURCE_URLS:
            print(f'[crawl] {name} ({page_kind}) ← {url}')
            try:
                rows = parse_benchmark_tables(fetch_html(url), page_kind)
                with conn:
                    store_benchmarks(conn, part_type, normalize_gpu_name(name), rows, url)
                total += len(rows)
                print(f'  [ok] Stored {len(rows)} benchmark rows' if rows else f'  [warn] No benchmark rows in {url}')
            except Exception as error:  # The next page may still work.
                print(f'  [error] {error}')
            time.sleep(2)
    print(f'\n[done] Total benchmark rows stored: {total}')


def crawl_danawa_price(conn: sqlite3.Connection, part_type: str, name: str) -> bool:
    """Store the lowest price that Danawa lists for a part, and tell whether there was one."""
    search_url = danawa_search_url(danawa_query_for_part(name, part_type))
    product = parse_danawa_top_product(fetch_html(search_url), search_url, name, part_type)
    if not product:
        print(f'  [warn] price not found: {name}')
        return False
    with conn:
        conn.execute('INSERT OR IGNORE INTO prices(component_id, shop, currency, price, url) VALUES (?,?,?,?,?)',
                     (upsert_component(conn, part_type, name), 'Danawa', 'KRW', product['price'], product['url']))
    print(f'  [ok] {name}: {product["price"]:,} KRW ({product["name"] or name})')
    return True


def crawl_prices(db_path: Path = DB_PATH, limit: int = 0, delay: float = 1.0) -> None:
    """Store the current prices of PRICE_TARGETS, or only of the first ones."""
    create_tables(db_path)
    targets = PRICE_TARGETS[:limit] if limit > 0 else PRICE_TARGETS
    stored = 0
    with closing(sqlite3.connect(db_path)) as conn:
        for part_type, name in targets:
            print(f'[price] {name}')
            try:
                stored += crawl_danawa_price(conn, part_type, name)
            except Exception as error:  # The next part may still work.
                print(f'  [error] {error}')
            time.sleep(max(0.0, delay))
    print(f'\n[done] Price rows stored: {stored}/{len(targets)}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=DB_PATH, help='SQLite database')
    commands = parser.add_subparsers(dest='command')
    commands.add_parser('crawl', help='store the benchmarks of the pages in SOURCE_URLS')
    prices = commands.add_parser('crawl-prices', help='store current prices of Danawa')
    prices.add_argument('--limit', type=int, default=0, help='how many parts to look up, 0 for all')
    prices.add_argument('--delay', type=float, default=1.0, help='seconds between two requests')
    table = commands.add_parser('import-csv', help='store the benchmarks of a CSV file')
    table.add_argument('csv_path', type=Path)
    commands.add_parser('init-db', help='only create the tables')
    args = parser.parse_args()
    if args.command == 'crawl':
        crawl_all(args.db)
    elif args.command == 'crawl-prices':
        crawl_prices(args.db, args.limit, args.delay)
    elif args.command == 'import-csv':
        create_tables(args.db)
        import_csv(args.csv_path, args.db)
    elif args.command == 'init-db':
        create_tables(args.db)
        print(f'DB initialised at {args.db}')
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
