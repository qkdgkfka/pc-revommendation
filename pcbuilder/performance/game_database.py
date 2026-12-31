"""Reviewed observations and calculated scenarios, kept in separate tables of data/pc.db."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, ContextManager, Dict, Iterable, Optional, Tuple, Union

from ..common.sqlite import open_for_reading
from ..paths import DATA_DIR

AnyPath = Union[str, Path]
Snapshot = Dict[str, Any]

DB_PATH = DATA_DIR / 'pc.db'
SNAPSHOT_PATH = DATA_DIR / 'game_benchmarks.json'  # The same observations, for a database without them.
KINDS = ('measurements', 'graphics_measurements', 'pending_measurements')

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS game_snapshot (id INTEGER PRIMARY KEY CHECK(id=1), metadata TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS game_observations (
      kind TEXT NOT NULL, record_key TEXT NOT NULL, game TEXT, gpu_id TEXT, cpu_id TEXT,
      resolution TEXT, preset TEXT, mode TEXT, avg_fps REAL, source_url TEXT,
      payload TEXT NOT NULL, PRIMARY KEY(kind,record_key));
    CREATE INDEX IF NOT EXISTS game_observations_lookup ON game_observations(game,kind,resolution);
    CREATE TABLE IF NOT EXISTS game_predictions (
      cache_key TEXT PRIMARY KEY, model_revision TEXT NOT NULL, conditions TEXT NOT NULL,
      scenarios TEXT NOT NULL, calculated_at TEXT NOT NULL);
"""


def encoded(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def _open_for_reading(path: AnyPath) -> ContextManager[sqlite3.Connection]:
    return closing(open_for_reading(Path(path), timeout=1))


def save_snapshot(snapshot: Snapshot, path: Optional[AnyPath] = None) -> None:
    """Replace all observations at once, or keep the previous ones if any row is invalid."""
    with closing(sqlite3.connect(path or DB_PATH, timeout=10)) as db:
        db.executescript(_SCHEMA)
        with db:
            db.execute('DELETE FROM game_observations')
            db.executemany(
                'INSERT OR REPLACE INTO game_observations VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                ((kind, digest(row), *map(row.get, ('game', 'gpu_id', 'cpu_id', 'resolution', 'preset')),
                  row.get('mode', 'native'), row.get('avg_fps'), row.get('source_url'), encoded(row))
                 for kind in KINDS for row in snapshot.get(kind, [])))
            metadata = {key: value for key, value in snapshot.items() if key not in KINDS}
            metadata['_present_kinds'] = [kind for kind in KINDS if kind in snapshot]
            db.execute('INSERT OR REPLACE INTO game_snapshot VALUES (1,?)', (encoded(metadata),))


def load_snapshot(path: Optional[AnyPath] = None) -> Optional[Snapshot]:
    """Return the stored observations, or None if there are none or they cannot be read."""
    target = Path(path or DB_PATH)
    if not target.exists():
        return None
    try:
        with _open_for_reading(target) as db:
            found = db.execute('SELECT metadata FROM game_snapshot WHERE id=1').fetchone()
            if not found:
                return None
            snapshot = json.loads(found[0])
            for kind in snapshot.pop('_present_kinds'):
                rows = db.execute('SELECT payload FROM game_observations WHERE kind=? ORDER BY rowid', (kind,))
                snapshot[kind] = [json.loads(payload) for (payload,) in rows]
            return snapshot
    except (sqlite3.Error, ValueError, KeyError):
        return None


def reviewed_data() -> Snapshot:
    """Return the observations of the database, or those of the file where it has none."""
    data = load_snapshot()
    if data is None:
        try:
            data = json.loads(SNAPSHOT_PATH.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
    return data if isinstance(data, dict) else {}


def save_predictions(predictions: Iterable[Tuple[Any, Any]], revision: str, path: Optional[AnyPath] = None) -> None:
    """Store pairs of conditions and scenarios, and forget those that an older model calculated."""
    calculated_at = datetime.now(timezone.utc).isoformat()
    with closing(sqlite3.connect(path or DB_PATH, timeout=10)) as db:
        db.executescript(_SCHEMA)
        with db:
            db.execute('DELETE FROM game_predictions WHERE model_revision<>?', (revision,))
            db.executemany(
                'INSERT OR REPLACE INTO game_predictions VALUES (?,?,?,?,?)',
                ((digest([revision, conditions]), revision, encoded(conditions), encoded(scenarios), calculated_at)
                 for conditions, scenarios in predictions))


def read_prediction(conditions: Any, revision: str, path: Optional[AnyPath] = None) -> Any:
    target = Path(path or DB_PATH)
    if not target.exists():
        return None
    try:
        with _open_for_reading(target) as db:
            found = db.execute('SELECT scenarios FROM game_predictions WHERE cache_key=?',
                               (digest([revision, conditions]),)).fetchone()
            return json.loads(found[0]) if found else None
    except (sqlite3.Error, ValueError):
        return None
