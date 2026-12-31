"""Download a picture of each game from its store or maker, and record where it came from.

    python3 scripts/refresh_game_icons.py [--games valorant fortnite]

The pictures go to `public/assets/game-icons`, their origin to `data/game_icons.json`.
"""
from __future__ import annotations

import argparse
from concurrent.futures import as_completed, ThreadPoolExecutor
import io
import json
from pathlib import Path
import sys
from typing import Dict, Iterable, NamedTuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcbuilder.catalogs.game_catalog_additions import ADDITIONAL_GAMES  # noqa: E402
from pcbuilder.common.downloads import download_source  # noqa: E402
from scripts.game_sources import now, sha256  # noqa: E402

ICON_FOLDER = ROOT / 'public/assets/game-icons'
MANIFEST_PATH = ROOT / 'data/game_icons.json'
SIZE = 144, 96

# The number of a game in the store of Steam.
STEAM = {
    'dota2': 570, 'f1_24': 2488620, 'the_last_of_us1': 1888930, 'spider_man2': 2651280, 'ratchet_clank': 1895880,
    'space_marine2': 2183900, 'expedition33': 1903340, 'csgo2': 730, 'overwatch2': 2357570, 'apex': 1172470,
    'rainbow6': 359550, 'pubg': 578080, 'cyberpunk2077': 1091500, 'baldurs_gate3': 1086940, 'god_of_war_ragnarok': 2322010,
    'black_myth_wukong': 2358720, 'witcher3': 292030, 'elden_ring': 1245620, 'ghost_of_tsushima': 2215430,
    'red_dead_redemption2': 1174180, 'horizon_forbidden_west': 2420110, 'hogwarts_legacy': 990080, 'starfield': 1716740,
    'wuthering_waves': 3513350, 'lostark': 1599340, 'ffxiv': 39210, 'cities_skylines2': 949230, 'msfs2024': 2537590,
    'farming_sim': 2300320, 'marvel_rivals': 2767030, 'cod_black_ops6': 2933620, 'dragons_dogma2': 2054970,
    'dying_light2': 534380, 'resident_evil4': 2050650,
    **{game['id']: game['steam_app_id'] for game in ADDITIONAL_GAMES if game.get('steam_app_id')},
}
# The number of a game in the App Store. Not every publisher sells in the American one.
APPLE = {'genshin_impact': 1517783697, 'zenless_zone_zero': 1606356401, 'honkai_star_rail': 1599719154,
         'silver_palace': 6758292278, 'azur_promilia': 6754899430}
APPLE_COUNTRY = {'azur_promilia': 'kr'}
# The page of a game whose icon or preview picture is used.
PAGES = {'valorant': 'https://playvalorant.com/en-us/', 'csgo': 'https://blog.counter-strike.net/',
         'wow': 'https://worldofwarcraft.blizzard.com/en-us/', 'alan_wake2': 'https://www.alanwake.com/'}


class Artwork(NamedTuple):
    page: str
    image: str
    name: str


# Games whose picture was chosen by hand.
CHOSEN = {
    'league_of_legends': Artwork(
        'https://www.leagueoflegends.com/en-us/',
        'https://cmsassets.rgpub.io/sanity/images/dsfx7636/news/565197caf987af4e4da307df6e2b235a28714736-837x469.jpg'
        '?accountingTag=LoL?w=1200&h=630&fm=webp&fit=crop&crop=center', 'League of Legends'),
    'fortnite': Artwork(
        'https://www.fortnite.com/',
        'https://cdn2.unrealengine.com/links-admin-FNECO_42-10_Tailgate_Keyart_DiscoverTile_480x270-4bceb7c5.jpg',
        'Fortnite Battle Royale'),
    'cod_black_ops6': Artwork(
        'https://www.callofduty.com/en/store/games/blackops6',
        'https://www.callofduty.com/content/dam/atvi/callofduty/cod-touchui/store/games/bo6/BO6_Banner.webp?imwidth=828',
        'Call of Duty Black Ops 6'),
}
ALL_GAMES = list(dict.fromkeys([*STEAM, *PAGES, *APPLE, *CHOSEN]))


def fetch(url: str) -> bytes:
    return download_source(url, timeout=25).data


def steam_artwork(app: int) -> Artwork:
    answer = json.loads(fetch(f'https://store.steampowered.com/api/appdetails?appids={app}&l=english&cc=us'))
    details = next((entry for entry in answer.values() if entry.get('data', {}).get('steam_appid') == app), {})
    if not details.get('success'):
        raise ValueError('Store unavailable')
    return Artwork(f'https://store.steampowered.com/app/{app}/', details['data']['header_image'], details['data']['name'])


def apple_artwork(app: int, country: str) -> Artwork:
    found = json.loads(fetch(f'https://itunes.apple.com/lookup?id={app}&country={country}'))['results'][0]
    return Artwork(f'https://apps.apple.com/{country}/app/id{app}', found['artworkUrl100'], found['trackName'])


def page_artwork(page: str) -> Artwork:
    soup = BeautifulSoup(fetch(page), 'html.parser')
    icon = soup.find('link', rel=lambda kind: kind and 'icon' in kind)
    image = icon['href'] if icon and icon.get('href') else soup.find('meta', property='og:image')['content']
    return Artwork(page, urljoin(page, image), soup.title.get_text(strip=True))


def find_artwork(game: str) -> Artwork:
    if game in CHOSEN:
        return CHOSEN[game]
    if game in STEAM:
        return steam_artwork(STEAM[game])
    if game in APPLE:
        return apple_artwork(APPLE[game], APPLE_COUNTRY.get(game, 'us'))
    return page_artwork(PAGES[game])


def save_icon(game: str, raw: bytes) -> None:
    """Store a small JPEG, with white where the picture is transparent."""
    with Image.open(io.BytesIO(raw)) as image:
        if min(image.size) < 16:
            raise ValueError('Image too small')
        picture = image.convert('RGBA')
    icon = Image.new('RGBA', picture.size, 'white')
    icon.alpha_composite(picture)
    icon = icon.convert('RGB')
    icon.thumbnail(SIZE)
    icon.save(ICON_FOLDER / f'{game}.jpg', quality=88)


def collect(game: str) -> Dict[str, str]:
    artwork = find_artwork(game)
    raw = fetch(artwork.image)
    save_icon(game, raw)
    return {'name': artwork.name, 'source_url': artwork.page, 'image_url': artwork.image, 'sha256': sha256(raw), 'checked_at': now()}


def refresh(games: Iterable[str]) -> None:
    """Collect these games. One that fails keeps its picture and its entry."""
    ICON_FOLDER.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8')) if MANIFEST_PATH.exists() else {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = {pool.submit(collect, game): game for game in games}
        for future in as_completed(pending):
            game = pending[future]
            try:
                manifest[game] = future.result()
                print(game, manifest[game]['name'])
            except Exception as error:  # The other games may still work.
                print(game, 'FAILED', error)
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main() -> None:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--games', nargs='+', choices=ALL_GAMES, default=ALL_GAMES)
    refresh(parser.parse_args().games)


if __name__ == '__main__':
    main()
