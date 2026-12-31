"""Optional rendering scenarios; generated display FPS is not render FPS.

Exact upscaling rows come from the same reviewed snapshot as native measurements.
Other scenarios are explicitly wide-range workload estimates, not benchmarks.
"""
from __future__ import annotations

from functools import lru_cache
import math
import re
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Tuple

from ..common.numbers import positive_number
from . import game_database, rendering_model
from .ray_tracing_estimates import ray_tracing_scenario
from .rendering_calibration import calibration_context, calibration_data, fg_prediction, selected_pairs, upscale_prediction

Part = Mapping[str, Any]
Row = Dict[str, Any]

# Feature support is game specific. Competitive games without these features
# must never receive an invented DLSS/FG uplift.
MFG_GAMES = {
    'alan_wake2', 'black_myth_wukong', 'cyberpunk2077', 'dragons_dogma2', 'dying_light2', 'god_of_war_ragnarok',
    'hogwarts_legacy', 'marvel_rivals', 'starfield',
}
DLSS_FG_GAMES = MFG_GAMES | {'ghost_of_tsushima', 'horizon_forbidden_west', 'witcher3'}
DLSS_GAMES = DLSS_FG_GAMES | {'baldurs_gate3', 'cod_black_ops6', 'fortnite', 'red_dead_redemption2'}
# What a review used in a game that the lists of the makers do not mention, with the number of frames per rendered one.
REVIEWED_FEATURES = {
    'neverness_to_everness': {'FSR': {'upscaling': 1}},
    'silver_palace': {'DLSS': {'upscaling': 1, '2': 1, '4': 1}, 'FSR': {'upscaling': 1, '2': 1}},
    'azur_promilia': {'DLSS': {'upscaling': 1}, 'FSR': {'upscaling': 1}},
    'seven_deadly_sins_origin': {'DLSS': {'upscaling': 1, '2': 1}},
}
# Games without a native resolution. They draw at most 90 % of it, and in 4K no more than 1440p. The measured frame rates
# without generated frames already contain the upscaling, so nothing may be added for it.
ALWAYS_UPSCALED = {'silver_palace'}
_GENERATION = {2: ('fg2', 'FG 2×'), 4: ('mfg4', 'MFG 4×')}


@lru_cache(maxsize=1)
def graphics_measurements() -> Tuple[Row, ...]:
    """Return the reviewed frame rates with a graphics feature switched on."""
    return tuple(row for row in game_database.reviewed_data().get('graphics_measurements', [])
                 if positive_number(row.get('avg_fps')) and str(row.get('source_url')).startswith('https://')
                 and len(str(row.get('evidence_sha256'))) == 64)


@lru_cache(maxsize=1)
def feature_support() -> Dict[str, Dict[str, Any]]:
    """Return which games offer upscaling and frame generation, according to the lists of the maker."""
    return game_database.reviewed_data().get('feature_support', {})


def graphics_scenarios(gpu: Part, cpu: Part, game: str, resolution: Any, fps: Dict[str, Any],
                       reference_estimator: Callable[[Row], float]) -> List[Row]:
    """Return the frame rate without optional modes, and with each one that the game and the card offer.

    `reference_estimator` returns the frame rate without the mode for a row of `graphics_measurements`.
    """
    modes = _Modes(gpu, game, resolution, fps)
    features = modes.features
    rows = [modes.native_row()]
    if features.upscaler:
        upscaled = modes.measured_upscaling(cpu, reference_estimator) or modes.estimated_upscaling()
        rows.append(upscaled.row)
        if upscaled.rendered:
            rows += [modes.frame_generation(factor, upscaled) for factor in features.factors]
        _attach_lows(rows, fps, features.technology)
    ray_tracing = ray_tracing_scenario(gpu, cpu, game, resolution, fps)
    if ray_tracing:
        rows.append(ray_tracing)
    if not features.upscaler:
        rows.append(_unavailable('upscale', 'DLSS / FSR · FG', 'support_unconfirmed', '게임·GPU 조합의 해당 기능 지원이 확인되지 않음'))
    return [{'technology': features.technology, **row} for row in rows]


def _unavailable(mode: str, label: str, reason: str, note: str) -> Row:
    return {'id': f'{mode}_unavailable', 'label': label, 'supported': False, 'avg_fps': None,
            'method': 'unavailable', 'unavailable_reason': reason, 'note': note}

# ---------------------------------------------------------------- what a game and a card support


class _Features(NamedTuple):
    """What a game offers on a card, with the technology of the maker of the card."""
    technology: Optional[str] = None
    upscaler: Optional[str] = None  # The name of the upscaling, or None where support is not confirmed.
    version: Optional[str] = None  # Of FSR: what was measured with one version tells nothing about another.
    factors: Tuple[int, ...] = ()  # How many frames can be shown for each one that is rendered.
    overridden: Tuple[int, ...] = ()  # The factors that only the app of the maker may add to the game.


def _features(gpu: Part, game: str) -> _Features:
    identity = ' '.join(str(gpu.get(key) or '') for key in ('name', 'id', 'performance_ref_id')).lower()
    if 'rtx' in identity:
        return _geforce_features(identity, game)
    return _radeon_features(identity, game) if 'rx' in identity else _Features()


def _geforce_features(identity: str, game: str) -> _Features:
    support = feature_support().get(game)
    if support is None:
        upscaling, generation, multi_generation = game in DLSS_GAMES, game in DLSS_FG_GAMES, game in MFG_GAMES
    else:
        upscaling, generation, multi_generation = support['dlss'], support['fg'], support['mfg']
    if support is None or support.get('matched_name', '') is None:
        # A review that measured a feature proves the support that the lists of the makers do not mention.
        counts = _reviewed_counts(game, 'DLSS')
        upscaling = upscaling or bool(counts)
        generation = generation or bool(counts.get('2') or counts.get('4'))
        multi_generation = multi_generation or bool(counts.get('4'))
    if not upscaling:
        return _Features('DLSS')
    factors: Tuple[int, ...] = ()
    if generation and re.search(r'rtx[\s_-]*[45]\d{3}', identity):
        factors = (2, 4) if multi_generation and re.search(r'rtx[\s_-]*50\d{2}', identity) else (2,)
    notes = {2: 'fg_note', 4: 'mfg_note'}
    return _Features('DLSS', _upscaler_name('DLSS', game), None, factors,
                     tuple(factor for factor in factors if support and 'NV' in support.get(notes[factor], '')))


def _radeon_features(identity: str, game: str) -> _Features:
    support = calibration_data()['fsr_support'].get(game, {})
    if not support or support.get('matched_name', '') is None:
        counts = _reviewed_counts(game, 'FSR')
        if counts:
            support = {'fsr': True, 'fg': bool(counts.get('2')), 'version': 'FSR'}
    if not support.get('fsr'):
        return _Features('FSR')
    generation = support.get('fg') and re.search(r'rx[\s_-]*[5679]\d{3}', identity)
    return _Features('FSR', _upscaler_name(support.get('version', 'FSR'), game), support.get('version'),
                     (2,) if generation else ())


def _reviewed_counts(game: str, technology: str) -> Dict[str, int]:
    """Return how often reviews measured the features of a technology in a game."""
    return {**REVIEWED_FEATURES.get(game, {}).get(technology, {}),
            **rendering_model.measured_features(game).get(technology, {})}


def _upscaler_name(technology: str, game: str) -> str:
    return technology.split()[0] if game in ALWAYS_UPSCALED else f'{technology} Quality'

# ---------------------------------------------------------------- the modes


class _Upscaled(NamedTuple):
    row: Row
    rendered: Optional[float]  # None where nothing is known about the upscaling.
    uncertainty: float = 0.0


class _Modes:
    """Derive the optional modes of a card in a game from the frame rate without them."""

    def __init__(self, gpu: Part, game: str, resolution: Any, fps: Dict[str, Any]) -> None:
        outlook = fps.get('high_setting_outlook') or {}
        self.gpu, self.game, self.resolution, self.fps = gpu, game, resolution, fps
        self.features = _features(gpu, game)
        self.native = float(fps['fps_by_option']['high'])
        self.uncertainty = outlook.get('uncertainty') or 0.0
        self.cap = fps.get('frame_cap') or math.inf
        # A game that limits its frame rate hides what the parts have in reserve.
        self.reachable = max(self.native, outlook.get('avg_fps') or 0.0) if self.native >= self.cap else self.native
        self.bottleneck = fps.get('bottleneck') or {}
        self.processor_limit = self.bottleneck.get('cpu_fps_ceiling') or outlook.get('processor_limit')
        # FSR 1 only enlarges a picture. Nothing about it follows from the later versions.
        self.learnable = self.features.version != 'FSR 1'

    def native_row(self) -> Row:
        return {'id': 'native', 'label': '기본 · RT / FG 끔', 'supported': True, 'generated': False,
                'avg_fps': self.native, 'render_fps': self.native, 'range': self.fps['fps_range_by_option']['high'],
                'method': self.fps['fps_source'], 'note': '풀옵 · 네이티브'}

    def measured_upscaling(self, cpu: Part, reference_estimator: Callable[[Row], float]) -> Optional[_Upscaled]:
        """Return the measurement of exactly this build, if it also reached the same without upscaling."""
        if self.features.technology != 'DLSS' or self.game in ALWAYS_UPSCALED:
            return None
        gpu_id, cpu_id = (part.get('performance_ref_id') or part.get('id') for part in (self.gpu, cpu))
        wanted = {'game': self.game, 'mode': 'upscale', 'gpu_id': gpu_id, 'cpu_id': cpu_id,
                  'resolution': str(self.resolution), 'preset': 'high'}
        for row in graphics_measurements():
            if row['generated'] or any(row[key] != value for key, value in wanted.items()):
                continue
            source = reference_estimator(row)
            if abs(self.native - source) > .1:
                continue
            value = round(row['avg_fps'] * (self.native / source if source > 0 else 1.0), 1)
            return _Upscaled({
                'id': 'upscale', 'label': row['label'], 'supported': True, 'generated': False,
                'avg_fps': row['avg_fps'], 'render_fps': value,
                'range': {'min': round(value * .9, 1), 'max': round(value * 1.1, 1)},
                'method': 'mode_measurement', 'source_url': row['source_url'],
                'reference_resolution': row['resolution'], 'preset_label': row.get('preset_label', row['preset']),
                'note': f'{row["note"]} · 동일 구성 실측'}, row['avg_fps'])
        return None

    def estimated_upscaling(self) -> _Upscaled:
        """Return what follows from the measurements of other systems with and without upscaling."""
        gpu, game, resolution = self.gpu, self.game, self.resolution
        technology, upscaler, version = self.features[:3]
        base = {'id': 'upscale', 'label': upscaler, 'supported': True, 'generated': False}
        if game in ALWAYS_UPSCALED:
            rendered = round(self.reachable, 1)
            shown = round(min(rendered, self.cap), 1)
            return _Upscaled({
                **base, 'label': f'{upscaler} · 게임 기본값', 'avg_fps': shown, 'render_fps': shown,
                'range': self.fps['fps_range_by_option']['high'], 'method': 'workload_estimate',
                'note': '네이티브 해상도 설정이 없는 게임입니다. 기본 FPS에 업스케일링이 이미 포함되어 있습니다.',
            }, rendered, self.uncertainty)
        learned = self.learnable and rendering_model.upscaling(
            self.reachable, gpu, game, resolution, technology, self.processor_limit)
        if learned:
            rendered, uncertainty = round(learned.fps, 1), math.hypot(self.uncertainty, learned.uncertainty)
            shown = round(min(rendered, self.cap), 1)
            likely = rendering_model.likely_range(rendered, uncertainty)
            return _Upscaled({
                **base, 'avg_fps': shown, 'render_fps': shown, 'method': 'mode_calibrated_estimate',
                'range': {end: min(value, self.cap) for end, value in likely.items()},
                'range_method': 'hidden_measurement_error', **self._learned_evidence(learned, 'upscale_calibration'),
                'note': 'Quality 전후 실측으로 학습한 GPU 부하 감소와 CPU 제한을 반영한 추정',
            }, rendered, uncertainty)
        estimate = upscale_prediction(self.native, gpu, game, resolution, technology, self.bottleneck, version=version)
        if not estimate:
            return _Upscaled(_unavailable('upscale', upscaler, 'missing_evidence',
                                          '기능은 지원되지만 검증된 Quality 전후 측정 자료가 없습니다.'), None)
        rendered, samples = round(estimate[0], 1), estimate[1]
        return _Upscaled({
            **base, 'avg_fps': rendered, 'render_fps': rendered, 'method': 'mode_calibrated_estimate',
            'range': {'min': round(min(self.native, rendered) * .8, 1), 'max': round(rendered * 1.25, 1)},
            'source_url': samples[0]['source_url'], **calibration_context(samples, game),
            'note': 'Quality 전후 실측 비율과 CPU 제한을 반영한 추정'}, rendered)

    def frame_generation(self, factor: int, upscaled: _Upscaled) -> Row:
        """Return the frame rate of the display if `factor` frames are shown for each upscaled one."""
        features, (mode, name) = self.features, _GENERATION[factor]
        cohort = 4 in features.factors
        learned = self.learnable and rendering_model.frame_generation(
            upscaled.rendered, self.gpu, self.game, self.resolution, features.technology, factor, self.processor_limit)
        if learned:
            prediction = {**self._learned_evidence(learned, 'fg_calibration', factor, cohort_generation=cohort),
                          **self._learned_generation(learned, upscaled, factor)}
        else:
            prediction = fg_prediction(upscaled.rendered, self.gpu, self.game, self.resolution, features.technology, factor,
                                       cohort_generation=cohort, version=features.version)
        if prediction is None:
            return _unavailable(mode, name, 'missing_evidence', '이 배율의 검증된 프레임 생성 전후 측정 자료가 없습니다.')
        return {
            **prediction, 'id': mode, 'label': f'{features.upscaler} + {name}', 'supported': True, 'generated': True,
            'method': 'workload_estimate', 'source_url': next(iter(prediction['calibration_sources']), ''),
            'support_note': 'NVIDIA App 오버라이드가 필요할 수 있음' if factor in features.overridden else '',
            'note': 'FG 전후 실측에서 구한 처리 시간으로 보정 · 1% Low는 실제 렌더링 속도를 따라 추정'}

    def _learned_generation(self, learned: rendering_model.Estimate, upscaled: _Upscaled, factor: int) -> Row:
        # The game limits the rendered frames only.
        display = min(learned.fps, factor * self.cap)
        return {'avg_fps': round(display, 1), 'render_fps': round(display / factor, 1),
                'base_render_fps': round(upscaled.rendered, 1),
                'overhead_ms': round(max(0.0, 1000 * factor / display - 1000 / upscaled.rendered), 3),
                'range': rendering_model.likely_range(display, upscaled.uncertainty, learned.uncertainty),
                'range_method': 'hidden_measurement_error'}

    def _learned_evidence(self, learned: rendering_model.Estimate, kind: str, factor: Optional[int] = None,
                          **options: Any) -> Row:
        """Describe an estimate, with the reviewed pairs of the same game as references where there are any."""
        technology = self.features.technology
        pairs = [pair for pair in selected_pairs(kind, technology, self.gpu, self.game, self.resolution, factor,
                                                 version=self.features.version, **options) if pair['game'] == self.game]
        context = (calibration_context(pairs, self.game) if pairs
                   else {'calibration_references': [], 'calibration_workload_note': '', 'calibration_sources': []})
        sources = list(dict.fromkeys([*context['calibration_sources'], *learned.sources]))
        return {**context, **rendering_model.evidence(learned, technology), 'calibration_sources': sources,
                'source_url': sources[0] if sources else ''}


def _attach_lows(rows: List[Row], fps: Dict[str, Any], technology: Optional[str]) -> None:
    """Add the 1% low of upscaling and frame generation, from the native one and what was measured with each mode."""
    outlook = fps.get('high_setting_outlook') or {}
    native, native_low = outlook.get('avg_fps'), outlook.get('low1_fps')
    upscaled = next((row for row in rows if row['id'] == 'upscale'), None)
    if not native or not native_low or not upscaled:
        return
    shown, uncertainty = upscaled['avg_fps'], outlook.get('low1_uncertainty') or 0.0
    average = max(shown, native) if shown >= (fps.get('frame_cap') or math.inf) else shown
    low = min(shown, rendering_model.upscaled_low(
        average, native, native_low, outlook.get('processor_limit'), outlook.get('low1_processor_effect')))
    upscaled.update(low1_fps=round(low, 1), low1_method='interpolated',
                    low1_range=rendering_model.likely_range(low, uncertainty))
    for row in rows:
        if not row.get('generated') or not row.get('render_fps'):
            continue
        generated = rendering_model.generated_low(row['render_fps'], low / shown, technology,
                                                  round(row['avg_fps'] / row['render_fps']))
        if generated:
            row.update(low1_fps=round(min(row['avg_fps'], generated[0]), 1), low1_method='interpolated',
                       low1_range=rendering_model.likely_range(generated[0], uncertainty, generated[1]))
