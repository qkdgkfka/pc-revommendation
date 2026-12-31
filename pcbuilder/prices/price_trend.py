"""The prices of the parts somebody looks at, on the days they were seen at a shop.

A product that is new in the shops has no earlier prices to compare with. What
its model usually cost at the time stands in for them: over three months this
misses the real price of a graphics card by about 3 %, where an unchanged
price would miss it by 8 %.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import date
from statistics import median
from typing import Any, Dict, Iterable, List, Tuple

from ..products.product_metadata import normalize_browse_part_type
from ..shops import market_catalog
from ..shops.market_catalog import from_saved_products
from ..shops.price_history import price_history, product_key

Points = List[Tuple[int, int]]  # (Day number, price), the oldest first.

MAX_PRODUCTS = 30  # The parts of three recommended builds.
MAX_DAYS = 730
# The interface judges the price of the last six months, and only by this much of a record.
JUDGED_DAYS = 182
NEEDED_PRICES = 3
NEEDED_DAYS = 14
# A price tells what a product cost within a week, and three products what its model usually cost.
NEAR_DAYS = 7
NEEDED_PRODUCTS = 3


@from_saved_products
def _products_by_model(_kind, rows):
    """Return the model of each product, and the products of each model."""
    models = {product_key(row): row['performance_ref_id'] for row in rows if row.get('performance_ref_id')}
    products: Dict[str, List[str]] = {}
    for key, model in models.items():
        products.setdefault(model, []).append(key)
    return models, products


def _same_model(kind: str, key: str) -> List[str]:
    models, products = _products_by_model(kind)
    return [other for other in products.get(models.get(key), ()) if other != key]


def is_short(recent: Points) -> bool:
    return len(recent) < NEEDED_PRICES or recent[-1][0] - recent[0][0] < NEEDED_DAYS


def _prices_near(products: Iterable[Points], day: int) -> List[int]:
    """Return what each product cost on a day, as far as it was seen at about that time."""
    prices = []
    for points in products:
        after = bisect_left(points, (day, 0))
        close = [(abs(seen - day), price) for seen, price in points[max(0, after - 1):after + 1]
                 if abs(seen - day) <= NEAR_DAYS]
        if close:
            prices.append(min(close)[1])
    return prices


def earlier_prices(recent: Points, others: Iterable[Points]) -> Points:
    """Continue a record into the past, the way the usual price of the same model went."""
    first, price = recent[0]
    others = list(others)
    days = sorted({day for points in others for day, _price in points if recent[-1][0] - JUDGED_DAYS < day < first})
    prices = {day: _prices_near(others, day) for day in days}
    # A day on which few of the products were seen says more about those few than about the model.
    needed = max([NEEDED_PRODUCTS, *(len(seen) / 2 for seen in prices.values())])
    usual = median([price, *_prices_near(others, first)])
    return [(day, round(price * median(seen) / usual)) for day, seen in prices.items() if len(seen) >= needed]


def _old_and_recent(points: Points) -> Tuple[Points, Points]:
    start = bisect_left(points, (points[-1][0] - JUDGED_DAYS + 1, 0)) if points else 0
    return points[:start], points[start:]


def _histories(keys: Iterable[str]) -> Dict[str, Points]:
    return {key: [(date.fromisoformat(day).toordinal(), price) for day, price in prices]
            for key, prices in price_history(market_catalog.DATA_DIR, keys).items()}


def _described(points: Points, **notes: Any) -> List[Dict[str, Any]]:
    return [{'date': date.fromordinal(day).isoformat(), 'price': price, **notes} for day, price in points]


def price_history_response(body: Any) -> Dict[str, Any]:
    """Return the known prices of each requested product, the oldest first."""
    items = body.get('items') if isinstance(body, dict) else None
    requested = [(item.get('id'), normalize_browse_part_type(item.get('type')), product_key(item))
                 for item in items[:MAX_PRODUCTS] if isinstance(item, dict)] if isinstance(items, list) else []
    records = {key: _old_and_recent(points[-MAX_DAYS:])
               for key, points in _histories({key for _id, _kind, key in requested if key}).items()}
    same_model = {key: _same_model(kind, key) for _id, kind, key in requested
                  if key and records[key][1] and is_short(records[key][1])}
    others = _histories({other for keys in same_model.values() for other in keys})

    def points_of(key):
        old, recent = records.get(key, ((), ()))
        earlier = earlier_prices(recent, [others[other] for other in same_model[key]]) if key in same_model else ()
        return _described(old) + _described(earlier, estimated=True) + _described(recent)

    return {'results': [{'id': item_id, 'points': points_of(key)} for item_id, _kind, key in requested]}
