"""Reading SQLite files that other connections write to."""
from __future__ import annotations

from pathlib import Path
import sqlite3


def open_for_reading(path: Path, timeout: float = 5) -> sqlite3.Connection:
    """Open an existing database whose data this connection cannot change.

    `mode=ro` would say the same, but with the SQLite of macOS an open connection of that kind
    makes writes of the same process fail with "disk I/O error".
    """
    conn = sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=timeout)
    try:
        conn.execute('PRAGMA query_only=1')
    except BaseException:
        conn.close()
        raise
    return conn
