"""What the scripts that collect measurements of games share: names, downloads, and replacing what a page delivered."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcbuilder.catalogs.game_catalog import GAME_OPTIONS  # noqa: E402
from pcbuilder.common.downloads import download_source  # noqa: E402

Row = Dict[str, Any]

NVIDIA_LIST = ('https://www.nvidia.com/content/dam/en-zz/Solutions/geforce/news/nvidia-rtx-games-engines-apps/'
               'dlss-rt-games-apps-overrides.json')
RESOLUTIONS = {'1920x1080': '1080', '2560x1440': '1440', '3840x2160': '2160'}
# The official names of games that the manifest of the icons names differently.
_OFFICIAL_NAMES = {
    'witcher3': 'The Witcher 3: Wild Hunt', 'ghost_of_tsushima': "Ghost of Tsushima Director's Cut",
    'horizon_forbidden_west': 'Horizon Forbidden West Complete Edition', 'genshin_impact': 'Genshin Impact',
    'dying_light2': 'Dying Light 2 Stay Human', 'fortnite': 'Fortnite', 'cod_black_ops6': 'Call of Duty: Black Ops 6',
    'farming_sim': 'Farming Simulator 25', 'msfs2024': 'Microsoft Flight Simulator 2024', 'resident_evil4': 'Resident Evil 4',
    'god_of_war_ragnarok': 'God of War Ragnarok', 'wow': 'World of Warcraft', 'honkai_star_rail': 'Honkai: Star Rail',
    'neverness_to_everness': 'NTE (Neverness to Everness)', 'arknights_endfield': 'Arknights: Endfield',
    'infinity_nikki': 'Infinity Nikki', 'duet_night_abyss': 'Duet Night Abyss',
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(content: Any) -> str:
    return hashlib.sha256(content.encode() if isinstance(content, str) else content).hexdigest()


def fetch(url: str) -> str:
    headers = {'User-Agent': 'Mozilla/5.0 (PCBuilder game data refresh)'}
    return download_source(url, headers=headers).data.decode('utf-8-sig')


def normalized(text: str) -> str:
    return re.sub(r'[^a-z0-9]', '', text.lower())


def canonical(name: str) -> str:
    """Return the letters and digits of a name, without their accents."""
    return normalized(unicodedata.normalize('NFKD', name))


def number(text: str) -> Optional[float]:
    """Return a plausible frame rate. A cell with anything else in it is never guessed."""
    value = float(text) if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', text.strip()) else 0
    return value if 0 < value <= 1500 else None


def official_names() -> Dict[str, str]:
    """Return how the makers write the name of each game, or an empty text."""
    icons = json.loads((ROOT / 'data/game_icons.json').read_text(encoding='utf-8'))
    return {game['id']: _OFFICIAL_NAMES.get(game['id'], icons.get(game['id'], {}).get('name', '')) for game in GAME_OPTIONS}


def nvidia_entries(text: str) -> Dict[str, Row]:
    """Return what NVIDIA's list of games with its technologies says about each game, {} for the others."""
    listed = json.loads(text).get('data')
    if not isinstance(listed, list) or len(listed) < 100:
        raise ValueError('Changed support schema')
    by_name = {canonical(str(row.get('name'))): row for row in listed if row.get('type') == 'Game'}
    return {game: by_name.get(canonical(name.replace('®', '').replace('™', '')), {}) for game, name in official_names().items()}


def replace_source(snapshot: Row, url: str, measurements: List[Row], pending: List[Row], source: Row) -> None:
    """Replace what a snapshot has from one page, and leave the rest alone."""
    for name, rows in (('measurements', measurements), ('pending_measurements', pending)):
        snapshot[name] = [row for row in snapshot.get(name, []) if row.get('source_url') != url] + rows
    snapshot['sources'] = [row for row in snapshot.get('sources', []) if row.get('url') != url] + [source]
