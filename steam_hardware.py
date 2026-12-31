"""Save which desktop graphics cards the participants of the Steam survey use, in `data/steam_gpu_usage.json`.

    python3 steam_hardware.py

The server does not read the file: recommendations never wait for Steam.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import unescape
import json
import re
from typing import Any, Dict

from pcbuilder.common.downloads import download_source
from pcbuilder.common.files import write_atomically
from pcbuilder.paths import DATA_DIR

SOURCE_URL = 'https://store.steampowered.com/hwsurvey/videocard/'
SNAPSHOT_PATH = DATA_DIR / 'steam_gpu_usage.json'

_MONTH = re.compile(r'Hardware (?:&amp;|&) Software Survey:\s*([A-Za-z]+)\s+(\d{4})')
_TABLE_START = 'ALL VIDEO CARDS'
_TABLE_END = re.compile(r'class="substats_col_left col_header"[^>]*>DIRECTX', re.I)
_ROW = re.compile(r'<div\s+class="substats_row\s+row_\d+"[^>]*>')
_NAME = re.compile(r'<div\s+class="hws_flex"[^>]*>.*?<span[^>]*>(.*?)</span>', re.S)
_SHARE = re.compile(r'class="substats_col_month_last_pct"[^>]*>\s*(?:<strong>)?\s*([0-9.]+)%')
_MODEL = re.compile(r'\b(rtx|gtx|rx)\s*(\d{3,5})\s*(ti\s*super|super|ti|xtx|xt|gre)?\b')


def gpu_key(name: Any) -> str:
    """Return a model such as 'rtx4070tisuper', or '' for a notebook or an unknown card."""
    text = str(name or '').lower()
    model = _MODEL.search(text)
    if not model or any(word in text for word in ('laptop', 'notebook', 'mobile')):
        return ''
    return ''.join(model.groups(default='')).replace(' ', '')


def parse_steam_survey(html: str) -> Dict[str, Any]:
    """Read the table of all cards. An incomplete page raises ValueError."""
    published = _MONTH.search(html)
    if not published:
        raise ValueError('Steam survey month was not found')
    year, month = published[2], datetime.strptime(published[1], '%B').month
    table = _TABLE_END.split(html[html.index(_TABLE_START):], maxsplit=1)[0]
    cards: Dict[str, Dict[str, Any]] = {}
    for row in _ROW.split(table)[1:]:
        label, share = _NAME.search(row), _SHARE.search(row)
        name = unescape(re.sub(r'<[^>]+>', '', label[1])).strip() if label else ''
        key = gpu_key(name)
        if key and share:
            cards.setdefault(key, {'name': name, 'share_percent': float(share[1])})
    if len(cards) < 10:
        raise ValueError('Steam survey table was incomplete')
    return {
        'source_url': SOURCE_URL,
        'survey_month': f'{year}-{month:02d}',
        'survey_label': f'{year}년 {month}월',
        'population': 'Steam 하드웨어 설문 참여 사용자 · 전체 그래픽카드 표',
        'note': '전체 PC 사용자의 전수 통계가 아니며, 점유율은 성능 지표가 아닙니다. 노트북 GPU는 데스크톱 추천에서 제외합니다.',
        'fetched_at': datetime.now(timezone.utc).isoformat(),
        'cards': cards,
    }


def main() -> None:
    snapshot = parse_steam_survey(download_source(SOURCE_URL, timeout=10).data.decode('utf-8'))
    write_atomically(SNAPSHOT_PATH, json.dumps(snapshot, ensure_ascii=False, indent=2))
    print(f"Saved {len(snapshot['cards'])} desktop GPU usage rows ({snapshot['survey_month']})")


if __name__ == '__main__':
    main()
