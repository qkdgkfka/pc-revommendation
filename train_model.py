#!/usr/bin/env python3
"""Summarise the feedback on recommendations and the price database as JSON files.

This trains no neural network, and the server does not read the results. Files written to `artifacts/`:

    hybrid_config.json       weights of the kinds of parts according to the feedback, and both summaries
    catalog_snapshot.json    an empty catalog
    benchmark_summary.json   the benchmarks of the database, averaged per game, resolution and kind of part
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import mean
from typing import Any, Dict, Iterable, List

from pcbuilder.common.display import resolution_key
from pcbuilder.common.numbers import safe_float
from pcbuilder.paths import DATA_DIR, ROOT
from pcbuilder.products.product_parsing import normalize_text

Row = Dict[str, Any]

PARTS = ('gpu', 'cpu', 'ram', 'mb', 'psu', 'storage')
# How much one accepted recommendation raises the weight of each kind of part.
RESOLUTION_WEIGHTS = {'2160': {'gpu': 0.14}, '1440': {'gpu': 0.08}, '1080': {'cpu': 0.03}}
FAST_DISPLAY_WEIGHTS = {'cpu': 0.05, 'gpu': 0.04}  # From 144 Hz.
GENRE_WEIGHTS = (
    ({'fps', 'competitive', 'valorant', 'cs', 'cs2'}, {'cpu': 0.06, 'gpu': 0.03}),
    ({'rpg', 'aaa', 'action'}, {'gpu': 0.05}),
    ({'mmo', 'mmorpg'}, {'cpu': 0.04, 'ram': 0.03}),
    ({'sim', 'simulation'}, {'cpu': 0.06, 'ram': 0.04, 'storage': 0.03}),
    ({'prod', 'productivity', 'creator'}, {'cpu': 0.07, 'ram': 0.05, 'storage': 0.03}),
)


def load_feedback(path: Path) -> List[Row]:
    """Read one JSON object per line, without the lines that are damaged."""
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines() if path.exists() else ():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _weights(request: Row) -> Iterable[Dict[str, float]]:
    """Yield what a request says about the parts that matter for it."""
    genres = request.get('genres', [])
    genres = {normalize_text(genre) for genre in ([genres] if isinstance(genres, str) else genres)}
    yield RESOLUTION_WEIGHTS[resolution_key(request.get('resolution', '1080'))]
    if safe_float(request.get('refresh', 60), 60) >= 144:
        yield FAST_DISPLAY_WEIGHTS
    for names, weights in GENRE_WEIGHTS:
        if names & genres:
            yield weights


def compute_profile_multipliers(rows: List[Row]) -> Dict[str, float]:
    accepted = [row for row in rows if safe_float(row.get('reward', 1.0), 1.0) > 0]
    if not accepted:
        return dict.fromkeys(PARTS, 1.0)
    total: Dict[str, float] = defaultdict(float)
    for row in accepted:
        for weights in _weights(row.get('input') or {}):
            for part, weight in weights.items():
                total[part] += weight
    average = {part: total[part] / len(accepted) for part in PARTS}
    return {
        'gpu': 1.0 + min(0.20, average['gpu']),
        'cpu': 1.0 + min(0.15, average['cpu']),
        'ram': 1.0 + min(0.12, average['ram']),
        'mb': 1.0 + min(0.05, average['cpu'] * 0.2),
        'psu': 1.0 + min(0.05, average['gpu'] * 0.2),
        'storage': 1.0 + min(0.08, average['storage']),
    }


def _read(path: Path, query: str) -> List[sqlite3.Row]:
    """Return the rows of a query, or none if the database lacks the table."""
    with closing(sqlite3.connect(path)) as conn:
        conn.row_factory = sqlite3.Row
        try:
            return conn.execute(query).fetchall()
        except sqlite3.Error:
            return []


def load_db_summary(path: Path) -> Dict[str, Any]:
    """Count what the database holds."""
    if not path.exists():
        return {'loaded': False, 'components': 0, 'prices': 0, 'benchmarks': 0, 'by_type': {}}
    by_type = dict(map(tuple, _read(path, 'SELECT type, COUNT(*) FROM components GROUP BY type')))
    prices, benchmarks = (sum(row[0] for row in _read(path, f'SELECT COUNT(*) FROM {table}')) for table in ('prices', 'benchmarks'))
    return {'loaded': True, 'components': sum(by_type.values()), 'prices': prices, 'benchmarks': benchmarks, 'by_type': by_type}


def _average_fps(samples: List[Row]) -> Dict[str, Any]:
    known = {name: [sample[name] for sample in samples if sample[name] > 0] for name in ('avg_fps', 'low1_fps')}
    return {'count': len(samples), **{name: round(mean(values), 2) if values else None for name, values in known.items()}}


def load_benchmark_summary(path: Path) -> Dict[str, Any]:
    """List the benchmarks of the database and average them per game, resolution and kind of part."""
    if not path.exists():
        return {'loaded': False, 'by_game': {}, 'by_resolution': {}, 'by_component_type': {}}
    samples = [{
        'type': row['type'], 'name': row['name'], 'game': row['game'], 'resolution': resolution_key(row['resolution']),
        'setting': normalize_text(row['setting']), 'avg_fps': safe_float(row['avg_fps']),
        'low1_fps': safe_float(row['low1_fps']), 'source_url': row['source_url'],
    } for row in _read(path, """
        SELECT c.type, c.name, b.game, b.resolution, b.setting, b.avg_fps, b.low1_fps, b.source_url
        FROM benchmarks b JOIN components c ON c.id = b.component_id
    """)]
    summary: Dict[str, Any] = {'loaded': True}
    for name, field in (('by_game', 'game'), ('by_resolution', 'resolution'), ('by_component_type', 'type')):
        groups: Dict[str, List[Row]] = defaultdict(list)
        for sample in samples:
            groups[normalize_text(sample[field])].append(sample)
        summary[name] = {key: _average_fps(group) for key, group in groups.items()}
    return {**summary, 'samples': samples}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--feedback', type=Path, default=ROOT / 'recommendation_feedback.jsonl')
    parser.add_argument('--db', type=Path, default=DATA_DIR / 'pc.db')
    parser.add_argument('--out-dir', type=Path, default=ROOT / 'artifacts')
    args = parser.parse_args()

    feedback = load_feedback(args.feedback)
    database, benchmarks = load_db_summary(args.db), load_benchmark_summary(args.db)
    config = {
        'profile_multipliers': compute_profile_multipliers(feedback),
        'db_summary': database,
        'benchmark_summary': benchmarks,
        'meta': {'feedback_rows': len(feedback), 'has_db': database['loaded'],
                 'benchmark_samples': len(benchmarks.get('samples', []))},
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, content in (('hybrid_config.json', config), ('catalog_snapshot.json', {f'{part}_catalog': [] for part in ('cpu', 'gpu', 'ram', 'mb', 'psu', 'storage')}),
                          ('benchmark_summary.json', benchmarks)):
        (args.out_dir / name).write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Saved: {args.out_dir / name}')
    print('Calibration complete.')


if __name__ == '__main__':
    main()
