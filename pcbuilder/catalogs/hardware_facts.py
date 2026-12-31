"""What the makers publish about desktop processors and chipsets.

A shop's listing rarely says when a part was launched or how much power a
processor may draw, but whether two parts work together depends on both.
Sources: docs/psu-recommendations.md and docs/compatibility.md.
"""
from __future__ import annotations

import re
from typing import Any, Dict, NamedTuple, Optional, Tuple


class Chipset(NamedTuple):
    socket: str
    launched: str                # Year and month: boards made since know the processors that existed by then.
    families: Tuple[str, ...]    # The generations of processors that its boards support.
    memory: Tuple[str, ...]      # Boards exist for each of these.
    entry: bool = False          # Its boards usually have the smallest power stages.


_AM5 = ('7000', '8000', '9000')
_LGA1700 = ('12', '13', '14')
CHIPSETS: Dict[str, Chipset] = {
    # The first AM4 chipsets need a firmware that not every board received for Ryzen 5000.
    'A320': Chipset('AM4', '2017-03', ('1000', '2000', '3000', '4000', '5000'), ('DDR4',), True),
    'B350': Chipset('AM4', '2017-03', ('1000', '2000', '3000', '4000', '5000'), ('DDR4',)),
    'X370': Chipset('AM4', '2017-03', ('1000', '2000', '3000', '4000', '5000'), ('DDR4',)),
    'X470': Chipset('AM4', '2018-04', ('1000', '2000', '3000', '4000', '5000'), ('DDR4',)),
    'B450': Chipset('AM4', '2018-07', ('1000', '2000', '3000', '4000', '5000'), ('DDR4',)),
    'X570': Chipset('AM4', '2019-07', ('2000', '3000', '4000', '5000'), ('DDR4',)),
    'B550': Chipset('AM4', '2020-06', ('3000', '4000', '5000'), ('DDR4',)),
    'A520': Chipset('AM4', '2020-08', ('3000', '4000', '5000'), ('DDR4',), True),
    'X670': Chipset('AM5', '2022-09', _AM5, ('DDR5',)), 'X670E': Chipset('AM5', '2022-09', _AM5, ('DDR5',)),
    'B650': Chipset('AM5', '2022-10', _AM5, ('DDR5',)), 'B650E': Chipset('AM5', '2022-10', _AM5, ('DDR5',)),
    'A620': Chipset('AM5', '2023-03', _AM5, ('DDR5',), True),
    'X870': Chipset('AM5', '2024-09', _AM5, ('DDR5',)), 'X870E': Chipset('AM5', '2024-09', _AM5, ('DDR5',)),
    'B850': Chipset('AM5', '2025-01', _AM5, ('DDR5',)), 'B840': Chipset('AM5', '2025-01', _AM5, ('DDR5',)),
    'Z690': Chipset('LGA1700', '2021-11', _LGA1700, ('DDR4', 'DDR5')),
    'H670': Chipset('LGA1700', '2022-01', _LGA1700, ('DDR4', 'DDR5')),
    'B660': Chipset('LGA1700', '2022-01', _LGA1700, ('DDR4', 'DDR5')),
    'H610': Chipset('LGA1700', '2022-01', _LGA1700, ('DDR4', 'DDR5'), True),
    'Z790': Chipset('LGA1700', '2022-10', _LGA1700, ('DDR4', 'DDR5')),
    'H770': Chipset('LGA1700', '2023-01', _LGA1700, ('DDR4', 'DDR5')),
    'B760': Chipset('LGA1700', '2023-01', _LGA1700, ('DDR4', 'DDR5')),
    'Z890': Chipset('LGA1851', '2024-10', ('200',), ('DDR5',)),
    'B860': Chipset('LGA1851', '2025-01', ('200',), ('DDR5',)),
    'H810': Chipset('LGA1851', '2025-01', ('200',), ('DDR5',), True),
}
# "B650M", "H610T" and "A620A" are boards with that chipset; "X670E" is a chipset of its own.
_CHIPSET = re.compile(r'(?<![A-Z0-9])([ABHXZ]\d{3})(E(?![A-Z0-9])|E(?=M(?![A-Z0-9])))?(?!\d)', re.I)


def chipset_in(text: Any) -> str:
    """Return the first desktop chipset that a text names."""
    for model, extreme in _CHIPSET.findall(str(text or '')):
        name = model.upper()
        if name in CHIPSETS:
            return name + 'E' if extreme and name + 'E' in CHIPSETS else name
    return ''


# "7900 X" and "7900X" are the same processor and "7900" another one. Core
# Ultra has three digits, and its newer models the word Plus.
_MODEL = re.compile(r'(?<![0-9a-z.,])(\d{3,5})[ -]?(x3d2?|xt|kf|ks|k|f|x|gt|ge|g|t|u|h[xsk]?)?(?:\s?(plus|플러스)|(\+))?(?![0-9a-z,])')
# Series, sockets, clock rates, caches and the like are numbers as well.
_NOT_A_MODEL = re.compile(
    r'\([^)]*\)|\[[^\]]*\]|(?:소켓|socket|lga|bga|ddr)\s*\d+|\d+(?:\.\d+)?\s*(?:세대|시리즈|series|코어|스레드|쓰레드|cores?|threads?'
    r'|w|nm|mb|gb|mhz|ghz|mt/s|원)(?![0-9a-z])|\d+(?:st|nd|rd|th)\b')


class Processor(NamedTuple):
    vendor: str   # 'AMD', 'Intel' or '' when the text does not tell.
    number: str   # '7900', '14600' or '265'.
    suffix: str   # 'x3d', 'kf', 'k plus' ... in lower case.
    line: str     # 'ryzen', 'core', 'ultra' or ''.


def processor_in(text: Any) -> Optional[Processor]:
    """Return the desktop processor that a product name states, if it states one."""
    name = ' '.join(str(text or '').lower().replace('®', ' ').replace('™', ' ').split())
    plain = _NOT_A_MODEL.sub(' ', name)
    if re.search(r'threadripper|스레드리퍼|쓰레드리퍼|epyc|에픽|xeon|제온|pentium|펜티엄|celeron|셀러론|athlon|애슬론', name):
        return None
    ultra = bool(re.search(r'ultra|울트라', name))
    ryzen = bool(re.search(r'ryzen|라이젠|(?<![a-z0-9])r[3579](?![a-z0-9])', name))
    core = bool(re.search(r'(?<![a-z0-9])i[3579](?![0-9]?[a-z])|코어\s*i\s*[3579]', name))
    for number, suffix, plus, sign in _MODEL.findall(plain):
        size = len(number)
        if ultra and size == 3 and number[0] == '2' or ryzen and size == 4 or core and size in (4, 5):
            line = 'ultra' if ultra else 'ryzen' if ryzen else 'core'
            return Processor('AMD' if ryzen else 'Intel', number, suffix + (' plus' if plus or sign else ''), line)
    return None


def processor_family(processor: Optional[Processor]) -> str:
    """Return the generation that boards support or do not: '7000', '14', '200' ..."""
    if processor is None:
        return ''
    if processor.line == 'ryzen':
        generation = int(processor.number[0])
        # The first processors with graphics were a generation older than their number.
        older = generation in (2, 3) and processor.suffix in ('g', 'ge')
        return f'{generation - older}000'
    if processor.line == 'ultra':
        return processor.number[0] + '00'
    return processor.number[:-3]


_AMD_SOCKETS = {**{f'{n}000': 'AM4' for n in range(1, 6)}, **{f'{n}000': 'AM5' for n in range(7, 10)}}
_INTEL_SOCKETS = {'8': 'LGA1151', '9': 'LGA1151', '10': 'LGA1200', '11': 'LGA1200', '12': 'LGA1700', '13': 'LGA1700',
                  '14': 'LGA1700', '200': 'LGA1851'}


def processor_socket(processor: Optional[Processor]) -> str:
    """Return the socket of a processor, which its model number settles, or '' when it is not known."""
    if processor is None or processor.vendor == 'Intel' and processor.suffix.startswith('x'):
        return ''  # Core X shared its numbers with other processors, but not their socket.
    return (_AMD_SOCKETS if processor.vendor == 'AMD' else _INTEL_SOCKETS).get(processor_family(processor), '')


# Year and month of the first retail sale. Unlisted models have an unknown date.
_LAUNCHES = {
    '2020-11': 'r5600x r5800x r5900x r5950x', '2021-08': 'r5600g r5700g', '2022-04': 'r5800x3d r5700x r5600 r5500 c12900ks',
    '2023-07': 'r5600x3d r7500f', '2024-01': 'r5700x3d r5700 r5600gt r5500gt r8700g r8600g r8500g '
               'c14100 c14100f c14400 c14400f c14500 c14600 c14700 c14700f c14900 c14900f',
    '2024-07': 'r5800xt r5900xt', '2024-10': 'r5600xt r5600t u245k u245kf u265k u265kf u285k',
    '2022-09': 'r7600x r7700x r7900x r7950x', '2023-01': 'r7600 r7700 r7900 '
               'c13100 c13100f c13400 c13400f c13500 c13600 c13700 c13700f c13900 c13900f c13900ks',
    '2023-02': 'r7900x3d r7950x3d', '2023-04': 'r7800x3d', '2024-04': 'r8400f r8700f', '2025-01': 'r7400f '
               'u225 u225f u235 u245 u265 u265f u285', '2024-08': 'r7600x3d r9600x r9700x r9900x r9950x',
    '2024-11': 'r9800x3d', '2025-03': 'r9900x3d r9950x3d',
    '2021-11': 'c12600k c12600kf c12700k c12700kf c12900k c12900kf',
    '2022-01': 'c12100 c12100f c12400 c12400f c12500 c12600 c12700 c12700f c12900 c12900f',
    '2022-10': 'c13600k c13600kf c13700k c13700kf c13900k c13900kf',
    '2023-10': 'c14600k c14600kf c14700k c14700kf c14900k c14900kf', '2024-03': 'c14900ks',
    '2025-02': 'r9600', '2025-09': 'r7400 r9500f r9700f', '2025-11': 'r7500x3d', '2026-01': 'r9850x3d', '2026-07': 'r7700x3d', '2026-04': 'r9950x3d2', '2026-03': 'u250k+ u250kf+ u270k+',
}
_LAUNCHED = {model: month for month, models in _LAUNCHES.items() for model in models.split()}
# A model that is missing above still cannot be older than its family.
_FAMILY_LAUNCHED = {('ryzen', '5000'): '2020-11', ('ryzen', '7000'): '2022-09', ('ryzen', '8000'): '2024-01',
                    ('ryzen', '9000'): '2024-08', ('core', '12'): '2021-11', ('core', '13'): '2022-10',
                    ('core', '14'): '2023-10', ('ultra', '200'): '2024-10'}


def launched(processor: Optional[Processor]) -> Tuple[str, bool]:
    """Return the month a processor was launched in, and whether that is known for this very model."""
    if processor is None:
        return '', False
    key = processor.line[0] + processor.number + processor.suffix.replace(' plus', '+')
    if key in _LAUNCHED:
        return _LAUNCHED[key], True
    return _FAMILY_LAUNCHED.get((processor.line, processor_family(processor)), ''), False


# Maximum turbo power that Intel states. The model without graphics (F) has
# the value of the one with it, except the 13400F.
_INTEL_TURBO_WATTS = {
    '12100': 89, '12400': 117, '12500': 117, '12600': 117, '12600k': 150, '12700': 180, '12700k': 190,
    '12900': 202, '12900k': 241, '12900ks': 241,
    '13100': 89, '13400': 154, '13400f': 148, '13500': 154, '13600': 154, '13600k': 181, '13700': 219, '13700k': 253,
    '13900': 219, '13900k': 253, '13900ks': 253,
    '14100': 110, '14400': 148, '14500': 154, '14600': 154, '14600k': 181, '14700': 219, '14700k': 253,
    '14900': 219, '14900k': 253, '14900ks': 253,
    '225': 121, '235': 121, '245': 121, '245k': 159, '250k': 159, '265': 182, '265k': 250, '270k': 250,
    '285': 182, '285k': 250,
}
# AMD allows its sockets 35% more than the TDP (package power tracking).
AMD_PACKAGE_SHARE = 1.35


def intel_turbo_watt(processor: Optional[Processor]) -> int:
    """Return the maximum turbo power of an Intel processor, or 0 when it is not known."""
    if processor is None or processor.vendor != 'Intel':
        return 0
    model = processor.number + processor.suffix.replace(' plus', '')
    return _INTEL_TURBO_WATTS.get(model) or _INTEL_TURBO_WATTS.get(model.replace('f', ''), 0)
