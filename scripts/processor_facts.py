"""What the makers say about processors, for the training of the frame rate model.

The model starts from the architecture, clock, cores and cache of a processor and learns
how far its measurements are from that. So a processor that was never measured gets an
estimate too: a Ryzen 7 7700X just above the 7700 and well below the 7800X3D.
"""
from __future__ import annotations

import math

# The level of each architecture at 5 GHz with 8 cores and 32 MB, as a logarithm relative to a Ryzen 7 9800X3D.
# These are only the expectations before any measurement is seen.
FAMILY_LEVELS = {
    'zen': -0.95, 'zen2': -0.72, 'zen3': -0.48, 'zen3x3d': -0.2, 'zen4': -0.38, 'zen4x3d': -0.12, 'zen5': -0.32,
    'zen5x3d': -0.02, 'skylake': -0.62, 'rocket': -0.52, 'alder': -0.42, 'raptor': -0.36, 'arrow': -0.4,
}

# id: boost clock in GHz, performance cores, efficiency cores and level 3 cache in MB. A chip of two parts, only one
# of which has the 3D cache, is listed with the clock of that part and at most the cache a game can use.
_CHIPS = {
    'zen': (  # Ryzen 1000 and 2000
        'r3_1200 3.4/4/0/8 r3_1300x 3.7/4/0/8 r5_1400 3.4/4/0/8 r5_1600 3.6/6/0/16 r5_1600x 4/6/0/16 r7_1700 3.7/8/0/16 '
        'r7_1700x 3.8/8/0/16 r7_1800x 4/8/0/16 r3_2200g 3.7/4/0/4 r5_2400g 3.9/4/0/4 r5_2600 3.9/6/0/16 r5_2600x 4.2/6/0/16 '
        'r7_2700 4.1/8/0/16 r7_2700x 4.3/8/0/16'),
    'zen2': (  # Ryzen 3000 and 4000
        'r3_3100 3.9/4/0/16 r3_3300x 4.3/4/0/16 r5_3600 4.2/6/0/32 r5_3600xt 4.5/6/0/32 r7_3700x 4.4/8/0/32 r7_3800x 4.5/8/0/32 '
        'r7_3800xt 4.7/8/0/32 r9_3900x 4.6/12/0/64 r9_3900xt 4.7/12/0/64 r9_3950x 4.7/16/0/64 r5_4500 4.1/6/0/8'),
    'zen3': (  # Ryzen 5000
        'r5_5500 4.2/6/0/16 r5_5600 4.4/6/0/32 r5_5600x 4.6/6/0/32 r5_5600xt 4.7/6/0/32 r5_5600g 4.4/6/0/16 r5_5600gt 4.6/6/0/16 '
        'r5_5500gt 4.4/6/0/16 r7_5700 4.6/8/0/16 r5_5600t 4.5/6/0/32 r5_5700x 4.6/8/0/32 r7_5700x 4.6/8/0/32 r7_5700g 4.6/8/0/16 '
        'r7_5800 4.6/8/0/32 r7_5800x 4.7/8/0/32 r7_5800xt 4.8/8/0/32 r9_5900x 4.8/12/0/64 r9_5900xt 4.8/16/0/64 r9_5950x 4.9/16/0/64'),
    'zen3x3d': (  # Ryzen 5000 with 3D cache
        'r5_5500x3d 4/6/0/96 r5_5600x3d 4.4/6/0/96 r7_5700x3d 4.1/8/0/96 r7_5800x3d 4.5/8/0/96'),
    'zen4': (  # Ryzen 7000 and 8000
        'r5_7400 4.3/6/0/32 r5_7400f 4.7/6/0/32 r5_7500f 5/6/0/32 r5_7600 5.1/6/0/32 r5_7600x 5.3/6/0/32 r7_7700 5.3/8/0/32 '
        'r7_7700x 5.4/8/0/32 r9_7900 5.4/12/0/64 r9_7900x 5.6/12/0/64 r9_7950x 5.7/16/0/64 r5_8400f 4.7/6/0/16 r5_8500g 5/6/0/16 '
        'r5_8600g 5/6/0/16 r7_8700g 5.1/8/0/16 r7_8700f 5/8/0/16'),
    'zen4x3d': (  # Ryzen 7000 with 3D cache
        'r5_7500x3d 4.5/6/0/96 r5_7600x3d 4.7/6/0/96 r7_7700x3d 4.5/8/0/96 r7_7800x3d 5/8/0/96 r9_7900x3d 5.2/12/0/96 '
        'r9_7950x3d 5.2/16/0/96'),
    'zen5': (  # Ryzen 9000
        'r5_9500f 5/6/0/32 r5_9600 5.2/6/0/32 r5_9600x 5.4/6/0/32 r7_9700f 5.5/8/0/32 r7_9700x 5.5/8/0/32 r9_9900x 5.6/12/0/64 '
        'r9_9950x 5.7/16/0/64'),
    'zen5x3d': (  # Ryzen 9000 with 3D cache
        'r7_9800x3d 5.2/8/0/96 r7_9850x3d 5.6/8/0/96 r9_9900x3d 5.5/12/0/96 r9_9950x3d 5.5/16/0/96 r9_9950x3d2 5.6/16/0/96'),
    'skylake': (  # Core 7th to 10th generation
        'i5_7600k 4.2/4/0/6 i7_7700k 4.5/4/0/8 i3_8100 3.6/4/0/6 i5_8400 4/6/0/9 i5_8500 4.1/6/0/9 i5_8600k 4.3/6/0/9 '
        'i7_8700 4.6/6/0/12 i7_8700k 4.7/6/0/12 i7_8086k 5/6/0/12 i3_9100f 4.2/4/0/6 i5_9400f 4.1/6/0/9 i5_9600k 4.6/6/0/9 '
        'i7_9700k 4.9/8/0/12 i9_9900k 5/8/0/16 i3_10100 4.3/4/0/6 i3_10105 4.4/4/0/6 i5_10400 4.3/6/0/12 i5_10600k 4.8/6/0/12 '
        'i7_10700 4.8/8/0/16 i7_10700k 5.1/8/0/16 i9_10900k 5.3/10/0/20'),
    'rocket': (  # Core 11th generation
        'i5_11400 4.4/6/0/12 i5_11600k 4.9/6/0/12 i7_11700k 5/8/0/16 i9_11900k 5.3/8/0/16'),
    'alder': (  # Core 12th generation, and the later chips made from it
        'i3_12100 4.3/4/0/12 i5_12400f 4.4/6/0/18 i5_12500 4.6/6/0/18 i5_12600k 4.9/6/4/20 i7_12700 4.9/8/4/25 i7_12700kf 5/8/4/25 '
        'i9_12900 5.1/8/8/30 i9_12900k 5.2/8/8/30 i9_12900ks 5.5/8/8/30 i5_12600 4.8/6/0/18 i3_13100f 4.5/4/0/12 i3_14100 4.7/4/0/12 '
        'i5_13400f 4.6/6/4/20 i5_14400f 4.7/6/4/20 i5_13500 4.8/6/8/24 i5_14500 5/6/8/24 i3_1315u 4.5/2/4/10 i5_1335u 4.6/2/8/12 '
        'i7_1365u 5.2/2/8/12'),
    'raptor': (  # Core 13th and 14th generation
        'i5_13600k 5.1/6/8/24 i5_13600kf 5.1/6/8/24 i5_14600kf 5.3/6/8/24 i7_13700 5.2/8/8/30 i7_13700k 5.4/8/8/30 '
        'i7_14700 5.4/8/12/33 i7_14700k 5.6/8/12/33 i9_13900 5.6/8/16/36 i9_13900k 5.8/8/16/36 i9_13900ks 6/8/16/36 '
        'i9_14900 5.8/8/16/36 i9_14900k 6/8/16/36 i9_14900ks 6.2/8/16/36'),
    'arrow': (  # Core Ultra 200
        'ultra3_205 4.9/4/4/15 ultra5_225 4.9/6/4/20 ultra5_235 5/6/8/24 i5_ultra_245k 5.2/6/8/24 ultra5_250kplus 5.3/6/12/30 '
        'ultra5_245 5.1/6/8/24 ultra7_265 5.3/8/12/30 ultra9_285 5.6/8/16/36 ultra_265k 5.5/8/12/30 ultra7_270kplus 5.5/8/16/36 '
        'ultra9_285k 5.7/8/16/36'),
}
FACTS = {}
for _family, _chips in _CHIPS.items():
    _words = _chips.split()
    for _chip, _facts in zip(_words[::2], _words[1::2]):
        _boost, *_rest = _facts.split('/')
        FACTS['cpu_' + _chip] = (_family, float(_boost), *map(int, _rest))

# The variants with and without graphics are the same chip at the same clock: what is measured with one counts for both.
_SAME_CHIP = (
    'i5_13600kf:i5_13600k i5_14600k:i5_14600kf i3_12100f:i3_12100 i5_12400:i5_12400f i5_12600kf:i5_12600k i7_12700f:i7_12700 '
    'i7_12700k:i7_12700kf i9_12900kf:i9_12900k i3_13100:i3_13100f i5_13400:i5_13400f i7_13700f:i7_13700 i7_13700kf:i7_13700k '
    'i9_13900f:i9_13900 i9_13900kf:i9_13900k i3_14100f:i3_14100 i5_14400:i5_14400f i7_14700f:i7_14700 i7_14700kf:i7_14700k '
    'i9_14900f:i9_14900 i9_14900kf:i9_14900k ultra5_225f:ultra5_225 ultra5_245kf:i5_ultra_245k ultra5_250kfplus:ultra5_250kplus '
    'ultra7_265f:ultra7_265 ultra7_265kf:ultra_265k')
SAME_CHIP = {f'cpu_{variant}': f'cpu_{chip}' for variant, chip in (pair.split(':') for pair in _SAME_CHIP.split())}


def chip_of(processor):
    """Return the processor that is measured for this one: itself, or the variant with the same chip."""
    return SAME_CHIP.get(processor, processor)


def core_measure(processor):
    """Return the cores that a game can use, as a logarithm: more than twelve do not help."""
    _, _, cores, small, _ = FACTS[processor]
    return math.log2(min(cores + .3 * small, 12) / 8)
