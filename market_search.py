"""Pages of search results, assembled from the fixed-size pages of several retailers.

A short-lived snapshot remembers which products were delivered, so that grouped
options, saved quotes and repeated rows cannot move or repeat on later pages.
"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass, field
from threading import RLock
import time
from typing import Any, Callable, Dict, Iterable, List, Set

Row = Dict[str, Any]

SEARCH_SECONDS = 12
MAX_ROUNDS = 6
UNUSABLE = ('unavailable', 'stale')


def timed_out(source_url: str = '') -> Row:
    return {'items': [], 'has_more': True, 'status': 'unavailable', 'source_url': source_url, 'cached': False,
            'error_kind': 'timeout', 'error': '판매처 조회 제한 시간을 초과했습니다.'}


@dataclass
class _Source:
    """How far the result pages of one retailer have been read."""
    next_page: int = 1
    more: bool = True
    seen: Set[Any] = field(default_factory=set)
    result: Row = field(default_factory=dict)

    def advance(self, result: Row, keys: Set[Any]) -> None:
        # A page can be empty because of the filters although more follow. The
        # same products again mean that the retailer ignores the page number.
        fresh = result.get('query_stream') or not keys or bool(keys - self.seen)
        usable = result.get('continue_search') or result['status'] not in UNUSABLE
        self.next_page += 1
        self.more = bool(result.get('has_more') and fresh and usable)
        self.seen |= keys
        self.result = result


class ProductPager:
    """The results of one search. `fetch(provider, page, deadline)` reads one page of a retailer."""

    def __init__(self, providers: Iterable[str], fetch: Callable[[str, int, float], Row],
                 saved: Callable[[], Iterable[Row]], matches: Callable[[Row], bool],
                 identity: Callable[[Row], Any], sort: str = 'popular'):
        self.created_at = time.monotonic()
        self.lock = RLock()
        self.rows: Dict[Any, Row] = {}  # In the order found, by product.
        self._sources = {provider: _Source() for provider in providers}
        self._fetch, self._saved, self._matches, self._identity = fetch, saved, matches, identity
        self._sort = sort
        self._delivered: Set[Any] = set()
        self._pages: List[Row] = []

    @property
    def complete(self) -> bool:
        return not any(source.more for source in self._sources.values())

    def page(self, number: int, limit: int, deadline: float = 0) -> Row:
        deadline = deadline or time.monotonic() + SEARCH_SECONDS
        if not self.lock.acquire(timeout=max(0, deadline - time.monotonic())):
            return {'items': [], 'has_more': True, 'partial': True,
                    'results': {provider: timed_out() for provider in self._sources}}
        try:
            reused = len(self._pages) >= number
            while len(self._pages) < number:
                self._pages.append(self._next_page(limit, deadline))
            return {**self._pages[number - 1], 'reused': reused}
        finally:
            self.lock.release()

    def _next_page(self, limit: int, deadline: float) -> Row:
        if time.monotonic() < deadline:
            self._fetch_round(deadline)
        if not self._pages:
            self._add(self._saved())  # After the first live results, which decide the order.
        rounds = 1
        while (len(self._waiting()) < limit and not self.complete
               and rounds < MAX_ROUNDS and time.monotonic() < deadline):
            self._fetch_round(deadline)
            rounds += 1
        keys = self._waiting()[:limit]
        self._delivered.update(keys)
        has_more = bool(self._waiting()) or not self.complete
        return {'items': [self.rows[key] for key in keys], 'has_more': has_more,
                'partial': len(keys) < limit and has_more,
                'results': {provider: source.result for provider, source in self._sources.items() if source.result}}

    def _fetch_round(self, deadline: float) -> None:
        """Read the next page of every retailer that has one, all at the same time."""
        sources = {provider: source for provider, source in self._sources.items() if source.more}
        if not sources:
            return
        pool = ThreadPoolExecutor(max_workers=len(sources))
        try:
            pending = {provider: pool.submit(self._fetch, provider, source.next_page, deadline)
                       for provider, source in sources.items()}
            batches = [self._finish(sources[provider], future, deadline) for provider, future in pending.items()]
        finally:
            # A slow retailer cannot hold the answer past the deadline.
            pool.shutdown(wait=False, cancel_futures=True)
        # Alternate between the retailers instead of listing one after the other.
        for position in range(max(map(len, batches))):
            self._add(batch[position] for batch in batches if position < len(batch))

    def _finish(self, source: _Source, future: Future, deadline: float) -> List[Row]:
        try:
            result = future.result(timeout=max(0, deadline - time.monotonic()))
        except TimeoutError:
            future.cancel()
            source.result = timed_out(source.result.get('source_url', ''))
            return []
        source.advance(result, {self._identity(row) for row in result['items']})
        return result['items']

    def _add(self, rows: Iterable[Row]) -> None:
        for row in rows:
            key = self._identity(row) if self._matches(row) else None
            if not key:
                continue
            known = self.rows.get(key)
            # A saved quote never replaces one that was just fetched.
            if not known or row.get('price_status') == 'verified' or known.get('price_status') != 'verified':
                self.rows[key] = row

    def _waiting(self) -> List[Any]:
        """Return the products that are not on a page yet, in the requested order."""
        keys = [key for key in self.rows if key not in self._delivered]
        if self._sort in ('price_asc', 'price_desc'):
            direction = -1 if self._sort == 'price_desc' else 1
            keys.sort(key=lambda key: (self.rows[key].get('price') is None,
                                       (self.rows[key].get('price') or 0) * direction, str(key)))
        elif self._sort == 'name':
            keys.sort(key=lambda key: (self.rows[key].get('product_name') or self.rows[key].get('name') or '', str(key)))
        return keys


@dataclass
class _Query:
    text: str
    next_page: int = 1
    seen: Set[str] = field(default_factory=set)


class RetailQueryStream:
    """Take turns between several queries when one alone does not find a whole generation."""

    def __init__(self, providers: Iterable[str], queries: Iterable[str],
                 fetch: Callable[[str, str, int, float], Row]):
        self._fetch = fetch
        queries = list(queries)
        self._queues = {provider: [_Query(text) for text in queries] for provider in providers}
        self._locks = {provider: RLock() for provider in self._queues}

    def next(self, provider: str, _page: int, deadline: float) -> Row:
        lock = self._locks[provider]
        if not lock.acquire(timeout=max(0, deadline - time.monotonic())):
            raise TimeoutError('Retail request deadline exceeded')
        try:
            return self._next(provider, deadline)
        finally:
            lock.release()

    def _next(self, provider: str, deadline: float) -> Row:
        queue = self._queues[provider]
        query = queue[0]
        result = self._fetch(provider, query.text, query.next_page, deadline)
        if time.monotonic() >= deadline:
            raise TimeoutError('Retail request deadline exceeded')
        del queue[0]
        keys = {str(row.get('id')) for row in result['items']}
        fresh = keys - query.seen
        query.seen |= keys
        query.next_page += 1
        if result.get('has_more') and result['status'] not in UNUSABLE and (not keys or fresh):
            queue.append(query)
        return {**result, 'has_more': bool(queue), 'query_stream': True,
                'continue_search': bool(queue) and bool(result.get('query_failed'))}
