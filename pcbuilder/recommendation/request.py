"""What a visitor asks for, in one form however the page or an older version of it sends it."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Dict, Optional, Tuple

from ..catalogs.work_profiles import WORK_ALIASES, WORK_PROFILES
from ..common.display import refresh_value, resolution_key
from ..common.numbers import safe_int
from ..performance.games import DEFAULT_GAME, normalized_game_key
from ..products.graphics_names import normalize_gpu_maker_prefs, vendor_normalize
from ..products.product_parsing import normalize_text
from .policy import BUDGET_HEADROOM

TIERS = ('low', 'mid', 'high')
DEFAULT_WORK_PROFILE = 'video_4k'
_DEFAULT_BUDGET, _LEAST_BUDGET = 1_500_000, 300_000
# Where the tiers lie between the lowest and the highest amount, or as a share of the highest one alone.
_SHARE_OF_RANGE = {'low': 0.30, 'mid': 0.65, 'high': 1.00}
_SHARE_OF_BUDGET = {'low': 0.55, 'mid': 0.80, 'high': 1.00}


def tier_budget_for_user(budget: Any, tier: str, budget_min: Any = 0) -> int:
    """Place the tiers inside the selected budget range, not above it."""
    highest = max(_LEAST_BUDGET, safe_int(budget, _DEFAULT_BUDGET))
    lowest = safe_int(budget_min, 0)
    if 0 < lowest < highest:
        return lowest + int((highest - lowest) * _SHARE_OF_RANGE[tier])
    return max(_LEAST_BUDGET, int(highest * _SHARE_OF_BUDGET[tier]))


def normalize_work_profile(value: Any) -> str:
    key = normalize_text(value).replace(' ', '_')
    key = WORK_ALIASES.get(key, key)
    return key if key in WORK_PROFILES else DEFAULT_WORK_PROFILE


def _genres(value: Any) -> Tuple[str, ...]:
    """Read a list of genres, or a text that names them."""
    names = value.replace(',', ' ').split() if isinstance(value, str) else value if isinstance(value, list) else ()
    return tuple(filter(None, (str(name).strip().lower() for name in names))) or ('default',)


@dataclass(frozen=True)
class RecommendationRequest:
    """Normalized recommendation input shared by ranking, plans, and API output."""

    budget_min: int
    budget_max: Optional[int]  # None if the budget is unlimited.
    resolution: str
    refresh: int
    genres: Tuple[str, ...]
    gpu_pref: str
    gpu_brands: Tuple[str, ...]
    game: str
    mode: str
    work_profile: str

    @classmethod
    def from_payload(cls, payload: Any) -> RecommendationRequest:
        if isinstance(payload, cls):
            return payload
        data = payload if isinstance(payload, dict) else {}
        budget = max(_LEAST_BUDGET, safe_int(data.get('budget'), _DEFAULT_BUDGET))
        budget_max: Optional[int] = max(_LEAST_BUDGET, safe_int(data.get('budget_max'), budget))
        budget_min = max(0, safe_int(data.get('budget_min'), 0))
        if data.get('budget_mode') == 'unlimited':
            budget_min, budget_max = 0, None
        elif budget_min > budget_max:
            budget_min = 0
        return cls(
            budget_min=budget_min,
            budget_max=budget_max,
            resolution=resolution_key(data.get('resolution', '1080')),
            refresh=refresh_value(data.get('refresh', 60)),
            genres=_genres(data.get('genres') or data.get('genre')),
            gpu_pref=vendor_normalize(data.get('gpu_pref', 'ANY')),
            gpu_brands=tuple(normalize_gpu_maker_prefs(
                data.get('gpu_brands') or data.get('gpu_makers') or data.get('gpu_brand_prefs'))),
            game=normalized_game_key(data.get('game') or DEFAULT_GAME),
            mode='work' if normalize_text(data.get('mode', 'game')) == 'work' else 'game',
            work_profile=normalize_work_profile(data.get('work_profile') or data.get('work') or data.get('work_type')),
        )

    def as_payload(self) -> Dict[str, Any]:
        return {
            'budget': self.budget_max,
            'budget_min': self.budget_min,
            'budget_max': self.budget_max,
            'budget_mode': self.budget_mode,
            'resolution': self.resolution,
            'refresh': self.refresh,
            'genres': list(self.genres),
            'gpu_pref': self.gpu_pref,
            'gpu_brands': list(self.gpu_brands),
            'game': self.game,
            'mode': self.mode,
            'work_profile': self.work_profile,
        }

    @property
    def unlimited(self) -> bool:
        return self.budget_max is None

    @property
    def budget_mode(self) -> str:
        return 'unlimited' if self.unlimited else 'soft'

    @property
    def search_ceiling(self) -> float:
        """The highest price of a build that is worth showing."""
        return math.inf if self.unlimited else int(self.budget_max * (1 + BUDGET_HEADROOM))

    def tier_budget(self, tier: str) -> int:
        """Return what a tier should cost, or 0 without a limit."""
        return 0 if self.unlimited else tier_budget_for_user(self.budget_max, tier, self.budget_min)
