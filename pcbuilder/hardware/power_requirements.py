"""Which power supply a computer needs: its output, its cables and its size.

The output is sized for the most that the processor and the graphics card may
draw, not for their usual load. Sources and policy: docs/psu-recommendations.md.
"""
from __future__ import annotations

import heapq
import math
import re
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple

from ..catalogs.hardware_facts import AMD_PACKAGE_SHARE, intel_turbo_watt, processor_in
from ..catalogs.part_catalog import CPU_CATALOG, GPU_CATALOG
from ..common.numbers import safe_float
from ..products.product_specs import normalize_specs, number

Part = Dict[str, Any]
_CPU_BY_ID = {p['id']: p for p in CPU_CATALOG}
_GPU_BY_ID = {p['id']: p for p in GPU_CATALOG}

# Manufacturer system recommendations, not GPU consumption. AMD legacy floors
# use ASUS's conservative recommendations; 7700/7800 XT retain AMD's 700W floor.
GPU_PSU_FLOORS = {
    'gpu_rtx3050': 550, 'gpu_rtx3060': 550, 'gpu_rtx3060ti': 600,
    'gpu_rtx4060': 550, 'gpu_rtx4060ti': 550, 'gpu_rtx4070': 650,
    'gpu_rtx4070super': 650, 'gpu_rtx4070ti': 700, 'gpu_rtx4070tisuper': 700,
    'gpu_rtx4080super': 750, 'gpu_rtx4090': 850,
    'gpu_rtx5060': 550, 'gpu_rtx5060ti8': 600, 'gpu_rtx5060ti16': 600,
    'gpu_rtx5070': 650, 'gpu_rtx5070ti': 750, 'gpu_rtx5080': 850, 'gpu_rtx5090': 1000,
    'gpu_rx6600': 550, 'gpu_rx6650xt': 550, 'gpu_rx6750xt': 650,
    'gpu_rx7600': 550, 'gpu_rx7700xt': 700, 'gpu_rx7800xt': 700,
    'gpu_rx7900gre': 750, 'gpu_rx7900xt': 750, 'gpu_rx7900xtx': 850,
    'gpu_rx9070': 650, 'gpu_rx9070xt': 750,
    'gpu_rtx5050': 550, 'gpu_rx9060': 550, 'gpu_rx9060xt8': 550, 'gpu_rx9060xt16': 550, 'gpu_rx9070gre': 650,
    'gpu_arcb580': 600,
}
# Mainboard, memory, drives, fans and USB devices together.
OTHER_WATTS = 100
# Reserve 20% of the rated output. This is headroom, not an 80 PLUS efficiency conversion.
LOAD_SHARE = 0.8
STEP_WATTS = 50
UNKNOWN_CPU_WATTS, UNKNOWN_GPU_WATTS = 65, 150

_CERTIFICATION = re.compile(
    r'80\s*(?:PLUS|\+)\s*[-:：]?\s*'
    r'(Titanium|Platinum|Gold|Silver|Bronze|Standard|White|티타늄|플래티넘|플레티넘|골드|실버|브론즈|스탠다드)',
    re.I,
)
_GOLD_OR_BETTER = {'gold', 'platinum', 'titanium', '골드', '플래티넘', '플레티넘', '티타늄'}


def gold_or_better(psu: Part) -> bool:
    # A Gold color/brand or a different certification must not pass the gate.
    # Reject conflicting lower grades instead of silently preferring a Gold tag.
    text = ' / '.join(str(psu.get(k) or '') for k in ('product_name', 'name', 'spec_text'))
    grades = [m.lower() for m in _CERTIFICATION.findall(text)]
    if grades:
        return all(grade in _GOLD_OR_BETTER for grade in grades)
    return str(psu.get('rating') or '').strip().lower() in _GOLD_OR_BETTER


def _positive(value: Any) -> float:
    return max(0.0, safe_float(value))


def _with_reference(part: Part, catalog: Dict[str, Part]) -> List[Part]:
    """Return a part and the catalogue part that it is a retail edition of."""
    return [part, catalog.get(part.get('performance_ref_id')) or catalog.get(part.get('id')) or {}]


def _highest(parts: List[Part], *fields: str) -> float:
    return max(_positive(part.get(field)) for part in parts for field in fields)

# ---------------------------------------------------------------- what the parts draw


def cpu_peak_watt(cpu: Part) -> int:
    """Return the most power that a processor may draw for more than a moment."""
    parts, stated = _with_reference(cpu, _CPU_BY_ID), normalize_specs(cpu, 'cpu')
    base = max(_highest(parts, 'tdp'), number(stated.get('tdp'))) or UNKNOWN_CPU_WATTS
    model = next(filter(None, (processor_in(part.get('product_name') or part.get('name')) for part in parts)), None)
    published = max(_highest(parts, 'max_power_watt', 'max_turbo_power', 'ppt'), number(stated.get('max_watt')),
                    intel_turbo_watt(model))
    if published:
        return math.ceil(max(base, published))
    vendor, socket = (str(parts[0].get(field) or parts[1].get(field) or '').upper() for field in ('vendor', 'socket'))
    if vendor == 'AMD' or socket.startswith(('AM', 'STR', 'TR')):
        return math.ceil(base * AMD_PACKAGE_SHARE)
    # Unknown Intel/other desktop CPUs: allow boost, including 65W base parts.
    return math.ceil(max(base * 2.1, 155 if base <= 65 else 253))


class CableNeed(NamedTuple):
    """The power connector of a graphics card."""
    pins: str            # '16', '8', 'none', 'external', or '' when the listing does not tell.
    count: int
    adapter_cables: int  # How many 8-pin cables the usual adapter to a 16-pin connector takes.


class CardDemand(NamedTuple):
    """What a graphics card asks of a power supply."""
    watt: int            # Of this very card: factory-overclocked ones draw more than others with the same chip.
    watt_known: bool
    maker_watt: int      # The power supply that its maker asks for, or 0.
    cables: CableNeed


# NVIDIA prescribes the 16-pin connector for these, so a listing without a connector leaves no doubt.
_SIXTEEN_PIN_CHIPS = ('gpu_rtx5070', 'gpu_rtx5070ti', 'gpu_rtx5080', 'gpu_rtx5090')
_CONNECTORS = re.compile(r'(16|8|6)핀 x(\d+)')
_EIGHT_PIN_WATTS = 150  # What one 8-pin PCIe connector is specified for.


def _connectors(text: Any) -> Dict[str, int]:
    return {pins: int(count) for pins, count in _CONNECTORS.findall(str(text or ''))}


def _cable_need(stated: str, watt: int) -> CableNeed:
    if stated in ('없음', '외부 전원'):
        return CableNeed('none' if stated == '없음' else 'external', 0, 0)
    plugs = _connectors(stated)
    if '16' in plugs:
        return CableNeed('16', plugs['16'], max(2, math.ceil(watt / _EIGHT_PIN_WATTS)))
    # A 6+2-pin cable fits a 6-pin connector as well.
    return CableNeed('8', sum(plugs.values()), 0) if plugs else CableNeed('', 0, 0)


def card_demand(gpu: Part) -> CardDemand:
    parts, stated = _with_reference(gpu, _GPU_BY_ID), normalize_specs(gpu, 'gpu')
    known = max(_highest(parts, 'tdp', 'board_power_watt', 'tgp', 'tbp'), number(stated.get('board_watt')))
    watt = math.ceil(known or UNKNOWN_GPU_WATTS)
    chip = parts[1].get('id')
    maker = max(GPU_PSU_FLOORS.get(chip, 0), _highest(parts, 'recommended_psu_watt', 'min_psu_watt'),
                number(stated.get('system_watt')))
    connector = stated.get('power_input') or ('16핀 x1' if chip in _SIXTEEN_PIN_CHIPS else '')
    return CardDemand(watt, bool(known), math.ceil(maker), _cable_need(connector, watt))

# ---------------------------------------------------------------- what the power supply has to offer


class PowerNeed(NamedTuple):
    """The demands of a processor and a graphics card together."""
    cpu_watt: int
    card: CardDemand

    @property
    def load_watt(self) -> int:
        return self.cpu_watt + self.card.watt + OTHER_WATTS

    @property
    def watt_with_reserve(self) -> float:
        # Rounding away the last digits keeps 520 / 0.8 from becoming 650.0000000001.
        return round(self.load_watt / LOAD_SHARE, 6)

    @property
    def required_watt(self) -> int:
        return math.ceil(max(self.card.maker_watt, self.watt_with_reserve) / STEP_WATTS) * STEP_WATTS


def power_need(cpu: Part, gpu: Part) -> PowerNeed:
    return PowerNeed(cpu_peak_watt(cpu), card_demand(gpu))


def recommended_psu_watt(cpu: Part, gpu: Part) -> int:
    return power_need(cpu, gpu).required_watt


def _output(psu: Part) -> float:
    return _positive(psu.get('watt')) or number(normalize_specs(psu, 'psu').get('watt'))


class CableFit(NamedTuple):
    status: str  # 'pass', 'likely', 'adapter', 'unknown' or 'fail'.
    message: str


# What the listings that do state their cables have in common (docs/psu-recommendations.md):
# all have an 8-pin cable, nearly all from 600W on have two of them, and nearly
# all with ATX 3.x have a 16-pin cable from 750W on.
_TWO_EIGHT_PIN_WATTS, _SIXTEEN_PIN_WATTS = 600, 750


def cable_fit(psu: Part, need: CableNeed) -> CableFit:
    """Tell whether a power supply has the cables that a graphics card needs."""
    specs = normalize_specs(psu, 'psu')
    cables, watt = _connectors(specs.get('gpu_cables')), _output(psu)
    if need.pins == 'none':
        return CableFit('pass', '그래픽카드가 보조전원을 쓰지 않음')
    if need.pins == 'external':
        return CableFit('fail', '외장 그래픽카드라서 본체 파워에 연결하지 않음')
    if not need.pins:
        return CableFit('unknown', '그래픽카드의 보조전원 단자가 상품 정보에 없음')
    if need.pins == '8':
        wanted, offered = f'그래픽카드 8핀 {need.count}개', cables.get('8', 0)
        if not cables and need.count == 1:
            return CableFit('pass', f'{wanted} · 파워의 기본 PCIe 케이블로 연결')
        if not cables and need.count == 2 and watt >= _TWO_EIGHT_PIN_WATTS:
            return CableFit('likely', f'{wanted} · 이 용량의 파워는 보통 2개 이상 제공하지만 상품 정보에 표기가 없음')
        if not cables:
            return CableFit('unknown', f'{wanted} 필요 · 파워의 PCIe 케이블 수가 상품 정보에 없음')
        if offered < need.count:
            return CableFit('fail', f'{wanted} 필요 · 파워의 PCIe 8핀은 {offered}개')
        return CableFit('pass', f'{wanted} · 파워의 PCIe 8핀 {offered}개')
    if cables.get('16', 0) >= need.count or specs.get('connector') and not cables:
        return CableFit('pass', '그래픽카드 16핀 · 파워에 16핀(12V-2x6/12VHPWR) 케이블 포함')
    # A list of cables without the 16-pin one tells that there is none.
    if cables.get('8', 0) >= need.adapter_cables:
        return CableFit('adapter', f'그래픽카드 16핀 · 파워에 16핀 케이블이 없어 8핀 {need.adapter_cables}개를 변환 젠더로 연결')
    if cables:
        return CableFit('fail', f'그래픽카드 16핀 · 변환 젠더에 필요한 8핀 {need.adapter_cables}개가 파워에 없음')
    if str(specs.get('atx_version') or '').startswith('3') and watt >= _SIXTEEN_PIN_WATTS:
        return CableFit('likely', '그래픽카드 16핀 · 이 용량의 ATX 3.x 파워는 보통 16핀 케이블을 제공하지만 상품 정보에 표기가 없음')
    return CableFit('unknown', '그래픽카드 16핀 · 파워의 16핀 케이블 여부가 상품 정보에 없음')

# Words that say nothing about the model, so that two shops may differ in them.
_NOT_A_MODEL = re.compile(
    r'80\s*(?:plus|\+)|gold|platinum|titanium|bronze|silver|standard|white|black|골드|플래티넘|티타늄|브론즈|실버|스탠다드'
    r'|(?:풀|세미)?\s*모듈러|(?:full|semi)[- ]*modular|atx\s*\d?(?:\.\d)?|pcie\s*\d?(?:\.\d)?|화이트|블랙|벌크|파워(?:서플라이)?'
    r'|\d+\s*w(?![a-z])|\([^)]*\)|[^0-9a-z가-힣]+', re.I)


def _model_key(psu: Part) -> Tuple[FrozenSet[str], float]:
    name = str(psu.get('product_name') or psu.get('name') or '').lower()
    return frozenset(_NOT_A_MODEL.sub(' ', name).split()), _output(psu)


def with_known_cables(psus: List[Part], listings: Iterable[Part]) -> List[Part]:
    """Add the cables that another shop lists for the same model where a listing does not mention them."""
    known: Dict[Tuple[FrozenSet[str], float], Set[str]] = {}
    for listing in listings:
        cables = normalize_specs(listing, 'psu').get('gpu_cables')
        if cables:
            known.setdefault(_model_key(listing), set()).add(cables)
    completed = []
    for psu in psus:
        cables = () if normalize_specs(psu, 'psu').get('gpu_cables') else known.get(_model_key(psu), ())
        completed.append({**psu, 'gpu_cables': next(iter(cables))} if len(cables) == 1 else psu)
    return completed

# ---------------------------------------------------------------- choosing


# What one would pay more for a power supply that surely has the right cables.
_CABLE_COSTS = {'pass': 0, 'likely': 7_000, 'adapter': 35_000, 'unknown': 45_000}
_HEAVY_CARD_WATTS, _HEAVY_ADAPTER_COST = 300, 45_000  # The more a card draws, the more an adapter has to carry.
# Output far beyond the need costs money and does not help anybody.
_AMPLE_WATTS, _COST_PER_EXCESS_WATT = 200, 50


class SupplyNeed(NamedTuple):
    """All that the choice of a power supply depends on; many pairs of parts share it."""
    watt: int
    cables: CableNeed
    heavy: bool


def supply_need(cpu_watt: int, card: CardDemand) -> SupplyNeed:
    return SupplyNeed(PowerNeed(cpu_watt, card).required_watt, card.cables, card.watt >= _HEAVY_CARD_WATTS)


def _fits_a_usual_case(psu: Part) -> bool:
    """Small and server formats need a case made for them."""
    return normalize_specs(psu, 'psu').get('form_factor') in (None, 'ATX')


def _cable_cost(psu: Part, cables: CableNeed, heavy: bool) -> Optional[int]:
    status = cable_fit(psu, cables).status
    return _HEAVY_ADAPTER_COST if status == 'adapter' and heavy else _CABLE_COSTS.get(status)


def _excess_cost(watts: float) -> int:
    return int(max(0, watts - _AMPLE_WATTS) * _COST_PER_EXCESS_WATT)


def supply_drawback(psu: Part, need: SupplyNeed) -> Optional[int]:
    """Return what speaks against a power supply, in won, or None when it must not be recommended."""
    excess = _positive(psu.get('watt')) - need.watt
    if excess < 0 or not gold_or_better(psu) or not _fits_a_usual_case(psu):
        return None
    cost = _cable_cost(psu, need.cables, need.heavy)
    return None if cost is None else cost + _excess_cost(excess)


# The needs of the computers that are sold today: 450 to 1600W, and these connectors of the card.
_USUAL_WATTS = range(450, 1650, STEP_WATTS)
_USUAL_CABLES = [(CableNeed('8', count, 0), count > 2) for count in (1, 2, 3)] + [
    (CableNeed('16', 1, adapter), adapter > 2) for adapter in (2, 3, 4)]


def useful_supplies(psus: List[Part], price: Callable[[Part], float], choices: int = 2) -> List[Part]:
    """Return the power supplies that at least one usual computer would get, the best few for each need."""
    psus = [psu for psu in psus if gold_or_better(psu) and _fits_a_usual_case(psu)]
    found = set()
    for cables, heavy in _USUAL_CABLES:
        costs = [(_positive(psu.get('watt')), _cable_cost(psu, cables, heavy), price(psu)) for psu in psus]
        for need in _USUAL_WATTS:
            found.update(index for _, index in heapq.nsmallest(choices, (
                (amount + cost + _excess_cost(watt - need), index)
                for index, (watt, cost, amount) in enumerate(costs) if cost is not None and watt >= need)))
    return [psus[index] for index in sorted(found)]

# ---------------------------------------------------------------- explaining


_SHOWN_AS = {'likely': 'warning', 'adapter': 'warning'}


def power_summary(cpu: Part, gpu: Part, psu: Optional[Part]) -> Dict[str, Any]:
    """Explain what a processor and a graphics card need, and whether a power supply offers it."""
    need = power_need(cpu, gpu)
    watt = int(_output(psu)) if psu else 0
    if psu is None:
        output = 'missing', f'{need.required_watt}W 이상 필요'
    elif not watt:
        output = 'unknown', f'파워의 정격 출력이 상품 정보에 없음 · {need.required_watt}W 이상 필요'
    elif watt >= need.required_watt:
        output = 'pass', f'{watt}W · 필요 용량 {need.required_watt}W 충족'
    elif watt >= need.load_watt:
        output = 'warning', f'{watt}W · 필요 용량 {need.required_watt}W보다 낮아 여유가 부족함'
    else:
        output = 'fail', f'{watt}W · 최대 부하 {need.load_watt}W보다 낮음 ({need.required_watt}W 이상 필요)'
    found, cables = [('파워 용량', *output)], cable_fit(psu, need.card.cables) if psu else None
    if cables:
        found.append(('그래픽카드 전원 케이블', _SHOWN_AS.get(cables.status, cables.status), cables.message))
    if not need.card.watt_known:
        found.append(('그래픽카드 소비전력', 'unknown', f'상품 정보에 없어 {need.card.watt}W로 가정함'))
    if psu and not _fits_a_usual_case(psu):
        found.append(('파워 규격', 'warning', f"{normalize_specs(psu, 'psu')['form_factor']} 규격 · 케이스가 지원하는지 확인 필요"))
    statuses = {status for _, status, _ in found}
    load = f'최대 부하 {need.load_watt}W(CPU {need.cpu_watt}W + 그래픽카드 {need.card.watt}W + 그 외 {OTHER_WATTS}W)'
    return {
        'status': next((status for status in ('missing', 'fail', 'warning', 'unknown') if status in statuses), 'pass'),
        'supply_watt': watt or None, 'required_watt': need.required_watt, 'load_watt': need.load_watt,
        'cpu_watt': need.cpu_watt, 'gpu_watt': need.card.watt, 'other_watt': OTHER_WATTS,
        'maker_watt': need.card.maker_watt or None, 'cable_status': cables.status if cables else None,
        'basis': (f'그래픽카드 제조사 권장 용량 · {load}' if need.card.maker_watt >= need.watt_with_reserve
                  else f'{load}가 정격의 {LOAD_SHARE:.0%}를 넘지 않는 용량'),
        'checks': [{'label': label, 'status': status, 'message': message} for label, status, message in found],
    }
