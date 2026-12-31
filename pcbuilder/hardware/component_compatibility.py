"""Do a processor, a mainboard, memory and a graphics card work together?

Compatible means that the chipset supports the processor and that socket and
memory match. A fact that no listing states is reported as unknown, and parts
with an unknown fact are never recommended. Which firmware a board in a shop has
cannot be read from a listing, but a board that is newer than the processor
knows it. Rules and sources: docs/compatibility.md.
"""
from __future__ import annotations

from functools import lru_cache
import heapq
import re
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple

from ..catalogs.hardware_facts import CHIPSETS, chipset_in, launched, processor_family, processor_in, processor_socket
from ..products.product_specs import normalize_specs, number
from .power_requirements import cpu_peak_watt

Part = Dict[str, Any]
Check = Tuple[str, str, str]  # What was compared, 'pass', 'warning', 'unknown' or 'fail', and an explanation.

SOURCES = {
    'AMD': 'https://www.amd.com/en/products/processors/chipsets/am5.html',
    'Intel': 'https://www.intel.com/content/www/us/en/support/articles/000092149/processors.html',
}
# The power stages of entry-level boards slow a processor down that draws more than about
# 125W for long, those of other boards one beyond 182W if they have fewer than eight phases.
SUSTAINED_ENTRY_WATTS, SUSTAINED_BOARD_WATTS, MIN_CORE_PHASES = 125, 182, 8


def socket_key(value: Any) -> str:
    return re.sub(r'[^A-Z0-9]', '', str(value or '').upper()).replace('SOCKET', '')


def _name(part: Part) -> str:
    return str(part.get('product_name') or part.get('name') or '')


def _memory_key(value: Any) -> str:
    return str(value or '').upper().replace(' ', '')

# ---------------------------------------------------------------- what is known about each part


class CpuFacts(NamedTuple):
    ids: Tuple[str, ...]
    vendor: str
    family: str
    socket: str
    conflict: str        # Another socket than its model has, if the listing states one.
    launched: str
    launch_known: bool
    peak_watt: int


class BoardFacts(NamedTuple):
    chipset: str
    socket: str
    conflict: str
    memory: str
    module: str          # 'SO-DIMM' for boards that take laptop memory.
    memory_slots: int
    max_memory_gb: int
    graphics_slot: bool
    core_phases: int     # 0 when the listing does not tell.
    cooled_phases: bool
    flashback: bool      # New firmware can be installed without a processor.
    supported_cpus: Optional[Tuple[str, ...]]
    verified_cpus: Tuple[str, ...]


class MemoryFacts(NamedTuple):
    type: str
    gb: float
    modules: int
    module: str          # 'SO-DIMM', 'RDIMM' or '' for usual desktop memory.
    excluded_socket: str
    only_socket: str


def cpu_facts(cpu: Part) -> CpuFacts:
    model = processor_in(_name(cpu)) or processor_in(cpu.get('performance_ref_id') or cpu.get('id'))
    stated, own = socket_key(cpu.get('socket')), processor_socket(model)
    month, known = launched(model)
    return CpuFacts(
        tuple(str(cpu[key]) for key in ('id', 'performance_ref_id') if cpu.get(key)),
        model.vendor if model else str(cpu.get('vendor') or ''), processor_family(model), own or stated,
        stated if own and stated and own != stated else '', month, known, cpu_peak_watt(cpu))


def _ids(values: Any) -> Tuple[str, ...]:
    return tuple(map(str, values or ()))


def board_facts(board: Part) -> BoardFacts:
    specs = normalize_specs(board, 'mb')
    chipset = chipset_in(board.get('chipset')) or chipset_in(_name(board))
    stated, known = socket_key(board.get('socket') or specs.get('socket')), CHIPSETS.get(chipset)
    memory = _memory_key(board.get('ram_type')) or '/'.join(specs.get('memory_type') or ())
    if not memory and known and len(known.memory) == 1:
        memory = known.memory[0]
    return BoardFacts(
        chipset, known.socket if known else stated, stated if known and stated and stated != known.socket else '',
        memory, specs.get('module') or '', int(number(specs.get('memory_slots'))),
        int(number(board.get('max_memory_gb')) or number(specs.get('max_memory_gb'))), specs.get('graphics_slot') != 'no',
        int(number(specs.get('power_phases'))), bool(specs.get('cooled_power_stage')), bool(specs.get('bios_flashback')),
        None if board.get('supported_cpu_ids') is None else _ids(board['supported_cpu_ids']),
        _ids(board.get('bios_verified_cpu_ids')))


def memory_facts(ram: Part) -> MemoryFacts:
    specs = normalize_specs(ram, 'ram')
    kit = re.search(r'×\s*(\d+)', str(specs.get('kit') or ''))
    return MemoryFacts(_memory_key(ram.get('type')), number(ram.get('gb')), int(kit[1]) if kit else 0,
                       specs.get('module') or '', specs.get('excluded_socket') or '', specs.get('only_socket') or '')

# ---------------------------------------------------------------- comparing them


def _status(ok: bool, known: bool = True) -> str:
    return 'unknown' if not known else 'pass' if ok else 'fail'


def _month(launched_in: str) -> str:
    year, month = launched_in.split('-')
    return f'{year}년 {int(month)}월'


def _firmware_check(cpu: CpuFacts, board: BoardFacts) -> Check:
    chipset = CHIPSETS[board.chipset]
    if set(cpu.ids) & set(board.verified_cpus):
        return 'BIOS', 'pass', '이 CPU를 지원하는 BIOS가 확인된 보드'
    if cpu.launch_known and chipset.launched >= cpu.launched:
        return 'BIOS', 'pass', f'{board.chipset} 보드는 이 CPU({_month(cpu.launched)}) 이후에 나와 기본 BIOS로 지원'
    reason = (f'CPU({_month(cpu.launched)})가 {board.chipset} 보드({_month(chipset.launched)})보다 늦게 나와'
              if cpu.launch_known else '보드의 출고 시기에 따라')
    advice = 'CPU 없이 업데이트하는 BIOS 플래시백 지원' if board.flashback else '구매 전 판매처에 출고 BIOS 버전 확인'
    return 'BIOS', 'warning', f'{reason} BIOS 업데이트가 필요할 수 있음 · {advice}'


def _weak_power_stage(cpu: CpuFacts, board: BoardFacts) -> str:
    """Describe the board if its power stages may slow this processor down."""
    if CHIPSETS[board.chipset].entry:
        return f'{board.chipset} 보급형 보드' if cpu.peak_watt > SUSTAINED_ENTRY_WATTS else ''
    if cpu.peak_watt > SUSTAINED_BOARD_WATTS and 0 < board.core_phases < MIN_CORE_PHASES:
        return f'CPU 전원부 {board.core_phases}페이즈 보드'
    return ''


def _unknown_power_stage(cpu: CpuFacts, board: BoardFacts) -> bool:
    return cpu.peak_watt > SUSTAINED_BOARD_WATTS and not board.core_phases and not board.cooled_phases


def _power_stage_check(cpu: CpuFacts, board: BoardFacts) -> Check:
    weak = _weak_power_stage(cpu, board)
    if weak:
        return '보드 전원부', 'warning', f'CPU 최대 {cpu.peak_watt}W · {weak}라서 긴 작업에서 속도가 떨어질 수 있음'
    if _unknown_power_stage(cpu, board):
        return '보드 전원부', 'warning', f'CPU 최대 {cpu.peak_watt}W · 전원부 사양이 상품 정보에 없어 확인 필요'
    return '보드 전원부', 'pass', f'CPU 최대 {cpu.peak_watt}W에 맞는 등급'


@lru_cache(maxsize=16384)
def _processor_checks(cpu: CpuFacts, board: BoardFacts) -> Tuple[Check, ...]:
    chipset = CHIPSETS.get(board.chipset)
    sockets = f'CPU {cpu.socket or "미확인"} / 메인보드 {board.socket or "미확인"}'
    if cpu.conflict or board.conflict:
        checks = [('CPU 소켓', 'fail', f'{sockets} · 상품 정보의 소켓({cpu.conflict or board.conflict})이 모델과 다름')]
    else:
        checks = [('CPU 소켓', _status(cpu.socket == board.socket, bool(cpu.socket and board.socket)), sockets)]
    supported = bool(chipset) and cpu.family in chipset.families and cpu.socket == chipset.socket
    generation = f'{cpu.family}{"세대" if len(cpu.family) == 2 else " 시리즈"}' if cpu.family else '세대 미확인'
    checks.append(('CPU 세대·칩셋', _status(supported, bool(chipset and cpu.family)),
                   f'{cpu.vendor or "제조사 미확인"} {generation} / {board.chipset or "칩셋 미확인"}'))
    if board.supported_cpus is not None:
        checks.append(('제조사 CPU 지원 목록', _status(bool(set(cpu.ids) & set(board.supported_cpus))),
                       '메인보드에 명시된 CPU 지원 목록 대조'))
    if all(status == 'pass' for _, status, _ in checks):
        checks += [_firmware_check(cpu, board), _power_stage_check(cpu, board)]
    return tuple(checks)


@lru_cache(maxsize=16384)
def _memory_checks(board: BoardFacts, ram: MemoryFacts) -> Tuple[Check, ...]:
    chipset = CHIPSETS.get(board.chipset)
    fits = ram.type == board.memory and (not chipset or ram.type in chipset.memory)
    checks = [('메모리 규격', _status(fits, bool(ram.type and board.memory)),
               f'RAM {ram.type or "미확인"} / 메인보드 {board.memory or "미확인"}')]
    if ram.module != board.module:
        kinds = {'': '일반 DIMM', 'RDIMM': '서버용 ECC/REG'}
        checks.append(('메모리 종류', 'fail', f'RAM {kinds.get(ram.module, ram.module)} / 메인보드 {kinds.get(board.module, board.module)}'))
    if ram.excluded_socket and ram.excluded_socket == board.socket:
        checks.append(('메모리 지원 플랫폼', 'fail', '판매처가 이 플랫폼에서 쓸 수 없다고 표기한 메모리'))
    elif ram.only_socket and ram.only_socket != board.socket:
        checks.append(('메모리 지원 플랫폼', 'unknown', f'{ram.only_socket} 플랫폼용 메모리라 이 보드에서의 동작을 확인할 수 없음'))
    if ram.modules and board.memory_slots:
        checks.append(('메모리 슬롯', _status(ram.modules <= board.memory_slots),
                       f'RAM {ram.modules}개 / 슬롯 {board.memory_slots}개'))
    if board.max_memory_gb:
        checks.append(('메모리 용량', _status(ram.gb <= board.max_memory_gb, ram.gb > 0), f'{ram.gb:g}GB / 최대 {board.max_memory_gb}GB'))
    return tuple(checks)


def _checks(cpu: CpuFacts, board: BoardFacts, ram: Optional[MemoryFacts]) -> Tuple[Check, ...]:
    return _processor_checks(cpu, board) + (_memory_checks(board, ram) if ram else ())


def _works(checks: Tuple[Check, ...]) -> bool:
    return all(status in ('pass', 'warning') for _, status, _ in checks)


def platform_compatibility(cpu: Part, board: Part, ram: Optional[Part] = None, gpu: Optional[Part] = None) -> Dict[str, Any]:
    """Compare the parts and explain the result.

    `status` is 'incompatible', 'unknown', 'bios_check_required' or 'compatible';
    only with the last two `compatible` is true.
    """
    processor, mainboard = cpu_facts(cpu), board_facts(board)
    checks = _checks(processor, mainboard, memory_facts(ram) if ram is not None else None)
    if gpu is not None and not mainboard.graphics_slot:
        checks += (('그래픽카드 슬롯', 'fail', '그래픽카드용 PCIe x16 슬롯이 없는 보드'),)
    found = {status for _, status, _ in checks}
    firmware = any(label == 'BIOS' and status == 'warning' for label, status, _ in checks)
    return {
        'compatible': _works(checks),
        'status': ('incompatible' if 'fail' in found else 'unknown' if 'unknown' in found
                   else 'bios_check_required' if firmware else 'compatible'),
        'socket': processor.socket, 'chipset': mainboard.chipset,
        'checks': [{'label': label, 'status': status, 'message': message} for label, status, message in checks],
        'warnings': [message for _, status, message in checks if status == 'warning'],
        'source_url': SOURCES.get(processor.vendor, ''),
    }

# ---------------------------------------------------------------- choosing a board


# What one would pay more for a board that starts at once and does not slow the processor down.
_FIRMWARE_COST, _FIRMWARE_COST_WITH_FLASHBACK, _POWER_STAGE_COST = 15_000, 5_000, 20_000
# With a processor beyond this, a board whose power stages may slow it down is not recommended at all.
_MAX_ENTRY_WATTS = 155
# Not every board with the first AM4 chipsets received the firmware for Ryzen 5000.
_UNCERTAIN_FIRMWARE_COST, _UNCERTAIN_FIRMWARE = 60_000, ('A320', 'B350', 'X370', 'X470', 'B450')


@lru_cache(maxsize=16384)
def _board_drawback(cpu: CpuFacts, board: BoardFacts) -> Optional[int]:
    checks = _processor_checks(cpu, board)
    if not _works(checks) or not board.graphics_slot:
        return None
    weak, cost = _weak_power_stage(cpu, board), 0
    if weak and cpu.peak_watt > _MAX_ENTRY_WATTS:
        return None
    if weak or _unknown_power_stage(cpu, board):
        cost += _POWER_STAGE_COST
    if ('BIOS', 'warning') in {(label, status) for label, status, _ in checks}:
        cost += (_UNCERTAIN_FIRMWARE_COST if board.chipset in _UNCERTAIN_FIRMWARE
                 else _FIRMWARE_COST_WITH_FLASHBACK if board.flashback else _FIRMWARE_COST)
    return cost


def _rated(processor: CpuFacts, memory: Optional[MemoryFacts], boards: List[Tuple[BoardFacts, Part]]) -> List[Tuple[int, Part]]:
    rated = []
    for facts, board in boards:
        drawback = _board_drawback(processor, facts) if facts.socket == processor.socket else None
        if drawback is not None and (memory is None or _works(_memory_checks(facts, memory))):
            rated.append((drawback, board))
    return rated


def boards_for(cpu: Part, ram: Optional[Part], boards: List[Tuple[BoardFacts, Part]]) -> List[Tuple[int, Part]]:
    """Return the boards that may be recommended for these parts, each with what speaks against it, in won."""
    return _rated(cpu_facts(cpu), memory_facts(ram) if ram is not None else None, boards)


# A usual pair of modules, and four that need more slots and a board for more memory.
_USUAL_MEMORY = [MemoryFacts(kind, gb, modules, '', '', '') for kind in ('DDR4', 'DDR5') for gb, modules in ((32, 2), (128, 4))]


def useful_boards(boards: List[Part], cpus: Iterable[Part], price: Callable[[Part], float], choices: int = 2) -> List[Part]:
    """Return the boards that at least one of the processors would get, the best few for each kind of memory."""
    known, found = [(board_facts(board), board) for board in boards], {}
    for processor in {cpu_facts(cpu)._replace(ids=()) for cpu in cpus}:
        for memory in _USUAL_MEMORY:
            best = heapq.nsmallest(choices, _rated(processor, memory, known), key=lambda item: item[0] + price(item[1]))
            found.update((id(board), board) for _, board in best)
    return [board for board in boards if id(board) in found]
