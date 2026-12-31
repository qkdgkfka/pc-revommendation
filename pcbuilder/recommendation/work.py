"""How well a build suits the kinds of work that the site knows, from 0 to 100."""
from __future__ import annotations

from typing import Any, Dict, Mapping

from ..catalogs.work_profiles import WORK_PROFILES
from ..common.numbers import clamp, safe_float
from .parts import Part

_SUITABILITY = ((85, '매우 적합', 'excellent'), (70, '적합', 'good'), (50, '보통', 'normal'), (35, '부적합', 'poor'),
                (0, '매우 부적합', 'bad'))


def gpu_work_index(gpu: Part) -> float:
    """Return the index of a graphics card at the resolution that suits it best."""
    return max(safe_float(gpu.get('perf_1080')), safe_float(gpu.get('perf_1440')) * 1.25,
               safe_float(gpu.get('perf_2160')) * 1.6)


def work_component_norms(parts: Mapping[str, Part]) -> Dict[str, float]:
    """Return how far each part is from what any work could use, from 0 to 1."""
    cpu, ram, storage = (parts.get(kind) or {} for kind in ('cpu', 'ram', 'storage'))
    return {
        'gpu': clamp(gpu_work_index(parts.get('gpu') or {}) / 100.0),
        'cpu': clamp(safe_float(cpu.get('perf')) / 100.0),
        'ram': clamp(safe_float(ram.get('gb'), 16.0) / 64.0),
        'storage': clamp(safe_float(storage.get('capacity'), 1000.0) / 1000.0 / 2.0),
    }


def score_work_profile(parts: Mapping[str, Part], work_profile: str) -> int:
    """Rate a build for one kind of work. Whatever falls short of its needs costs extra."""
    profile, norms = WORK_PROFILES[work_profile], work_component_norms(parts)
    needs = profile['requirements']
    score = sum(weight * norms[kind] for kind, weight in profile['weights'].items()) * 100.0

    memory = safe_float(parts['ram'].get('gb'), 16.0)
    storage_tb = safe_float(parts['storage'].get('capacity'), 1000.0) / 1000.0
    penalty = min(22.0, max(0.0, needs['gpu'] - norms['gpu'] * 100.0) * 0.36)
    penalty += min(18.0, max(0.0, needs['cpu'] - norms['cpu'] * 100.0) * 0.30)
    if memory < needs['ram_gb']:
        penalty += 8.0 if memory >= needs['ram_gb'] * 0.5 else 16.0
    if storage_tb < needs['storage_tb']:
        penalty += 4.0
    return int(round(clamp(score - penalty, 0.0, 100.0)))


def estimate_work_scores(parts: Mapping[str, Part], selected_profile: str) -> Dict[str, Dict[str, Any]]:
    """Rate a build for every kind of work, and mark the one that was asked for."""
    scores = {}
    for key, profile in WORK_PROFILES.items():
        score = score_work_profile(parts, key)
        label, level = next((label, level) for least, label, level in _SUITABILITY if score >= least)
        scores[key] = {'score': score, 'label': label, 'level': level, 'name': profile['label'],
                       'group': profile['group'], 'selected': key == selected_profile}
    return scores
