"""Collect reviewed measurements of games into `data/game_benchmarks.json` and the database.

    python3 scripts/refresh_game_data.py

A page that cannot be read or that has changed keeps what it delivered before. What was
found, and the problems, are in `data/game_data_report.json`.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Tuple

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcbuilder.catalogs.game_catalog import GAME_OPTIONS  # noqa: E402
from pcbuilder.catalogs.part_catalog import GPU_CATALOG  # noqa: E402
from pcbuilder.common.files import write_atomically  # noqa: E402
from pcbuilder.performance.game_database import save_snapshot  # noqa: E402
from scripts.game_sources import (  # noqa: E402
    fetch, normalized, now, number, nvidia_entries, NVIDIA_LIST, replace_source, RESOLUTIONS, Row, sha256)

Found = Tuple[List[Row], List[Row]]  # The measurements, and those that lack a condition and are not used.

GPU_IDS = {row['id'] for row in GPU_CATALOG}


def metadata(html: str, url: str) -> Tuple[BeautifulSoup, Row]:
    """Return an article and what all of its measurements share."""
    soup = BeautifulSoup(html, 'html.parser')
    published = None
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text())
            for described in data if isinstance(data, list) else [data]:
                for item in described.get('@graph', [described]):
                    if item.get('@type') in ('Article', 'BlogPosting', 'NewsArticle', 'ItemPage'):
                        published = item.get('dateModified') or item.get('datePublished')
        except (ValueError, AttributeError):
            continue
    if not published:
        raise ValueError('Source publication date missing')
    return soup, {'source_url': url, 'source_title': soup.h1.get_text(' ', strip=True), 'published_at': published,
                  'game_version': 'not reported', 'reference_ram': 'not reported', 'collected_at': now()}


def measured(meta: Row, evidence: str, **values: Any) -> Row:
    """Return a measurement without upscaling, generated frames or ray tracing."""
    return {**meta, 'evidence_sha256': sha256(evidence), 'ray_tracing': False, 'upscaling': 'native', 'frame_generation': False,
            'low1_fps': None, 'chart_url': meta['source_url'], 'collection_method': 'reviewed_table',
            'reported_precision': 'source table', **values}

# ---------------------------------------------------------------- Back2Gaming


B2G = 'https://www.back2gaming.com/review/nvidia-geforce-rtx-5070-founders-edition/'
CSV_URL = 'https://www.back2gaming.com/data/GPU/GPUDB-Q1-2025/GPU-DB-Perf-Q1-2025-5070.csv'
# The names of the games in the file, and the preset that the article states for them.
GAMES = {
    'DOTA 2': ('dota2', 'Very High Preset'),
    'Black Myth: Wukong': ('black_myth_wukong', 'Cinematic Preset'),
    'Cyberpunk 2077': ('cyberpunk2077', 'Ultra Preset'),
    'F1 24': ('f1_24', 'Very High Preset'),
    'Hogwarts Legacy': ('hogwarts_legacy', 'Ultra Quality Preset'),
    'The Last of Us Part I': ('the_last_of_us1', 'Ultra Settings'),
    'Spider-Man2': ('spider_man2', 'Very High Preset'),
    'Ratchet & Clank: Rift Apart': ('ratchet_clank', 'Ultra Preset'),
    'Resident Evil 4': ('resident_evil4', 'Ultra Preset'),
    'Starfield': ('starfield', 'Ultra Preset'),
    'Warhammer 40,000: Space Marine 2': ('space_marine2', 'Ultra Preset'),
    'Counter-Strike 2': ('csgo2', 'Very High Preset'),
    'PUBG': ('pubg', 'Very High Preset'),
    'Rainbow Six Siege': ('rainbow6', 'Ultra Preset'),
    "Baldur's Gate 3": ('baldurs_gate3', 'Ultra Preset'),
    'Ghost of Tsushima': ('ghost_of_tsushima', 'Ultra High Preset'),
    'Horizon Forbidden West': ('horizon_forbidden_west', 'Very High Preset'),
    'FlightSimulator2024': ('msfs2024', 'Ultra Detail Settings'),
}
_B2G_METHOD = ('Ryzen 7 9800X3D', 'Upscaling technologies are covered in separate articles',
               'Ray tracing has its own dedicated performance section')
_B2G_COLUMNS = {'Game Name', 'GPU Name', 'Average FPS', '1% low average FPS', 'Model', 'Resolution', 'Mode'}


def _b2g_row(item: Row, charts: List[str], meta: Row) -> Optional[Row]:
    name = item['Game Name']
    if item['Mode'] != 'Raster' or name not in GAMES:
        return None
    game, preset = GAMES[name]
    # A chart of the article ties the file to the game and the preset.
    stated = (f'data-game="{name}"', f'data-quality="{preset}"', 'data-mode="Raster"', '/GPU-DB-Perf-Q1-2025-5070.csv')
    if not any(all(value in chart for value in stated) for chart in charts):
        raise ValueError('Changed chart/preset: ' + game)
    gpu = 'gpu_' + normalized(item['GPU Name'].replace('NVIDIA GeForce ', ''))
    resolution = RESOLUTIONS.get(item['Resolution'])
    if gpu not in GPU_IDS or not resolution:
        return None
    average, low = number(item['Average FPS']), number(item['1% low average FPS'])
    if average is None or low is None or low > average:
        return None
    return measured(meta, json.dumps(item, sort_keys=True), game=game, gpu_id=gpu, cpu_id='cpu_r7_9800x3d',
                    reference_cpu='AMD Ryzen 7 9800X3D', reference_ram='G.Skill DDR5-6000 CL30', resolution=resolution,
                    preset='ultra', preset_label=preset, avg_fps=average, low1_fps=low, source_section=name,
                    source_gpu_model=item['Model'], data_url=CSV_URL, rendering_evidence='Raster CSV + review methodology')


def parse_b2g(html: str, csv_text: str) -> Found:
    """Read the data file of a review, as long as the article still describes how it was measured."""
    soup, meta = metadata(html, B2G)
    text = soup.get_text(' ', strip=True).replace('’', "'").replace('”', '"').replace('″', '"')
    if any(statement not in text for statement in _B2G_METHOD):
        raise ValueError('Changed benchmark methodology')
    reader = csv.DictReader(io.StringIO(csv_text.lstrip('\ufeff')))
    if set(reader.fieldnames or []) != _B2G_COLUMNS:
        raise ValueError('Changed CSV schema')
    charts = re.findall(r'\[amcharts[^\]]+\]', text)
    rows = [row for row in (_b2g_row(item, charts, meta) for item in reader) if row]
    if not rows:
        raise ValueError('No validated CSV rows')
    # The Founders Edition counts before cards that their maker overclocked.
    rows.sort(key=lambda row: 'Founders Edition' not in row['source_gpu_model'])
    unique: Dict[Tuple[str, ...], Row] = {}
    for row in rows:
        unique.setdefault((row['game'], row['gpu_id'], row['resolution'], row['preset']), row)
    return list(unique.values()), []

# ---------------------------------------------------------------- Clock Up


class _Table(NamedTuple):
    """An article with tables that have a column per processor."""
    game: str
    requires: str  # What the text must still say about the settings.
    title: str  # The title of the first column of the tables without upscaling.
    preset: str
    workload: str
    problem: str = ''  # Why its measurements are not used.


CLOCKUP_TABLES = {
    'zenlesszonezero': _Table('zenless_zone_zero', 'レンダリング', '戦闘1.0', 'High / render scale 1.0', 'Bringer boss battle'),
    # A frame rate at the limit of the game says little about the parts.
    'wutheringwaves': _Table('wuthering_waves', '最高設定', 'DLSS無 フレーム生成無', 'Highest reported raster settings',
                             'City traversal; native 120 FPS limit', 'Preset version and native frame cap require validation'),
}
# Articles with bar graphs, which do not name the processor.
CLOCKUP_GRAPHS = {'genshinimpact': 'genshin_impact', 'valorant': 'valorant', 'overwatch2': 'overwatch2', 'eldenring': 'elden_ring'}
# Only names that cannot mean another card: a 'Ti' of unknown memory or a mistyped 'RX 7080 XT' is left out.
GPU_MAP = {
    'rtx4060': 'gpu_rtx4060', 'rtx4060ti': 'gpu_rtx4060ti', 'rtx4070': 'gpu_rtx4070', 'rtx4070super': 'gpu_rtx4070super',
    'rtx4070sp': 'gpu_rtx4070super', 'rtx4070tisuper': 'gpu_rtx4070tisuper', 'rtx4070tisp': 'gpu_rtx4070tisuper',
    'rtx5070': 'gpu_rtx5070', 'rtx5070ti': 'gpu_rtx5070ti', 'rtx5060': 'gpu_rtx5060', 'rtx5060ti16gb': 'gpu_rtx5060ti16',
    'rx9070xt': 'gpu_rx9070xt',
}
CPU_MAP = {
    'Ryzen7 9800X 3D': ('cpu_r7_9800x3d', 'AMD Ryzen 7 9800X3D'), 'Ryzen7 7800X 3D': ('cpu_r7_7800x3d', 'AMD Ryzen 7 7800X3D'),
    'i9': ('cpu_i9_14900k', 'Intel Core i9-14900K'), 'Corei9 14900K': ('cpu_i9_14900k', 'Intel Core i9-14900K'),
    'i5': ('cpu_i5_14400f', 'Intel Core i5-14400F'), 'Corei5 14400F': ('cpu_i5_14400f', 'Intel Core i5-14400F'),
}


def _texts(cells: List[Any]) -> List[str]:
    return [cell.get_text(' ', strip=True) for cell in cells]


def _table_rows(soup: BeautifulSoup, meta: Row, article: _Table) -> Iterator[Row]:
    text = soup.get_text(' ', strip=True)
    if article.requires not in text:
        raise ValueError('Graphics settings missing')
    for table in soup.find_all('table'):
        header = table.find('thead')
        labels = _texts(header.select('th')) if header else []
        if not labels or labels[0] != article.title:
            continue
        section = table.find_previous(['h2', 'h3']).get_text(' ', strip=True)
        resolution = next((lines for size, lines in RESOLUTIONS.items() if size.replace('x', '×') in section), None)
        if not resolution:
            raise ValueError('Resolution heading missing')
        for row in table.select('tbody tr'):
            cells = _texts(row.find_all(['td', 'th'], recursive=False))
            if len(cells) != len(labels):
                raise ValueError('Changed CPU columns')
            gpu = GPU_MAP.get(normalized(cells[0]))
            for label, cell in zip(labels[1:], cells[1:]):
                (cpu, cpu_name), average = CPU_MAP.get(label, ('', '')), number(cell)
                # The article must name the exact model that the short title of a column means.
                if gpu and cpu and average is not None and normalized(cpu_name.split()[-1]) in normalized(text):
                    yield measured(meta, table.get_text(' ', strip=True), game=article.game, gpu_id=gpu, cpu_id=cpu,
                                   reference_cpu=cpu_name, resolution=resolution, preset='high',
                                   preset_label=article.preset, avg_fps=average, source_section=section,
                                   rendering_evidence=article.title, workload_note=article.workload)


def _graph_rows(soup: BeautifulSoup, meta: Row, game: str) -> Iterator[Row]:
    for graph in soup.select('.pb-bar-graph'):
        title = graph.get_text(' ', strip=True).split('RTX')[0]
        resolution = next((lines for name, lines in (('4K', '2160'), ('WQHD', '1440'), ('フルHD', '1080')) if name in title), None)
        if not resolution or '制限解除' in title:  # Without its usual frame limit, the game is modified.
            continue
        for item in graph.select('.pb-bar-graph__item'):
            name, value = item.select_one('.pb-bar-graph__label'), item.select_one('.pb-bar-graph__value')
            gpu = GPU_MAP.get(normalized(name.get_text())) if name else None
            average = number(value.get_text().removesuffix('fps')) if value else None
            if gpu and average is not None:
                yield {**meta, 'game': game, 'gpu_id': gpu, 'resolution': resolution, 'avg_fps': average,
                       'source_section': title, 'evidence_sha256': sha256(str(graph)),
                       'exclusion_reason': 'Reference CPU or exact preset/rendering conditions not fully reported'}


def clockup_url(slug: str) -> str:
    return f'https://clockupcore.com/{slug}/'


def parse_clockup(html: str, slug: str) -> Found:
    soup, meta = metadata(html, clockup_url(slug))
    article = CLOCKUP_TABLES.get(slug)
    if article:
        rows = list(_table_rows(soup, meta, article))
        found = ([], [{**row, 'exclusion_reason': article.problem} for row in rows]) if article.problem else (rows, [])
    else:
        found = [], list(_graph_rows(soup, meta, CLOCKUP_GRAPHS[slug]))
    if not any(found):
        raise ValueError('No validated game observations')
    return found

# ---------------------------------------------------------------- all sources


def dlss_support() -> Dict[str, Row]:
    """Return what NVIDIA's own list says about the support of each game for DLSS."""
    fields = {'dlss': 'dlss super resolution', 'fg': 'dlss frame generation', 'mfg': 'dlss multi frame generation'}
    return {game: {**{name: bool(entry.get(field)) for name, field in fields.items()},
                   **{f'{name}_note': entry.get(field, '') for name, field in fields.items()},
                   'matched_name': entry.get('name'), 'source_url': NVIDIA_LIST, 'checked_at': now()}
            for game, entry in nvidia_entries(fetch(NVIDIA_LIST)).items()}


def _refresh_source(snapshot: Row, url: str, slug: str, checked_at: str) -> Row:
    """Replace what one article delivered, and return a line for the report."""
    try:
        html = fetch(url)
        rows, pending = parse_clockup(html, slug) if slug else parse_b2g(html, fetch(CSV_URL))
    except (OSError, ValueError) as error:
        return {'url': url, 'error': str(error)}
    replace_source(snapshot, url, rows, pending, {'url': url, 'html_sha256': sha256(html), 'collected_at': checked_at})
    return {'url': url, 'active': len(rows), 'pending': len(pending)}


def _refresh_support(snapshot: Row) -> Row:
    try:
        snapshot['feature_support'] = dlss_support()
    except (OSError, ValueError) as error:
        return {'url': NVIDIA_LIST, 'error': str(error)}
    return {'url': NVIDIA_LIST, 'matched': sum(bool(row['matched_name']) for row in snapshot['feature_support'].values())}


def main() -> None:
    path = ROOT / 'data/game_benchmarks.json'
    snapshot, checked_at = json.loads(path.read_text(encoding='utf-8')), now()
    articles = [(B2G, ''), *((clockup_url(slug), slug) for slug in (*CLOCKUP_TABLES, *CLOCKUP_GRAPHS))]
    sources = [_refresh_source(snapshot, url, slug, checked_at) for url, slug in articles] + [_refresh_support(snapshot)]
    snapshot['collected_at'] = checked_at
    report = {'checked_at': checked_at, 'sources': sources, 'coverage': {
        game['id']: sum(row['game'] == game['id'] for row in snapshot['measurements']) for game in GAME_OPTIONS}}
    save_snapshot(snapshot)
    write_atomically(path, json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n')
    write_atomically(ROOT / 'data/game_data_report.json', json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
