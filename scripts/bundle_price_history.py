#!/usr/bin/env python3
"""Add the prices that this installation recorded to the history that comes with the project."""
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcbuilder.common.files import write_atomically  # noqa: E402
from pcbuilder.shops.price_history import BUNDLED_NAME, recorded_prices  # noqa: E402


def read_bundle(path):
    """Return the bundled prices; a damaged file raises, so that it is never replaced by a shorter history."""
    return json.loads(gzip.decompress(path.read_bytes()))['prices'] if path.exists() else {}


def write_bundle(path, prices):
    ordered = {key: dict(sorted(prices[key].items())) for key in sorted(prices)}
    content = json.dumps({'prices': ordered}, separators=(',', ':'))
    write_atomically(path, gzip.compress(content.encode('utf-8'), mtime=0))


def bundle(folder):
    """Extend the bundled history in this folder and return how many days of products it has now."""
    path = folder / BUNDLED_NAME
    prices = read_bundle(path)
    for key, day, price in recorded_prices(folder):
        prices.setdefault(key, {})[day] = price
    write_bundle(path, prices)
    return sum(map(len, prices.values()))


if __name__ == '__main__':
    print(f"{bundle(ROOT / 'data')} daily prices in data/{BUNDLED_NAME}")
