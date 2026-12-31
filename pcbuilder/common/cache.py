"""Bounded memory caches and per-key request coalescing.

Work happens outside the bookkeeping lock: unrelated keys remain independent.
Completed failures are delivered to current waiters, then removed for retry.
"""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import Future
import hashlib
import json
from threading import RLock
import time
from typing import Any, Callable, Dict, Hashable, Optional, Union


def fingerprint(value: Any) -> str:
    """Return a short key for nested conditions that cannot be a key themselves."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str,
                                     separators=(',', ':')).encode()).hexdigest()


class BoundedDict(dict):
    """Mapping that forgets its oldest entry instead of growing with client input."""

    def __init__(self, max_entries: int) -> None:
        super().__init__()
        self.max_entries = max_entries
        self._lock = RLock()

    def __setitem__(self, key: Hashable, value: Any) -> None:
        with self._lock:
            self.pop(key, None)  # A rewritten entry counts as the newest one.
            while len(self) >= self.max_entries:
                del self[next(iter(self))]
            super().__setitem__(key, value)


class SingleFlight:
    """Let callers that want the same thing at the same time share one computation."""

    def __init__(self, max_pending: int = 128) -> None:
        self.max_pending = max_pending
        self._pending: Dict[Hashable, Future] = {}
        self._lock = RLock()

    def run(self, key: Hashable, compute: Callable[[], Any], timeout: Optional[float] = None) -> Any:
        with self._lock:
            future = self._pending.get(key)
            owner = future is None
            if owner:
                future = Future()
                # Bounds bookkeeping even during a burst of distinct requests.
                tracked = len(self._pending) < self.max_pending
                if tracked:
                    self._pending[key] = future
            else:
                tracked = True
        if not owner:
            return future.result(timeout=timeout)
        try:
            value = compute()
        except BaseException as error:
            future.set_exception(error)
            raise
        else:
            future.set_result(value)
            return value
        finally:
            if tracked:
                with self._lock:
                    if self._pending.get(key) is future:
                        self._pending.pop(key, None)


class MemoryCache:
    """Remember computed values for some time, up to a number of entries and of bytes."""

    def __init__(self, max_entries: int = 32, max_bytes: Optional[int] = None) -> None:
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._entries: OrderedDict = OrderedDict()  # Expiry, value and size by key, the least recently used first.
        self._bytes = 0
        self._generation = 0
        self._lock = RLock()
        self._flight = SingleFlight()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._bytes = 0
            self._generation += 1

    def get(self, key: Hashable) -> Any:
        with self._lock:
            entry = self._entries.get(key)
            if entry and entry[0] > time.monotonic():
                self._entries.move_to_end(key)
                return entry[1]
            if entry:
                self._bytes -= self._entries.pop(key)[2]
            return None

    def get_or_compute(self, key: Hashable, compute: Callable[[], Any], ttl: Union[float, Callable[[Any], float]] = 300,
                       size: Optional[Callable[[Any], int]] = None) -> Any:
        """Return the remembered value, or compute it once for all callers that wait for it."""
        with self._lock:
            generation = self._generation
            value = self.get(key)
        if value is not None:
            return value

        def populate():
            value = self.get(key)
            if value is not None:
                return value
            value = compute()
            seconds = ttl(value) if callable(ttl) else ttl
            weight = size(value) if size else 0
            if seconds <= 0 or (self.max_bytes is not None and weight > self.max_bytes):
                return value
            with self._lock:
                # clear() also invalidates work that started before it.
                if generation != self._generation:
                    return value
                previous = self._entries.pop(key, None)
                if previous:
                    self._bytes -= previous[2]
                self._entries[key] = (time.monotonic() + seconds, value, weight)
                self._bytes += weight
                while len(self._entries) > self.max_entries or (self.max_bytes is not None and self._bytes > self.max_bytes):
                    self._bytes -= self._entries.popitem(last=False)[1][2]
            return value

        return self._flight.run((generation, key), populate)
