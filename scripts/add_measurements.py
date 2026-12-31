"""Add measured frame rates to the training data on this computer.

    python scripts/add_measurements.py measurements.json

The file holds `rows` with the fields of the training data, the `sources` of each
game as lists of a title and a url, and the `card_memory` in GB of new cards.
`test` names one scene of one review, however many cards and resolutions it covers.
Afterwards run train_frame_rate_model.py and train_rendering_model.py.

The training data is only for training: it is neither published nor shown.
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcbuilder.performance.games import frame_cap  # noqa: E402

TRAINING_PATH = ROOT / 'data/frame_rate_training.json.gz'
PRESETS = ('low', 'medium', 'high', 'ultra')
NEAR_LIMIT = .92  # Of the frame limit of a game: such a result says little about the parts.
SAME_RESULT = ('game', 'gpu', 'cpu', 'resolution', 'preset', 'test', 'site', 'speed')


def problem(row, memory):
    """Say why a row cannot be learned from, or return an empty text."""
    if row['preset'] not in PRESETS or not str(row['resolution']).isdigit():
        return 'unknown resolution or preset'
    if not 0 < row['fps'] < 5000 or row['low'] is not None and not 0 < row['low'] <= row['fps']:
        return 'implausible frame rate'
    if row['gpu'] not in memory:
        return f"unknown memory of {row['gpu']}"
    return 'at the frame limit' if row['fps'] >= NEAR_LIMIT * (frame_cap(row['game']) or 1e9) else ''


def decoded(data):
    names = data['names']
    return [{field: names[field][value] if field in names else value for field, value in zip(data['fields'], row)}
            for row in data['rows']]


def encode(data, rows):
    """Store the rows, with each text that repeats as its position in a list."""
    data['names'] = {field: sorted({row[field] for row in rows}) for field in data['names']}
    position = {field: {name: i for i, name in enumerate(names)} for field, names in data['names'].items()}
    data['rows'] = [[position[field][row[field]] if field in position else row[field] for field in data['fields']] for row in rows]


def add(data, new):
    """Merge new measurements into the training data and return how many rows were left out for which reason."""
    data['card_memory'].update({card: size for card, size in new.get('card_memory', {}).items() if card not in data['card_memory']})
    rows, left_out = decoded(data), {}
    known = {tuple(row[field] for field in SAME_RESULT) for row in rows}
    for row in new['rows']:
        key = tuple(row[field] for field in SAME_RESULT)
        reason = 'already known' if key in known else problem(row, data['card_memory'])
        if reason:
            left_out[reason] = left_out.get(reason, 0) + 1
        else:
            known.add(key)
            rows.append({field: row[field] for field in data['fields']})
    encode(data, rows)
    data['sources'] = sorted({row['site'] for row in rows})
    for game, sources in new.get('sources', {}).items():
        listed = data['game_sources'].setdefault(game, [])
        listed += [source for source in sources if source['title'] not in {item['title'] for item in listed}]
    return left_out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('measurements', type=Path)
    new = json.loads(parser.parse_args().measurements.read_text(encoding='utf-8'))
    data = json.loads(gzip.decompress(TRAINING_PATH.read_bytes()))
    before = len(data['rows'])
    left_out = add(data, new)
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    TRAINING_PATH.write_bytes(gzip.compress(raw, 9, mtime=0))
    print(f"{before} measurements, now {len(data['rows'])}; left out: {left_out or 'none'}")


if __name__ == '__main__':
    main()
