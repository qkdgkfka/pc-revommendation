"""Which game a name means, and what that game demands of a computer."""
from __future__ import annotations

from functools import lru_cache
import math
from typing import Any, Dict, Iterable, Optional, Set, Tuple

from ..catalogs.game_catalog import GAME_FPS_PROFILES, GAME_OPTIONS
from ..products.product_parsing import normalize_text

DEFAULT_GAME = 'cyberpunk2077'

# Common names that the catalogue does not list as an alias.
_OTHER_NAMES = {'cs2': 'csgo2', 'cyberpunk_2077': 'cyberpunk2077', 'apex_legends': 'apex', 'final_fantasy_xiv': 'ffxiv'}
# Spellings of the catalogue's games in stored benchmarks.
_BENCHMARK_NAMES = {
    'csgo2': {'cs2', 'counter_strike_2', 'counterstrike2'},
    'cs2': {'csgo2', 'counter_strike_2', 'counterstrike2'},
    'cyberpunk2077': {'cyberpunk_2077', 'cyberpunk_2077_phantom_liberty'},
    'baldurs_gate3': {"baldur's_gate_3", 'baldurs_gate_3', 'baldur_gate_3'},
    'cities_skylines2': {'cities_skylines_2'},
    'msfs2024': {'microsoft_flight_simulator_2024', 'flight_simulator_2024'},
    'ffxiv': {'final_fantasy_xiv'},
    'pubg': {'playerunknowns_battlegrounds', 'pubg_battlegrounds', 'battlegrounds'},
    'genshin_impact': {'genshin', '원신'},
    'wuthering_waves': {'wutheringwaves', '명조', '명조워더링웨이브'},
    'ghost_of_tsushima': {'ghost_of_tsushima_directors_cut', 'ghost_of_tsushima_director_s_cut'},
    'red_dead_redemption2': {'red_dead_redemption_2', 'rdr2'},
    'horizon_forbidden_west': {'horizon_forbidden_west_complete_edition'},
    'god_of_war_ragnarok': {'god_of_war_ragnarok', 'god_of_war_ragnarok_pc'},
    'black_myth_wukong': {'black_myth_wu_kong'},
    'hogwarts_legacy': {'hogwarts'},
    'zenless_zone_zero': {'zzz', 'zenlesszonezero'},
    'honkai_star_rail': {'honkai_starrail', 'star_rail', 'hsr'},
    'arknights_endfield': {'endfield'},
    'neverness_to_everness': {'nte'},
}

_GENRE_SPEED = {
    'fps': 1.55, 'rpg': 0.76, 'openworld': 0.70, 'aaa': 0.66, 'subculture': 1.05, 'mmo': 1.15, 'sim': 0.58,
}
# Genre, and how fast the game runs compared with an average one.
_GENRE_AND_SPEED: Dict[str, Tuple[str, float]] = {
    **{item['id']: (item['genre'], _GENRE_SPEED.get(item['genre'], 1.0)) for item in GAME_OPTIONS},
    'valorant': ('fps', 2.20),
    'cs2': ('fps', 2.00),
    'csgo2': ('fps', 2.00),
    'csgo': ('fps', 2.50),
    'rainbow6': ('fps', 1.85),
    'cyberpunk2077': ('rpg', 0.48),
    'witcher3': ('rpg', 0.82),
    'elden_ring': ('rpg', 0.76),
    'baldurs_gate3': ('rpg', 0.70),
    'msfs2024': ('sim', 0.34),
}
# The highest frame rate that a game itself allows, however fast the computer is. A limit that its menu can lift does
# not belong here. The sources are listed in docs/learned-performance-models.md.
_FRAME_CAPS = {
    'need_for_speed_rivals': 30.0, 'south_park_the_stick_of_truth': 30.0, 'undertale': 30.0,
    'dark_souls': 60.0, 'dark_souls_ii': 60.0, 'dark_souls_iii': 60.0, 'elden_ring': 60.0, 'factorio': 60.0,
    'genshin_impact': 60.0, 'sekiro_shadows_die_twice': 60.0, 'tekken_7': 60.0, 'the_binding_of_isaac_rebirth': 60.0,
    'honkai_star_rail': 60.0, 'neverness_to_everness': 120.0, 'wuthering_waves': 120.0, 'apex': 300.0, 'overwatch2': 600.0,
}

# The 1% low that feels smooth, relative to the average, by the first matching genre.
_SMOOTH_LOW1 = (
    ({'fps', 'valorant', 'cs', 'cs2', 'competitive'}, 0.86),
    ({'rpg', 'aaa', 'action'}, 0.80),
    ({'mmo', 'lostark', 'wow', 'mmorpg'}, 0.77),
    ({'sim', 'simulation', 'cities'}, 0.73),
    ({'openworld', 'open_world'}, 0.76),
    ({'subculture', 'anime'}, 0.82),
)
_SMOOTH_LOW1_DEFAULT = 0.79


def _slug(name: Any) -> str:
    return normalize_text(name).replace(' ', '_')


@lru_cache(maxsize=1)
def _ids_by_name(options: Tuple[Tuple[str, str, Tuple[str, ...]], ...]) -> Dict[str, str]:
    ids: Dict[str, str] = {}
    for identifier, label, aliases in options:
        for name in (label, *aliases):
            ids.setdefault(_slug(name), identifier)  # The first game keeps a shared alias.
    return ids


def normalized_game_key(game: Any) -> str:
    """Return the catalogue's id for a game's name, or the name itself in the same form."""
    key = _slug(game)
    # The names are part of the cache key, so that an edited catalogue is noticed.
    options = tuple((item['id'], item['label'], tuple(item.get('aliases') or ())) for item in GAME_OPTIONS)
    return _ids_by_name(options).get(key, _OTHER_NAMES.get(key, key))


def game_key_variants(game: str) -> Set[str]:
    """Return every spelling under which benchmarks of a game may be stored."""
    key = _slug(game)
    return {key, key.replace('_', ''), *_BENCHMARK_NAMES.get(key, ())}


def game_profile(game: str) -> Tuple[str, float]:
    """Return the genre of a game and its speed relative to an average game."""
    return _GENRE_AND_SPEED.get(_slug(game), ('default', 1.0))


def fps_profile(game: str) -> Dict[str, Any]:
    """Return the workload model of a game."""
    return GAME_FPS_PROFILES.get(_slug(game), GAME_FPS_PROFILES['default'])


def game_genre_for_id(game: Any) -> str:
    key = normalized_game_key(game)
    listed = next((item.get('genre') for item in GAME_OPTIONS if item.get('id') == key), None)
    return normalize_text(listed or game_profile(key)[0]) or 'default'


def frame_cap(key: str) -> Optional[float]:
    """Return the highest frame rate that a game allows, given its id in the catalogue."""
    return _FRAME_CAPS.get(key)


def game_frame_cap(game: Any) -> Optional[float]:
    return frame_cap(normalized_game_key(game))


def display_target(refresh: int, cap: Optional[float]) -> float:
    """Return the frame rate that fills the display, as far as the game allows it."""
    return min(float(refresh), cap or math.inf)


def target_fps_for_game(refresh: int, game: str) -> float:
    return display_target(refresh, game_frame_cap(game))


def low1_ratio_for_genres(genres: Iterable[str]) -> float:
    wanted = set(genres)
    return next((ratio for names, ratio in _SMOOTH_LOW1 if names & wanted), _SMOOTH_LOW1_DEFAULT)
