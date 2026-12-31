"""Import pairs of measurements with and without ray tracing into `data/ray_tracing.json`.

    python3 scripts/import_rt_evidence.py --csv review.csv --support nvidia.json

It reads the data file of Back2Gaming's review of the RTX 5070 and NVIDIA's official list of
games. The review does not say how strong the ray tracing was, so no row is ever labelled
as RT Ultra. The measurements without ray tracing of other sources stay as they are.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import sys
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.game_sources import normalized, now, number, nvidia_entries, NVIDIA_LIST, RESOLUTIONS, Row, sha256  # noqa: E402
from scripts.refresh_game_data import B2G, CSV_URL, GAMES, GPU_MAP  # noqa: E402

_GPU_IDS = {**GPU_MAP, 'rtx5080': 'gpu_rtx5080'}
_AVERAGE, _LOW = 'Average FPS', '1% low average FPS'


def _low(row: Row, average: float) -> Optional[float]:
    low = number(row[_LOW])
    return low if low and low <= average else None


def _pair(row: Row, native: Row) -> Optional[Row]:
    gpu = _GPU_IDS.get(normalized(row['GPU Name'].replace('NVIDIA GeForce ', '')))
    resolution = RESOLUTIONS.get(row['Resolution'])
    traced_fps, native_fps = number(row[_AVERAGE]), number(native[_AVERAGE])
    if not gpu or not resolution or not traced_fps or not native_fps or traced_fps > native_fps:
        return None
    game, preset = GAMES[row['Game Name']]
    return dict(game=game, gpu_id=gpu, cpu_id='cpu_r7_9800x3d', resolution=resolution, preset='ultra', preset_label=preset,
                gpu_model=row['Model'], native_fps=native_fps, rt_fps=traced_fps, low1_fps=_low(row, traced_fps),
                native_low1_fps=_low(native, native_fps), ray_tracing=True, upscaling='native', frame_generation=False,
                evidence_sha256=sha256(json.dumps([native, row], sort_keys=True)))


def parse_pairs(csv_text: str) -> List[Row]:
    """Return the results with ray tracing for which the same card was measured without it."""
    def condition(row: Row) -> tuple:
        return tuple(row[column] for column in ('Game Name', 'GPU Name', 'Model', 'Resolution'))

    rows = list(csv.DictReader(io.StringIO(csv_text.lstrip('\ufeff'))))
    native = {condition(row): row for row in rows if row['Mode'] == 'Raster'}
    pairs = (_pair(row, native[condition(row)]) for row in rows
             if row['Mode'] == 'Ray Tracing' and row['Game Name'] in GAMES and condition(row) in native)
    return [pair for pair in pairs if pair]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--csv', type=Path, required=True)
    parser.add_argument('--support', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'data/ray_tracing.json')
    args = parser.parse_args()
    csv_text = args.csv.read_text(encoding='utf-8-sig')
    entries = nvidia_entries(args.support.read_text(encoding='utf-8-sig'))
    support = {game: entry['name'] for game, entry in entries.items() if entry.get('ray tracing')}
    pairs = parse_pairs(csv_text)
    data = dict(schema_version=1, checked_at=now(), source_url=B2G, data_url=CSV_URL, support_source_url=NVIDIA_LIST,
                csv_sha256=sha256(csv_text),
                conditions='원문 그래픽 설정 + RT · RT 세부 강도 미기재 · DLSS/FSR·프레임 생성 OFF',
                reference_ram='DDR5-6000 CL30', support=support, pairs=pairs)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(pairs)} paired observations, {len(support)} supported games')


if __name__ == '__main__':
    main()
