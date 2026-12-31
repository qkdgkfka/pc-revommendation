"""Learn what every graphics card and processor of the catalogue delivers in every game.

    python scripts/train_frame_rate_model.py              train and write data/frame_rate_model.json
    python scripts/train_frame_rate_model.py --evaluate   only report the error on hidden measurements

It needs numpy, scipy and torch. The server does not: it only reads the result.

A frame needs work of the card and of the processor. Two estimators learn a
frame rate limit for each of them from `data/frame_rate_training.json.gz`:
effects (a level per game, card, resolution, preset and their combinations, each
held back by a prior) and small neural networks with an embedding per game and
part. The average of both predicts hidden measurements better than either alone.

Every review plays another scene. How far its results are from those of others is
learned beside the limits, for the frame rate and for the load of the processor,
so that a site with many results does not decide alone how demanding a game is.
"""
from __future__ import annotations

import argparse
import collections
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('VECLIB_MAXIMUM_THREADS', '1')

import numpy as np
from scipy.optimize import minimize
import scipy.sparse as sparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.processor_facts import FACTS, FAMILY_LEVELS, chip_of, core_measure  # noqa: E402
from pcbuilder.catalogs.game_catalog import GAME_FPS_PROFILES, GAME_OPTIONS  # noqa: E402
from pcbuilder.catalogs.part_catalog import CATALOGS  # noqa: E402

TRAINING_PATH = ROOT / 'data/frame_rate_training.json.gz'
MODEL_PATH = ROOT / 'data/frame_rate_model.json'
RESOLUTIONS, PRESETS = ('1080', '1440', '2160'), ('low', 'medium', 'high', 'ultra')
CARDS = {part['id']: part for part in CATALOGS['gpu']}
PROCESSORS = [part['id'] for part in CATALOGS['cpu']]
CHIPS = {chip_of(processor) for processor in PROCESSORS}
GAMES = [game['id'] for game in GAME_OPTIONS]
EXPONENT = 6.0          # How sharply the slower of the two parts limits the frame rate.
NOISE = .03             # The usual difference between two measurements of the same system.
WORKERS = 4

# ---------------------------------------------------------------- data


def load_training():
    """Return the measurements and everything else that is stored with them."""
    data = json.loads(gzip.decompress(TRAINING_PATH.read_bytes()))
    names = data['names']
    rows = [{field: names[field][value] if field in names else value for field, value in zip(data['fields'], row)}
            for row in data['rows']]
    for row in rows:
        row['cpu'] = chip_of(row['cpu'])
    return rows, data


def fold_of(key, count=5):
    return int(hashlib.md5(repr(key).encode()).hexdigest(), 16) % count


GROUPS = {  # What is hidden together: a condition, a part that a game was never tested with, a game, a processor or a site.
    'condition': lambda row: (row['game'], row['gpu'], row['cpu'], row['resolution'], row['preset']),
    'card': lambda row: (row['game'], row['gpu']),
    'processor': lambda row: (row['game'], row['cpu']),
    'game': lambda row: row['game'],
    'new processor': lambda row: row['cpu'],
    'source': lambda row: (row['game'], row['site']),  # What one site found in a game that others measured too.
}

# ---------------------------------------------------------------- effects

_GENERATION = re.compile(r'gpu_(rtx|gtx|gt|rx|arc)_?([a-z]?\d{1,2})')


def generation(card):
    found = _GENERATION.match(card)
    return ''.join(found.groups()) if found else 'other'


def usual_speed(processor):
    """Return the memory speed that a processor is usually tested with."""
    old = re.match(r'cpu_(r\d_[1-5]\d{3}|i\d_(1[01]|[6-9])\d{3})', processor)
    return 3200 if old else 6000


def card_effects(row, memory):
    game, card, resolution, preset = row['game'], row['gpu'], row['resolution'], row['preset']
    pixels, family = math.log2(int(resolution) / 1440), generation(card)
    effects = [
        ('card_level', '', 1.0), ('card_resolution', '', pixels), ('card_resolution_curve', '', pixels * pixels),
        ('card_preset', preset, 1.0), ('card_preset_resolution', preset, pixels),
        ('card', card, 1.0), ('card_own_resolution', card, pixels),
        ('game_card', game, 1.0), ('game_card_resolution', game, pixels), ('game_card_preset', f'{game}|{preset}', 1.0),
        ('game_vendor', f"{game}|{family.rstrip('0123456789')}", 1.0), ('game_generation', f'{game}|{family}', 1.0),
        ('game_and_card', f'{game}|{card}', 1.0)]
    size = memory.get(card, 8)
    if size <= 12:  # A game that needs more memory than the card has loses far more than the chip explains.
        kind, weight = '8' if size <= 8 else '12', 1.0 if size >= 7 else 1.5 if size >= 5 else 2.0
        effects += [('memory', f'{kind}|{resolution}|{preset}', weight), ('game_memory', f'{game}|{kind}', weight),
                    ('game_memory_at', f'{game}|{kind}|{resolution}', weight)]
        if preset == 'ultra':
            effects.append(('game_memory_ultra', f'{game}|{kind}', weight))
    return effects


def chip_effects(processor):
    """Return what makes a processor fast in all games: architecture, clock, cores, cache, and what they do not explain."""
    if processor not in FACTS:
        return [('processor', processor, 1.0)]
    family, boost, _, _, cache = FACTS[processor]
    return [('processor', processor, 1.0), ('processor_family', family, 1.0), ('processor_clock', '', math.log2(boost / 5)),
            ('processor_cores', '', core_measure(processor)),
            ('processor_cache', '', 0.0 if 'x3d' in family else math.log2(min(cache, 36) / 32))]


def processor_effects(row):
    game, processor, preset = row['game'], row['cpu'], row['preset']
    large = 'x3d' in processor
    speed = math.log2((row.get('speed') or usual_speed(processor)) / 6000)
    effects = [
        ('processor_level', '', 1.0), ('processor_resolution', '', math.log2(int(row['resolution']) / 1440)),
        ('processor_preset', preset, 1.0), *chip_effects(processor), ('processor_memory', 'x3d' if large else '', speed),
        ('game_processor', game, 1.0), ('game_processor_preset', f'{game}|{preset}', 1.0),
        ('game_large_cache', game, 1.0 if large else 0.0), ('game_and_processor', f'{game}|{processor}', 1.0)]
    if processor in FACTS:
        effects += [('game_family', f'{game}|{FACTS[processor][0]}', 1.0), ('game_cores', game, core_measure(processor))]
    return effects


def scene_effects(row):
    """Return what the scene of a review changes: the frame rate of all systems, and that of the processor alone."""
    site_and_game = f"{row['site']}|{row['game']}"
    return ([('test', f"{row['test']}|{row['game']}", row['spread'] / .08), ('site_game', site_and_game, 1.0), ('site', row['site'], 1.0)],
            [('site_processor', site_and_game, 1.0)])


def _profile_level(field):
    level = {game: math.log(profile[field]['1440']) for game, profile in GAME_FPS_PROFILES.items()}
    middle = sum(level.values()) / len(level)
    return lambda game: level[game] - middle if game in level else 0.0


def _reference_preset(free):
    return lambda preset: 1e-3 if preset == 'high' else free


# The expected value and the spread of every effect before any measurement is seen.
PRIORS = {
    'card_level': (math.log(90), .5), 'card_resolution': (-.95, .3), 'card_resolution_curve': (0.0, .2),
    'card_preset': ({'low': .30, 'medium': .15, 'high': 0.0, 'ultra': -.15}.get, _reference_preset(.1)),
    'card_preset_resolution': (0.0, .05),
    'card': (lambda card: math.log(CARDS[card]['perf_1440'] / 66) if card in CARDS else -.6,
             lambda card: .3 if card in CARDS else .8),
    'card_own_resolution': (0.0, .12), 'game_card': (_profile_level('scale'), .36), 'game_card_resolution': (0.0, .12),
    'game_card_preset': (0.0, .10), 'game_vendor': (0.0, .06), 'game_generation': (0.0, .05), 'game_and_card': (0.0, .04),
    'memory': (0.0, .03), 'game_memory': (0.0, .08), 'game_memory_at': (0.0, .10), 'game_memory_ultra': (0.0, .08),
    'processor_level': (math.log(220), .5), 'processor_resolution': (0.0, .03),
    'processor_preset': ({'low': .12, 'medium': .05, 'high': 0.0, 'ultra': -.04}.get, _reference_preset(.05)),
    'processor': (lambda cpu: 0.0 if cpu in FACTS else -.45, lambda cpu: .06 if cpu in FACTS else .25),
    'processor_family': (FAMILY_LEVELS.get, .10), 'processor_clock': (.55, .2), 'processor_cores': (.12, .1),
    'processor_cache': (.08, .05), 'game_family': (0.0, .04), 'game_cores': (0.0, .06),
    'processor_memory': (lambda large: .08 if large else .14, .04),
    'game_processor': (_profile_level('cpu_cap'), .36), 'game_processor_preset': (0.0, .05),
    'game_large_cache': (0.0, .06), 'game_and_processor': (0.0, .03),
    # Every review plays another scene, and some sites prefer demanding ones.
    'test': (0.0, .08), 'site_game': (0.0, .15), 'site': (0.0, .10), 'site_processor': (0.0, .20),
}


def prior(table, key):
    mean, spread = PRIORS[table]
    return (mean(key) if callable(mean) else mean), (spread(key) if callable(spread) else spread)


def smooth_minimum(card, processor):
    lead = np.clip(EXPONENT * (processor - card), -60, 60)
    return card - np.logaddexp(0, -lead) / EXPONENT, 1 / (1 + np.exp(-lead))


class Effects:
    """The effects of parts, games and scenes, estimated by penalized likelihood."""

    def __init__(self, rows, memory):
        self.memory, self.index = memory, {}
        of_all, of_processor = zip(*map(scene_effects, rows))
        sides = [self._matrix(lists, grow=True) for lists in (
            [card_effects(row, memory) for row in rows],
            [processor_effects(row) + scene for row, scene in zip(rows, of_processor)], of_all)]
        size = len(self.index)
        sides = [sparse.csr_matrix((side.data, side.indices, side.indptr), shape=(len(rows), size)) for side in sides]
        turned = [side.T.tocsr() for side in sides]
        mean, spread = np.array([prior(*key) for key in self.index]).T
        observed = np.log([row['fps'] for row in rows])

        def objective(steps):
            values = mean + steps * spread
            card, processor, offset = (side @ values for side in sides)
            predicted, card_share = smooth_minimum(card, processor)
            error = (predicted + offset - observed) / NOISE
            tail = 1 + error ** 2 / 5  # Student's t: a few mistaken measurements must not bend the rest.
            slope = 6 / 5 * error / NOISE / tail
            gradient = turned[0] @ (slope * card_share) + turned[1] @ (slope * (1 - card_share)) + turned[2] @ slope
            return 3 * np.log(tail).sum() + .5 * (steps ** 2).sum(), gradient * spread + steps

        found = minimize(objective, np.zeros(size), jac=True, method='L-BFGS-B',
                         options={'maxiter': 1500, 'maxfun': 3000, 'ftol': 1e-9, 'gtol': 1e-5, 'maxcor': 30})
        self.values = mean + found.x * spread

    def _matrix(self, lists, grow):
        rows, columns, weights = [], [], []
        for number, effects in enumerate(lists):
            for table, key, weight in effects:
                if not weight:
                    continue
                if (table, key) not in self.index:
                    if not grow:
                        continue
                    self.index[table, key] = len(self.index)
                rows.append(number)
                columns.append(self.index[table, key])
                weights.append(weight)
        return sparse.csr_matrix((weights, (rows, columns)), shape=(len(lists), len(self.index)))

    def offsets(self, rows):
        """Return how far the scenes of these measurements are from the usual one."""
        of_all, of_processor = (self._matrix(lists, grow=False) @ self.values for lists in zip(*map(scene_effects, rows)))
        _, card_share = smooth_minimum(*self.limits(rows))
        return of_all + (1 - card_share) * of_processor

    def value(self, table, key):
        position = self.index.get((table, key))
        return prior(table, key)[0] if position is None else self.values[position]

    def limits(self, rows):
        sides = []
        for effects in (lambda row: card_effects(row, self.memory), processor_effects):
            sides.append(np.array([sum(weight * self.value(table, key) for table, key, weight in effects(row) if weight)
                                   for row in rows]))
        return sides

# ---------------------------------------------------------------- networks


def network_limits(rows, wanted, effects, seeds=3, epochs=40):
    """Return the limits by small networks that learned the same measurements, averaged over random starts.

    They see the scene of a review through the effects: its offset is removed first.
    """
    import torch
    from torch import nn

    torch.set_num_threads(1)
    tables = {field: {key: i for i, key in enumerate(sorted({row[field] for row in rows}))} for field in ('game', 'gpu', 'cpu')}

    def codes(some):
        return [torch.tensor([table.get(row[field], len(table)) for row in some]) for field, table in tables.items()]

    def features(some):
        result = []
        for row in some:
            strength = sum(weight * effects.value(table, key) for table, key, weight in chip_effects(row['cpu']))
            pixels = math.log2(int(row['resolution']) / 1440)
            result.append([
                pixels, pixels * pixels, *(float(row['preset'] == preset) for preset in PRESETS),
                effects.value('card', row['gpu']), strength,
                math.log2(min(effects.memory.get(row['gpu'], 8), 24) / 12),
                effects.value('game_card', row['game']), effects.value('game_processor', row['game']),
                math.log2((row.get('speed') or usual_speed(row['cpu'])) / 6000)])
        return torch.tensor(result, dtype=torch.float32)

    card_features, processor_features = [0, 1, 2, 3, 4, 5, 6, 8, 9], [0, 1, 2, 3, 4, 5, 7, 10, 11]
    width, hidden, batch = 16, 64, 512

    class Limits(nn.Module):
        def __init__(self):
            super().__init__()
            self.tables = nn.ModuleList([nn.Embedding(len(tables[field]) + 1, width) for field in ('game', 'gpu', 'game', 'cpu')])
            for table in self.tables:
                nn.init.normal_(table.weight, 0, .1)
            self.card, self.processor = (nn.Sequential(
                nn.Linear(2 * width + 9, hidden), nn.SiLU(), nn.Linear(hidden, hidden), nn.SiLU(), nn.Linear(hidden, 1)) for _ in range(2))
            self.level = nn.Parameter(torch.tensor([4.5, 5.3]))

        def forward(self, game, gpu, cpu, given):
            card = self.card(torch.cat([self.tables[0](game), self.tables[1](gpu), given[:, card_features]], 1))[:, 0]
            processor = self.processor(torch.cat([self.tables[2](game), self.tables[3](cpu), given[:, processor_features]], 1))[:, 0]
            return self.level[0] + card, self.level[1] + processor

    known, given = codes(rows), features(rows)
    target = torch.tensor(np.log([row['fps'] for row in rows]) - effects.offsets(rows), dtype=torch.float32)
    asked, asked_features, results = codes(wanted), features(wanted), []
    for seed in range(seeds):
        torch.manual_seed(seed)
        network = Limits()
        embeddings = list(network.tables.parameters())
        others = [value for name, value in network.named_parameters() if not name.startswith('tables')]
        optimizer = torch.optim.AdamW([{'params': others, 'weight_decay': 1e-3}, {'params': embeddings, 'weight_decay': .03}], lr=4e-3)
        schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 4e-3, total_steps=epochs * ((len(rows) + batch - 1) // batch))
        for _ in range(epochs):
            for chosen in torch.randperm(len(rows)).split(batch):
                # Now and then hide which game or part it is, so that unknown ones get a sensible answer.
                identifiers = [torch.where(torch.rand(len(chosen)) < .02, torch.full_like(code[chosen], len(table)), code[chosen])
                               for code, table in zip(known, tables.values())]
                card, processor = network(*identifiers, given[chosen])
                predicted = card - nn.functional.softplus(-EXPONENT * (processor - card)) / EXPONENT
                loss = nn.functional.smooth_l1_loss(predicted, target[chosen], beta=.05)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                schedule.step()
        with torch.no_grad():
            results.append([side.numpy() for side in network(*asked, asked_features)])
    return np.mean(results, 0)

# ---------------------------------------------------------------- 1% lows


LOW_SPREAD = {'level': 1.0, 'slope': .3, 'game': .15, 'setting': .05, 'preset': .05, 'cpu': .03, 'both': .05,
              'game_slope': .08, 'memory': .1}


def low_effects(row, processor_share, memory):
    small = float(memory.get(row['gpu'], 8) <= 8)
    return (('level', '', 1.0), ('slope', '', processor_share), ('game', row['game'], 1.0),
            ('setting', row['preset'], 1.0), ('preset', (row['game'], row['preset']), 1.0), ('cpu', row['cpu'], 1.0),
            ('both', (row['game'], row['cpu']), 1.0), ('game_slope', row['game'], processor_share),
            ('memory', row['resolution'], small))


def learn_lows(rows, shares, memory):
    """Fit log(1% low / average): mostly a property of the game, lower where the processor is the limit.

    An effect per review site made hidden measurements worse: many games were measured by one site only, whose
    effect then hides how steady the game itself is.
    """
    index, lines, columns, weights = {}, [], [], []
    for number, (row, share) in enumerate(zip(rows, shares)):
        for table, key, weight in low_effects(row, share, memory):
            if weight:
                lines.append(number)
                columns.append(index.setdefault((table, key), len(index)))
                weights.append(weight * LOW_SPREAD[table])
    matrix = sparse.csr_matrix((weights, (lines, columns)), shape=(len(rows), len(index)))
    observed = np.log([row['low'] / row['fps'] for row in rows])
    trust, steps = np.ones(len(rows)), None
    for _ in range(6):  # Repeated least squares that trust far-off lows less.
        weighted = sparse.diags(trust) @ matrix
        steps = sparse.linalg.spsolve((matrix.T @ weighted + sparse.eye(len(index)) * .08 ** 2).tocsc(), matrix.T @ (trust * observed))
        trust = 1 / (1 + ((observed - matrix @ steps) / .08) ** 2 / 5)

    return lambda table, key: steps[index[table, key]] * LOW_SPREAD[table] if (table, key) in index else 0.0


def evaluate_lows(rows, shares, memory, folds=5):
    """Return the usual error of the ratio for hidden conditions and hidden games, as the standard deviation of a logarithm."""
    summary = {}
    for kind in ('condition', 'game'):
        group, errors = GROUPS[kind], []
        for fold in range(folds):
            hidden = [fold_of(group(row)) == fold for row in rows]
            known = [i for i, hide in enumerate(hidden) if not hide]
            low = learn_lows([rows[i] for i in known], shares[known], memory)
            for row, share, hide in zip(rows, shares, hidden):
                if hide and row['resolution'] in RESOLUTIONS:
                    ratio = sum(weight * low(table, key) for table, key, weight in low_effects(row, share, memory))
                    errors.append(min(0.0, ratio) - math.log(row['low'] / row['fps']))
        size = np.abs(errors)
        summary[kind] = round(float(np.quantile(size, .9) / 1.645), 4)
        print(f'1% lows, hidden {kind:<10} {len(size):>5} measurements: average error {np.mean(size):.1%}, '
              f'median {np.median(size):.1%}, bias {np.mean(errors):+.1%}')
    return summary

# ---------------------------------------------------------------- training, evaluation and export


def predict_limits(rows, wanted, memory, **options):
    effects = Effects(rows, memory)
    limits = (np.array(effects.limits(wanted)) + network_limits(rows, wanted, effects, **options)) / 2
    scene = displayed_scenes(rows, effects)
    return effects, limits + np.array([scene.get(row['game'], 0.0) for row in wanted])


def displayed_scenes(rows, effects):
    """Return how far the scenes of the reviews that the server shows are from the usual one, where they are the majority.

    The server shows their results unchanged, beside predictions for other parts. In other games the middle of all
    scenes predicts hidden measurements better, even than the scene that most measurements were made in.
    """
    offsets, count = collections.defaultdict(list), collections.Counter(row['game'] for row in rows)
    for row, offset in zip(rows, effects.offsets(rows)):
        if row['site'] == 'project':
            offsets[row['game']].append(offset)
    return {game: float(np.mean(values)) for game, values in offsets.items() if len(values) > count[game] / 2}


def tested(row):
    return (row['game'] in GAME_FPS_PROFILES and row['gpu'] in CARDS and row['cpu'] in CHIPS and row['resolution'] in RESOLUTIONS)


def hidden_errors(job):
    kind, fold, memory, rows = job
    group = GROUPS[kind]
    test = [row for row in rows if tested(row) and fold_of(group(row)) == fold]
    hidden = {group(row) for row in test}
    known = [row for row in rows if group(row) not in hidden]
    if kind == 'source':
        games = {row['game'] for row in known}
        test = [row for row in test if row['game'] in games and row['site'] != 'reference']
    _, limits = predict_limits(known, test, memory, seeds=1)
    return kind, [(row['game'], float(value - math.log(row['fps']))) for row, value in zip(test, smooth_minimum(*limits)[0])]


def evaluate(rows, memory, folds):
    """Return the usual error for each kind of hidden measurement, as the standard deviation of a logarithm."""
    errors = collections.defaultdict(list)
    with ProcessPoolExecutor(WORKERS) as pool:
        for kind, found in pool.map(hidden_errors, [(kind, fold, memory, rows) for fold in range(folds) for kind in GROUPS]):
            errors[kind] += found
    summary = {}
    for kind, found in errors.items():
        by_game = collections.defaultdict(list)
        for game, error in found:
            by_game[game].append(abs(math.exp(error) - 1))
        every = [error for values in by_game.values() for error in values]
        summary[kind] = float(np.quantile([abs(error) for _, error in found], .9) / 1.645)
        print(f'hidden {kind:<13} {len(every):>5} measurements of {len(by_game)} games: average error '
              f'{np.mean([np.mean(values) for values in by_game.values()]):.1%} per game, {np.mean(every):.1%} per measurement, '
              f'median {np.median(every):.1%}')
    return summary


def ordered(limits):
    """Never let a higher resolution or a better preset be faster, which noise in few measurements could suggest."""
    return np.minimum.accumulate(np.minimum.accumulate(limits, axis=-2), axis=-1)


def export(rows, memory, sources, errors):
    cards, processors = list(CARDS), list(PROCESSORS)
    chips = [chip_of(processor) for processor in processors]
    conditions = [(resolution, preset) for resolution in RESOLUTIONS for preset in PRESETS]
    wanted = [{'game': game, 'gpu': card, 'cpu': chips[0], 'resolution': resolution, 'preset': preset}
              for game in GAMES for card in cards for resolution, preset in conditions]
    split = len(wanted)
    wanted += [{'game': game, 'gpu': cards[0], 'cpu': chip, 'resolution': resolution, 'preset': preset}
               for game in GAMES for chip in chips for resolution, preset in conditions]
    effects, (card_limits, processor_limits) = predict_limits(rows, wanted, memory)
    shape = (len(RESOLUTIONS), len(PRESETS))
    card_limits = ordered(card_limits[:split].reshape(len(GAMES), len(cards), *shape))
    processor_limits = ordered(processor_limits[split:].reshape(len(GAMES), len(processors), *shape))
    with_lows = [row for row in rows if row['low']]
    shares = 1 - smooth_minimum(*effects.limits(with_lows))[1]
    low_errors = evaluate_lows(with_lows, shares, memory)
    low, low_count = learn_lows(with_lows, shares, memory), collections.Counter(row['game'] for row in with_lows)
    count = collections.Counter(row['game'] for row in rows)
    seen = {(row['game'], row[side]) for row in rows for side in ('gpu', 'cpu')}

    def thousandths(values):
        return [int(round(1000 * float(value))) for value in values]

    def low_entry(game):
        return {
            'preset': thousandths(low('level', '') + low('game', game) + low('setting', preset) + low('preset', (game, preset))
                                  for preset in PRESETS),
            'processor': thousandths(low('cpu', chip) + low('both', (game, chip)) for chip in chips),
            'processor_share': thousandths([low('slope', '') + low('game_slope', game)])[0]}

    games = {}
    for number, game in enumerate(GAMES):
        games[game] = {
            'measurements': count[game], 'sources': sources.get(game, []),
            'cards_measured': [i for i, card in enumerate(cards) if (game, card) in seen],
            'processors_measured': [i for i, chip in enumerate(chips) if (game, chip) in seen],
            'card': [thousandths(values.ravel()) for values in card_limits[number]],
            'processor': [thousandths(values.ravel()) for values in processor_limits[number]],
            'low_measurements': low_count[game], 'low': low_entry(game) if low_count[game] else None}
    model = {
        'schema_version': 1, 'training_sha256': hashlib.sha256(TRAINING_PATH.read_bytes()).hexdigest(),
        'measurements': len(rows), 'cards': cards, 'processors': processors, 'resolutions': RESOLUTIONS, 'presets': PRESETS,
        'exponent': EXPONENT, 'errors': {kind: round(value, 4) for kind, value in errors.items()}, 'low_errors': low_errors,
        'usual_low': low_entry(''), 'low_measurements': len(with_lows), 'low_games': len(low_count),  # For games without lows of their own.
        'small_card_low': {resolution: thousandths([low('memory', resolution)])[0] for resolution in RESOLUTIONS},
        'card_memory': [memory[card] for card in cards],
        'memory': {'usual_speed': [usual_speed(chip) for chip in chips],
                   'effect': round(max(0.0, float(effects.value('processor_memory', ''))), 4),
                   'large_cache_effect': round(max(0.0, float(effects.value('processor_memory', 'x3d'))), 4)},
        'games': games}
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'{MODEL_PATH.name}: {MODEL_PATH.stat().st_size / 1e6:.1f} MB, {sum(count[game] > 0 for game in GAMES)} of {len(GAMES)} games measured')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--evaluate', action='store_true', help='only report the error on hidden measurements')
    parser.add_argument('--folds', type=int, default=1, help='how many of the five parts to hide in turn (default 1)')
    options = parser.parse_args()
    rows, data = load_training()
    memory = data['card_memory']
    errors = evaluate(rows, memory, options.folds)
    if not options.evaluate:
        export(rows, memory, data['game_sources'], errors)


if __name__ == '__main__':
    main()
