"""Learn what upscaling and frame generation change, from systems measured with and without them.

    python scripts/train_rendering_model.py              train and write data/rendering_model.json
    python scripts/train_rendering_model.py --evaluate   only report the error on hidden measurements

It needs numpy, scipy and torch. The server does not: it only reads the result.

Upscaling makes the frames of the graphics card cheaper, but not those of the
processor. So the learned gain raises only the limit of the card. Generating
frames costs the card time for every rendered frame, and shows a multiple of
them. Both quantities are learned twice, by effects that priors hold back and
by small neural networks, and averaged.
"""
from __future__ import annotations

import argparse
import collections
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
import operator

from train_frame_rate_model import (CARDS, EXPONENT, GAMES, RESOLUTIONS, ROOT, TRAINING_PATH, Effects, chip_of, fold_of,
                                    generation, load_training)
import numpy as np
import torch
from torch import nn
from torch.nn import functional

MODEL_PATH = ROOT / 'data/rendering_model.json'
TECHNOLOGIES = {'DLSS': 'gpu_rtx', 'FSR': 'gpu_rx'}  # The cards that the server offers each for.
SCALES = {'Quality': 1.5, 'Balanced': 1.7, 'Performance': 2.0}
NOISE = .05
FOLDS = 5
torch.set_num_threads(1)
torch.set_default_dtype(torch.float64)


def tensor(values):
    return torch.tensor(np.array(values, dtype=float))


def pixels(row):
    return math.log2(int(row['res']) / 1440)


def smooth_minimum(card, processor):
    return card - functional.softplus(-EXPONENT * (processor - card)) / EXPONENT


def card_limit(rate, processor):
    """Return the limit of the card that explains a frame rate, and a processor limit that allows it."""
    processor = torch.maximum(processor, rate + .03)
    return rate - torch.log(1 - torch.exp(-EXPONENT * (processor - rate))) / EXPONENT, processor

# ---------------------------------------------------------------- data


def load_observations():
    """Return the usable pairs. Each knows the limit of its processor and the strength of its card."""
    rows, data = load_training()
    memory = data['card_memory']
    native = Effects(rows, memory)

    def describe(found):
        described = []
        for row in found:
            row = {'quality': None, 'rt': False, **row}
            build = {'game': row['game'], 'gpu': row['gpu'], 'cpu': chip_of(row['cpu']), 'resolution': row['res'], 'preset': row['preset']}
            row['memory'] = memory.get(row['gpu'], 8)
            # Ray tracing costs the processor time as well.
            row['processor_limit'] = float(native.limits([build])[1][0]) - .1 * row['rt']
            row['strength'] = strength(native, row['gpu'], row['res'])
            described.append(row)
        return described

    upscaling = [row for row in describe(data['rendering']['upscaling']) if row['tech'] in TECHNOLOGIES and plausible_gain(row)]
    generated = [row for row in describe(data['rendering']['frame_generation'])
                 if row['tech'] in TECHNOLOGIES and (row.get('base') or row.get('native')) and plausible_generation(row)]
    return upscaling, generated, native, memory


def strength(native, card, resolution):
    return float(native.value('card', card) + native.value('card_own_resolution', card) * math.log2(int(resolution) / 1440))


def plausible_gain(row):
    """Slower with upscaling, or several times as fast, means another scene or a card out of memory."""
    return -.06 <= math.log(row['fps'] / row['native']) <= (1.0 if row['memory'] > 8 else 1.6)


def plausible_generation(row):
    if row.get('base') and row['fps'] > row['factor'] * row['base']:
        return False  # More frames than the mode can show: another scene.
    return .35 < row['fps'] / (row.get('base') or row['native'] * 1.45) / row['factor'] < 1.35


class Levels:
    """A quantity per observation: a few slopes, and levels for its properties that priors hold back."""

    def __init__(self, rows, properties, slopes, outcome, observed):
        self.properties, self.slopes, self.index = properties, slopes, {}
        lines, columns, spreads = [], [], []
        for number, row in enumerate(rows):
            for key, spread in properties(row).items():
                if key not in self.index:
                    self.index[key] = len(self.index)
                    spreads.append(spread)
                lines.append(number)
                columns.append(self.index[key])
        design = torch.zeros(len(rows), len(self.index))
        design[lines, columns] = 1
        spreads, given = tensor(spreads), tensor([slopes(row)[0] for row in rows])
        mean, spread = (tensor(values) for values in slopes(rows[0])[1:])
        steps = torch.zeros(len(self.index), requires_grad=True)
        slope = mean.clone().requires_grad_(True)
        optimizer = torch.optim.LBFGS([steps, slope], max_iter=300, line_search_fn='strong_wolfe')

        def loss():
            optimizer.zero_grad()
            error = (outcome(given @ slope + design @ (steps * spreads)) - observed) / NOISE
            value = 3 * torch.log(1 + error ** 2 / 5).sum() + .5 * (steps ** 2).sum() + .5 * (((slope - mean) / spread) ** 2).sum()
            value.backward()
            return value

        optimizer.step(loss)
        self.levels, self.slope = (steps * spreads).detach().numpy(), slope.detach().numpy()

    def __call__(self, rows):
        return tensor([float(np.dot(self.slopes(row)[0], self.slope))
                       + sum(self.levels[self.index[key]] for key in self.properties(row) if key in self.index) for row in rows])


def network(rows, wanted, identifiers, features, start, outcome, observed, *, epochs, seeds, hidden, width, batch, decay):
    """Return the same quantity by small networks with embeddings, averaged over random starts."""
    tables = [{key: i + 1 for i, key in enumerate(sorted({identifiers(row)[side] for row in rows}))}
              for side in range(len(identifiers(rows[0])))]

    def codes(some):
        return torch.tensor([[table.get(key, 0) for table, key in zip(tables, identifiers(row))] for row in some])

    known, asked = codes(rows), codes(wanted)
    given, asked_features = tensor([features(row) for row in rows]), tensor([features(row) for row in wanted])
    results = []
    for seed in range(seeds):
        torch.manual_seed(seed)
        embeddings = nn.ModuleList([nn.Embedding(len(table) + 1, width) for table in tables])
        for embedding in embeddings:
            nn.init.normal_(embedding.weight, 0, .05)
        layers = nn.Sequential(nn.Linear(width * len(tables) + given.shape[1], hidden), nn.SiLU(),
                               nn.Linear(hidden, hidden), nn.SiLU(), nn.Linear(hidden, 1))
        optimizer = torch.optim.AdamW([{'params': layers.parameters(), 'weight_decay': decay},
                                       {'params': embeddings.parameters(), 'weight_decay': .3}], lr=5e-3)
        schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 5e-3, total_steps=epochs * ((len(rows) + batch - 1) // batch))

        def forward(code, values):
            return start + layers(torch.cat([table(code[:, i]) for i, table in enumerate(embeddings)] + [values], 1))[:, 0]

        for _ in range(epochs):
            for chosen in torch.randperm(len(rows)).split(batch):
                # Now and then hide which game or card it is, so that unknown ones get a sensible answer.
                code = torch.where(torch.rand(len(chosen), len(tables)) < .1, 0, known[chosen])
                loss = functional.smooth_l1_loss(outcome(forward(code, given[chosen]), chosen), observed[chosen], beta=.05)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                schedule.step()
        with torch.no_grad():
            results.append(forward(asked, asked_features))
    return torch.stack(results).mean(0)

# ---------------------------------------------------------------- upscaling


def gain_properties(row):
    tech, game, resolution = row['tech'], row['game'], row['res']
    memory = '8' if row['memory'] <= 8 else '12' if row['memory'] <= 12 else 'more'
    return {('tech', tech): .1, ('tech at', tech, resolution): .1, ('generation', tech, generation(row['gpu'])): .05,
            ('game', game): .1, ('game with', game, tech): .05, ('game at', game, resolution): .05, ('card', tech, row['gpu']): .02,
            ('rt', row['rt']): .1, ('game rt', game, row['rt']): .05, ('unstated quality', row['quality'] is None): .05,
            ('memory', memory, resolution): .1, ('source', row.get('source')): .03}


def quality_step(row):
    return math.log(SCALES.get(row['quality'], 1.5) / 1.5)


def gain_slopes(row):
    return [1.0, quality_step(row)], [.36, 1.0], [.3, .3]


def gain_features(row):
    memory = math.log2(min(row['memory'], 24) / 12)
    return [pixels(row), quality_step(row), row['strength'], memory, memory * pixels(row), row['tech'] == 'FSR', row['rt']]


def gain_identifiers(row):
    return row['game'], generation(row['gpu']), (row['game'], row['rt']), (row['tech'], row['gpu'])


def upscaled(rows):
    """Return what a gain leads to in the systems of these observations."""
    card, processor = card_limit(torch.log(tensor([row['native'] for row in rows])), tensor([row['processor_limit'] for row in rows]))
    return lambda gain, chosen=slice(None): smooth_minimum(card[chosen] + gain, processor[chosen])


def learn_gain(rows, wanted, seeds=3):
    observed, outcome = torch.log(tensor([row['fps'] for row in rows])), upscaled(rows)
    by_effects = Levels(rows, gain_properties, gain_slopes, outcome, observed)(wanted)
    by_network = network(rows, wanted, gain_identifiers, gain_features, .36, outcome, observed,
                         epochs=200, seeds=seeds, hidden=32, width=6, batch=128, decay=.02)
    return (by_effects + by_network) / 2

# ---------------------------------------------------------------- frame generation


def cost_properties(row):
    kind, game = (row['tech'], row['factor']), row['game']
    return {('kind', kind): .3, ('generation', generation(row['gpu'])): .15, ('game', game): .15, ('game kind', game, kind): .15,
            ('source', row.get('source')): .15, ('card', row['gpu']): .1, ('from native', not row.get('base')): .15,
            # Many games were only tested with ray tracing. The server shows results without it, so what such a game
            # has shown counts for them in part.
            ('rt', bool(row['rt'])): .2, ('game rt', game, bool(row['rt'])): .25, ('unstated quality', row['quality'] is None): .15}


def cost_slopes(row):
    # The logarithm of the seconds per rendered frame: more pixels cost more, a stronger card needs less.
    return [1.0, pixels(row), row['strength']], [math.log(.0025), .7, -.6], [1.0, .4, .4]


def cost_features(row):
    return [pixels(row), row['strength'], row['factor'] == 4, row['tech'] == 'FSR', bool(row.get('base')), bool(row['rt'])]


def cost_identifiers(row):
    game = row['game'], bool(row['rt'])
    return game, (*game, row['tech'], row['factor']), generation(row['gpu']), row.get('source', '')


def generated_frames(rows, gains):
    """Return what a cost leads to, from the measured upscaled frame rate or else from the learned gain."""
    rate = torch.log(tensor([row.get('base') or row['native'] for row in rows]))
    card, processor = card_limit(rate, tensor([row['processor_limit'] for row in rows]))
    card = card + torch.where(tensor([bool(row.get('base')) for row in rows]) > 0, torch.zeros(len(rows)), gains)
    factor = torch.log(tensor([row['factor'] for row in rows]))
    return lambda cost, chosen=slice(None): factor[chosen] + smooth_minimum(
        card[chosen] - torch.log1p(torch.exp(cost + card[chosen])), processor[chosen])


def learn_cost(rows, gains, wanted, seeds=3):
    observed, outcome = torch.log(tensor([row['fps'] for row in rows])), generated_frames(rows, gains)
    by_effects = Levels(rows, cost_properties, cost_slopes, outcome, observed)(wanted)
    by_network = network(rows, wanted, cost_identifiers, cost_features, -6.0, outcome, observed,
                         epochs=250, seeds=seeds, hidden=24, width=4, batch=64, decay=.03)
    return (by_effects + by_network) / 2

# ---------------------------------------------------------------- 1% lows with generated frames


def learn_generated_lows(pairs):
    """Return log(1% low / (rendered rate * sqrt(native 1% low / native average))) for each mode, and its usual error.

    Generated frames fill the gaps between rendered ones, but a late frame of the game stays late. So the lows follow
    the rendered rate, not the displayed one. Of the relations that were tried, this one holds best in hidden games.
    """
    def level(row):
        return math.log(row['low'] / (row['fps'] / row['factor']) / math.sqrt(row['native_low'] / row['native']))

    modes, errors = collections.defaultdict(list), []
    for row in pairs:
        modes[row['tech'], row['factor']].append(row)
    levels = {tech: {} for tech in TECHNOLOGIES}
    for tech, factor in (('DLSS', 4), ('FSR', 2)):
        some = modes[tech, factor]
        levels[tech][str(factor)] = int(round(1000 * float(np.median([level(row) for row in some]))))
        for game in {row['game'] for row in some}:
            others = float(np.median([level(row) for row in some if row['game'] != game]))
            errors += [level(row) - others for row in some if row['game'] == game]
    # DLSS 2x was hardly measured. Two findings frame it: its distance from 4x on the same system, and FSR 2x.
    system = operator.itemgetter('game', 'gpu', 'cpu', 'res', 'rt')
    steps = [level(two) - level(four) for two in modes['DLSS', 2] for four in modes['DLSS', 4] if system(two) == system(four)]
    levels['DLSS']['2'] = int(round((levels['DLSS']['4'] + 1000 * float(np.median(steps)) + levels['FSR']['2']) / 2))
    error = round(float(np.quantile(np.abs(errors), .9) / 1.645), 4)
    print(f'1% lows with generated frames: {len(pairs)} pairs of {len({row["game"] for row in pairs})} games, '
          f'average error in a hidden game {np.mean(np.abs(errors)):.1%}')
    return {'levels': levels, 'error': error, 'measurements': len(pairs)}

# ---------------------------------------------------------------- evaluation and export


GROUPS = {'condition': lambda row: (row['game'], row['gpu'], row['cpu']), 'card': lambda row: row['gpu'], 'game': lambda row: row['game']}


def hidden_errors(job):
    kind, fold, upscaling, generated = job
    group = GROUPS[kind]

    def parts(rows):
        return [row for row in rows if fold_of(group(row)) != fold], [row for row in rows if fold_of(group(row)) == fold]

    known, hidden = parts(upscaling)
    known_generated, hidden_generated = parts(generated)
    gains = learn_gain(known, hidden + known_generated + hidden_generated, seeds=1)
    found = {'upscaling': [(row, float(rate) - math.log(row['fps'])) for row, rate in zip(hidden, upscaled(hidden)(gains[:len(hidden)]))]}
    known_gains, hidden_gains = gains[len(hidden):].split([len(known_generated), len(hidden_generated)])
    found['frame generation'] = []
    if hidden_generated:
        costs = learn_cost(known_generated, known_gains, hidden_generated, seeds=1)
        rates = generated_frames(hidden_generated, hidden_gains)(costs)
        found['frame generation'] = [(row, float(rate) - math.log(row['fps'])) for row, rate in zip(hidden_generated, rates)]
    return kind, found


def evaluate(upscaling, generated):
    """Return the usual error for each kind of hidden measurement, as the standard deviation of a logarithm."""
    errors = {'upscaling': collections.defaultdict(list), 'frame generation': collections.defaultdict(list)}
    with ProcessPoolExecutor(4) as pool:
        for kind, found in pool.map(hidden_errors, [(kind, fold, upscaling, generated) for fold in range(FOLDS) for kind in GROUPS]):
            for feature, some in found.items():
                errors[feature][kind] += some
    summary = {}
    for feature, by_kind in errors.items():
        summary[feature] = {}
        for kind, found in by_kind.items():
            size = [abs(error) for _, error in found]
            summary[feature][kind] = round(float(np.quantile(size, .9) / 1.645), 4)
            print(f'{feature:<16} hidden {kind:<9} {len(found):>5} measurements of {len({row["game"] for row, _ in found}):>2} games: '
                  f'average error {np.mean([abs(math.exp(error) - 1) for _, error in found]):.1%}, median {np.median(size):.1%}, '
                  f'bias {np.mean([error for _, error in found]):+.1%}')
    return summary


def export(upscaling, generated, native, memory, errors, generated_lows):
    """Store the gain and the costs of every card and resolution, for measured games and for any other one."""
    measured = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    pages = collections.defaultdict(collections.Counter)
    for row in upscaling + generated:
        feature = str(row.get('factor') or 'upscaling')
        measured[row['game']][row['tech']][feature] += 1
        for game in (row['game'], ''):  # The general entry shows where it was learned from.
            pages[game, row['tech'], feature][row['url']] += 1
    games = ['', *(game for game in GAMES if game in measured)]
    cards = {tech: [card for card in CARDS if card.startswith(prefix)] for tech, prefix in TECHNOLOGIES.items()}
    # Visitors compare generated frames with the native rate, so the costs are the ones that explain this comparison.
    wanted = [{'game': game, 'tech': tech, 'gpu': card, 'res': resolution, 'quality': 'Quality', 'rt': False, 'base': None,
               'factor': factor, 'memory': memory[card], 'strength': strength(native, card, resolution)}
              for game in games for tech, some in cards.items() for factor in (2, 4) for card in some for resolution in RESOLUTIONS]
    gains = learn_gain(upscaling, wanted + generated)
    costs = learn_cost(generated, gains[len(wanted):], wanted).tolist()
    gains = gains.tolist()
    entries = {game: {tech: {'gain': {}, '2': {}, '4': {}} for tech in cards} for game in games}
    for number, row in enumerate(wanted):
        entry, factor = entries[row['game']][row['tech']], str(row['factor'])
        if row['factor'] == 2:
            entry['gain'].setdefault(row['gpu'], []).append(int(round(1000 * max(0.0, gains[number]))))
            cost = costs[number]
        else:  # Three generated frames cost at least a little more than one.
            two = entry['2'][row['gpu']][len(entry['4'].get(row['gpu'], []))] / 1000
            cost = max(costs[number], two + .05)
        entry[factor].setdefault(row['gpu'], []).append(int(round(1000 * cost)))
    for game in games:
        for tech in cards:
            counts = dict(measured[game][tech]) if game else {}
            entries[game][tech].update(measurements=counts, sources={
                feature: [url for url, _ in pages[game, tech, feature].most_common(2)]
                for feature in ('upscaling', '2', '4') if pages[game, tech, feature]})
    model = {'schema_version': 1, 'training_sha256': hashlib.sha256(TRAINING_PATH.read_bytes()).hexdigest(),
             'measurements': {'upscaling': len(upscaling), 'frame generation': len(generated)},
             'resolutions': RESOLUTIONS, 'exponent': EXPONENT, 'errors': errors, 'generated_lows': generated_lows, 'games': entries}
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'{MODEL_PATH.name}: {MODEL_PATH.stat().st_size / 1e3:.0f} KB, {len(games) - 1} games of the catalogue measured')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--evaluate', action='store_true', help='only report the error on hidden measurements')
    options = parser.parse_args()
    upscaling, generated, native, memory = load_observations()
    generated_lows = learn_generated_lows(load_training()[1]['rendering']['generated_lows'])
    print(f'{len(upscaling)} pairs with upscaling and {len(generated)} observations of frame generation')
    errors = evaluate(upscaling, generated)
    if not options.evaluate:
        export(upscaling, generated, native, memory, errors, generated_lows)


if __name__ == '__main__':
    main()
