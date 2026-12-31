"""Canonical specifications of one product, read from its retail listing.

Read once on the server from structured fields and explicit retailer specs.
Unknown specifications stay absent: a missing feature is never inferred from
price, marketing tier or the absence of a keyword.
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Dict, Optional, Pattern, Tuple

from ..catalogs.hardware_facts import chipset_in
from .graphics_names import gpu_search_metadata, gpu_vendor
from .product_metadata import (
    capacity_mb_from_text,
    infer_cpu_metadata,
    infer_mb_metadata,
    infer_psu_watt,
    parse_ram_metadata,
)
from .reference_parts import has_model, REFERENCE_FIELDS, reference_part

logger = logging.getLogger(__name__)
# Retailer text is untrusted; the patterns below only ever see this much of it.
MAX_FIELD_LENGTH = 2000


def _compile(pattern: str) -> Pattern[str]:
    return re.compile(pattern, re.I)


def _compile_choices(**choices: str) -> Tuple[Tuple[str, Pattern[str]], ...]:
    return tuple((value, _compile(pattern)) for value, pattern in choices.items())


BRANDS = {
    'ASUS': r'asus|에이수스|아수스', 'MSI': r'\bmsi\b', 'GIGABYTE': r'gigabyte|기가바이트',
    'ASRock': r'asrock|애즈락', 'BIOSTAR': r'biostar|바이오스타', 'Samsung': r'samsung|삼성',
    'SK hynix': r'sk\s*하이닉스|sk\s*hynix', 'Micron': r'micron|crucial|마이크론',
    'G.SKILL': r'g[.]?skill|지스킬', 'CORSAIR': r'corsair|커세어', 'TeamGroup': r'team\s*group|팀그룹',
    'ESSENCORE': r'essen core|essencore|klevv|클레브', 'Kingston': r'kingston|킹스톤',
    'Western Digital': r'western digital|\bwd\b|웨스턴디지털', 'Seagate': r'seagate|씨게이트',
    'Toshiba': r'toshiba|도시바', 'Synology': r'synology|시놀로지',
    'Micronics': r'micronics|마이크로닉스', 'Seasonic': r'seasonic|시소닉',
    'FSP': r'\bfsp\b', 'SuperFlower': r'super\s*flower|슈퍼플라워',
    'SAPPHIRE': r'sapphire|사파이어', 'PowerColor': r'powercolor|파워컬러', 'XFX': r'\bxfx\b',
    'Transcend': r'transcend|트랜센드', 'KIOXIA': r'kioxia|키오시아', 'SanDisk': r'sandisk|샌디스크',
    'ABKO': r'abko|앱코', 'LIAN LI': r'lian[- ]?li|리안리', 'BIWIN': r'biwin',
    'ZOTAC': r'zotac|조텍', 'PALIT': r'palit|팰릿', 'Lexar': r'lexar|렉사',
    'Fractal Design': r'fractal\s*design', '1stPlayer': r'1st\s*player', 'PCCOOLER': r'\bpc\s*cooler\b',
    '몬스타기어': r'몬스타', '프롬 소프트웨어': r'프롬\s*소프트웨어', 'COLORFUL': r'colorful|컬러풀',
    'HUAWEI': r'huawei|화웨이', 'Advantech': r'advantech|어드밴텍',
}
_BRANDS = _compile_choices(**BRANDS)
_BRAND_BY_KEY = {brand.lower(): brand for brand in BRANDS}
# Legacy imports sometimes put a chip maker or a chipset in the brand field; one shop also writes "NVIDA".
_CHIP_MAKERS = {'-', 'AMD', 'Intel', 'NVIDIA', 'NVIDA'}
_CHIPSET_NAME = _compile(r'[ABHXZ]\d{3}[EM]?')
# One shop puts the maker first, in brackets: "[주식회사 투민시스템] ...".
_BRACKETED_MAKER = re.compile(r'\s*\[\s*(?:주식회사\s*)?([^\]]+?)\s*\]')

# The listing fields that specifications are read from. Prices and photos are
# left out because they change without changing the product.
_SOURCE_FIELDS = (
    'product_name', 'name', 'spec_text', 'manufacturer', 'brand', 'socket', 'cpu_socket', 'ram_type', 'type',
    'cores', 'threads', 'gb', 'speed', 'vram', 'chipset', 'gpu_model', 'model', 'series', 'capacity', 'rpm',
    'watt', 'rating', 'efficiency', 'modular', 'form_factor', 'read_speed', 'write_speed', 'color', 'led', 'rgb',
    'atx_version', 'memory_type', 'voltage', 'cl', 'gpu_cables',
)

_SPEC_SOCKET = _compile(r'(LGA[ -]*\d{3,4}|AM[345]\+?|sTR5|sTRX4|TR4|FM[12]\+?)(?![a-z0-9])')
_KOREAN_SOCKET = _compile(r'소켓\s*(\d{3,4})')
_NAME_SOCKET = _compile(r'\b(LGA[ -]*\d{3,4}|AM[345]\+?|sTR5|sTRX4|TR4)(?![a-z0-9])')
_CANONICAL_SOCKET = re.compile(r'LGA\d{3,4}|AM[345]\+?|STR5|STRX4|TR4|FM[12]\+?')
_AMD_SOCKET = re.compile(r'AM|STR|TR|FM')
_AMD_NAME = _compile(r'\bAMD\b|라이젠|ryzen')
_INTEL_NAME = _compile(r'intel|인텔')
_DDR_WORD = _compile(r'\bDDR\s*([345])\b')
_DDR = _compile(r'DDR\s*([345])')

_CORE_ULTRA = _compile(r'(?:core|코어)\s*(ultra|울트라)')
_CORE_I = _compile(r'\bi([3579])(?=\b|-?\d{4,5})')
_KOREAN_CORE_I = _compile(r'코어\s*i([3579])')
_RYZEN_TIER = _compile(r'(?:ryzen|라이젠)\s*([3579])')
_INTEL_GENERATION = _compile(r'(1[0-9])세대')
_INTEL_MODEL_GENERATION = _compile(r'\bi[3579][- ]*(1[0-9])\d{3}')
_RYZEN_GENERATION = _compile(r'(?:ryzen|라이젠)\s*[3579][^/]*?\b([35789])\d{3}[a-z0-9]*\b')
_CORES = _compile(r'(?<!\d)(\d+)\s*(?:코어|cores?)\b')
_THREADS = _compile(r'(?<!\d)(\d+)\s*(?:스레드|threads?)\b')

# "PBP-MTP : 125-253W", "TDP : 65~117W", "PPT: 142W": what the processor is made for, and the most it draws.
_CPU_WATTS = _compile(r'(PBP-MTP|TDP|PBP|MTP|PPT|설계전력)\s*[:：]?\s*(\d{2,3})\s*W?(?:\s*[-~∼～]\s*(\d{2,3}))?\s*W')

_BOARD_CHIPSET = _compile(r'\b((?:Z|B|H|X|A|TRX|WRX)\d{3}E?)(?=[M\s/(-]|$)')
# A storage PCIe generation must never be mistaken for an x16 slot.
_PCIE_X16 = _compile(r'PCIe\s*([345])\.0\s*[x×]16')
_BOARD_FORMS = (
    ('E-ATX', _compile(r'\bE[- ]?ATX\b')), ('M-ATX', _compile(r'\b(?:M[- ]?ATX|micro[- ]?ATX)\b')),
    ('Mini-ITX', _compile(r'\b(?:mini|M)[- ]?ITX\b')), ('ATX', _compile(r'\bATX\b')),
)

_MEMORY_SLOTS = _compile(r'DDR[345]\s*(\d)\s*개|메모리\s*슬롯\s*[:：]?\s*(\d)\s*개')
_MEMORY_LIMIT = _compile(r'(?:메모리[^/]*|DDR[345]\s*\d\s*개\s*,\s*)최대\s*(\d+)\s*(GB|TB)')
_LAPTOP_MEMORY = _compile(r'DDR[345]\s*노트북용|SO-?DIMM')
# A slot for a graphics card, whatever its generation: "PCIex16 1개", "PCIex16: 1개", "PCIe5.0 x16".
_X16_SLOT = _compile(r'PCI[- ]?e\s*(?:[345]\.0)?\s*[x×]\s*16')
_OTHER_SLOTS = _compile(r'\[확장슬롯\][^/]*PCI[- ]?ex?\s*(?:1|4|8)\s*\d\s*개')
# Thin boards ("H610T", "H810TM-ITX") run from a laptop adapter and have neither that slot nor a usual power connector.
_THIN_BOARD = _compile(r'(?<![a-z0-9])[BHQ]\d{3}TM?(?![a-z0-9])|\b19V\s*DC')
# The first number counts the phases of the cores ("8+2+1페이즈"); of a range ("7~8페이즈") only the lower end is certain.
_POWER_PHASES = _compile(r'(?<![\d+~∼～])(\d{1,2})(?:\+\d{1,2})*(?:\s*[~∼～]\s*\d{1,2})?\s*페이즈')
_COOLED_POWER_STAGE = _compile(r'전원부\s*방열판')
_BIOS_FLASHBACK = _compile(r'BIOS\s*플래시백|(?:BIOS|USB)?\s*(?:FlashBack|Q-?Flash\s*Plus|Flash\s*BIOS\s*Button)')

_GIGABYTES = _compile(r'(?<!\d)(\d+)\s*GB')
_MEMORY_KIT = _compile(r'(?<!\d)(\d{1,4})\s*GB\s*[x×*]\s*([1-9]\d?)(?!\d)')
_MODULE_COUNT = _compile(r'램개수\s*[:：]?\s*(\d+)\s*개')
_COUNT = _compile(r'\b(\d+)\s*개')
_MEMORY_SPEED = _compile(r'(\d{4,5})\s*(?:MHz|MT/s)')
_CAS_LATENCY = _compile(r'\bCL\s*(\d{2,3})\b')
_VOLTAGE = _compile(r'\b(1\.\d{1,2})\s*V\b')
# Every DDR5 chip corrects errors itself (on-die ECC, "온다이ECC"); that does not make it server memory.
_MEMORY_USAGE = _compile_choices(
    Server=r'서버용|server|(?<!온다이)(?<!온다이 )(?<!on-die )ECC|RDIMM', Laptop=r'노트북|laptop|SO[- ]?DIMM',
    Desktop=r'데스크탑|데스크톱|PC용|desktop|UDIMM')
_MEMORY_LABEL = _compile(r'(데스크탑용|데스크톱용|노트북용|서버용|PC용)')
_REGISTERED = _compile(r'(?<![a-z])(?:REG|RDIMM|registered)(?![a-z])')
# Sellers note which memory Core Ultra 200S (15th generation) cannot use, or only that one.
_NOT_FOR_CORE_ULTRA = _compile(r'코어\s*울트라\s*미지원|인텔\s*15세대[^/]{0,12}호환\s*불가')
_ONLY_FOR_CORE_ULTRA = _compile(r'인텔\s*15세대\s*전용|CUDIMM')
_COLORS = _compile_choices(White='white|화이트', Black='black|블랙', Silver='silver|실버', Red='red|레드')
_SPEC_COLOR = _compile(r'색상\s*:\s*([^/]+)')
_NO_LIGHTING = _compile(r'(?:LED|RGB)\s*[:：]?\s*(?:없음|미지원|미포함)|non[- ]?rgb')
_LIGHTING = _compile(r'\b(?:ARGB|RGB|LED)\b')

# Not the transfer rate in "SATA3(6Gb/s)".
_CAPACITY = _compile(r'\b(\d+(?:\.\d+)?)\s*(GB|TB)\b(?!/s)')
_DRIVE_INCHES = _compile(r'\b(2\.5|3\.5)\s*(?:인치|inch|형|["”])')
_SAS = _compile(r'\bSAS\b')
_SATA3 = _compile(r'\bSATA\s*(?:3|III|6)')
_M2 = _compile(r'M\.?2\b')
_M2_SIZE = _compile(r'\b(2230|2242|2260|2280|22110)\b')
_ADD_IN_CARD = _compile(r'\bAIC|HHHL\b')
_PCIE_X4 = _compile(r'PCI[- ]?e\s*(?:Gen)?\s*([345])(?:\.0)?\s*[x×]\s*4')
_NVME = _compile(r'NVMe')
_NVME_VERSION = _compile(r'NVMe\s*([12]\.\d)')
_NAND = _compile(r'\b(TLC|QLC|MLC|SLC)\b')
_NAND_STRUCTURE = _compile(r'\b([23]D)\s*(?:NAND|낸드)')
_NO_DRAM = _compile(r'DRAM\s*(?:미탑재|없음|리스|less)|DRAM[- ]?less')
_DRAM = _compile(r'DRAM\s*(?:탑재|캐시\s*있음)|DDR[34]\s*캐시')
_TRANSFER_SPEED = r'\s*(?:속도)?\s*[:：]?\s*(?:최대)?\s*([\d,.]+)\s*(GB/s|MB/s|M)(?=\b|/|\s|$)'
_READ_SPEED = _compile(r'(?:읽기|read)' + _TRANSFER_SPEED)
_WRITE_SPEED = _compile(r'(?:쓰기|write)' + _TRANSFER_SPEED)
_HDD_USAGE = _compile_choices(
    NAS=r'\bNAS(?:용|\b)', Surveillance='감시|녹화|surveillance', Enterprise='기업용|enterprise',
    Laptop='노트북|laptop', Desktop='데스크탑|데스크톱|PC용|desktop')
_RPM = _compile(r'([\d,]{4,6})\s*RPM')
_CACHE_SIZE = _compile(r'(?<!\d)(\d+)\s*MB\s*(?:캐시|cache)')
_CACHE_LABEL = _compile(r'(?:캐시|cache)\s*[:：]?\s*(\d+)\s*MB')
_SPEED_RANGES = (
    (1, 599, '600 미만'), (600, 2999, '600–2,999'), (3000, 6999, '3,000–6,999'),
    (7000, 9999, '7,000–9,999'), (10000, 999999, '10,000 이상'),
)

_WATT_RANGES = (
    (1, 499, '500W 미만'), (500, 599, '500–599W'), (600, 699, '600–699W'), (700, 799, '700–799W'),
    (800, 899, '800–899W'), (900, 999, '900–999W'), (1000, 1299, '1000–1299W'), (1300, 99999, '1300W 이상'),
)
_EFFICIENCY = _compile(r'80\s*(?:PLUS|\+)\s*([^/]+)')
_EFFICIENCY_GRADES = _compile_choices(
    Titanium='titanium|티타늄', Platinum='platinum|플래티넘|플래티늄', Gold='gold|골드', Silver='silver|실버',
    Bronze='bronze|브론즈', Standard='standard|스탠다드|스탠더드|white')
_CABLES = _compile_choices(
    Semi='semi|세미', Fixed=r'non[- ]?modular|고정|일체형', Full=r'full[- ]?modular|풀\s*모듈러')
_ATX_VERSION = _compile(r'ATX\s*(3\.[01]|2\.\d+)')
# The smaller kinds come first: "M-ATX(SFX)" is a power supply for small cases.
_PSU_FORMS = _compile_choices(**{
    'Server': r'서버용|리던던트|redundant|CRPS', 'SFX-L': r'SFX[- ]?L', 'SFX': r'SFX', 'TFX': r'TFX',
    'Flex-ATX': r'flex[- ]?ATX', 'ATX': r'ATX'})
_SMALL_PSU_FORMS = tuple((form, pattern) for form, pattern in _PSU_FORMS if form != 'ATX')
_PSU_KIND = _compile(r'(?:^|/)\s*([^/]{2,14}?)\s*파워\s*(?=/|$)')
_GPU_CONNECTORS = (('12V-2x6', _compile(r'12V[- ]?2[x×]6')), ('12VHPWR', _compile(r'12VHPWR')))
# A note about an earlier edition: "PCIe 8핀(6+2) 4개 → 3개로 변경".
_CHANGE_NOTE = _compile(r'변경|→|⇢|->')
_CABLE_16 = _compile(r'16\s*핀\s*\(\s*12\s*\+\s*4|16\s*\(\s*12\s*\+\s*4\s*\)\s*핀|12V[- ]?HPWR|12V[- ]?2[x×*]6')
_CABLE_8 = _compile(r'PCI[- ]?e[^/]*?(?:8\s*핀|6\s*\+\s*2)|6\s*\+\s*2\s*핀?\)?\s*PCI[- ]?e')
_CABLE_COUNT = _compile(r'(\d{1,2})\s*개|[x×]\s*(\d)(?!\d)')

# Boards that fit a case, largest first: "지원보드규격 : E-ATX , ATX (후면커넥터) , ITX" or "/ 표준-ATX / Micro-ATX /".
_CASE_BOARDS = _compile_choices(**{
    'E-ATX': r'(?:E|Extended)-?ATX', 'ATX': r'(?:표준-?)?ATX', 'M-ATX': r'(?:M|Micro)-?ATX',
    'Mini-ITX': r'(?:(?:M|Mini|미니|표준)[ -]?)?ITX'})
_CASE_LABEL_OR_NOTE = re.compile(r'^[^:]*:|\([^()]*\)')
_CASE_SIZE = _compile(r'(빅타워|미들타워|미니타워)')

_LICENSES = _compile_choices(**{
    '처음사용자용': r'처음\s*사용자용|\bFPP\b', 'DSP(COEM)': r'\b(?:DSP|COEM)\b', 'PKC': r'\bPKC\b', 'ESD': r'\bESD\b',
    '라이선스': r'라이[선센]스|\b(?:MLP|GGWA)\b'})

# What a graphics card needs: "전원 포트 : 16핀(12V2x6) x1", "8Pin x2", "파워커넥터 1 X 16 - pin".
_INPUT_LABEL = _compile(r'전원\s*포트|파워\s*커넥터|보조\s*전원|^\s*전원\s*\d')
_INPUT = _compile(r'(?<![+\d])(16|8|6)\s*-?\s*(?:핀|pin)(?:\s*\([^)]*\))?\s*(?:[x×]\s*(\d)|(\d)\s*개)?')
_INPUT_REVERSED = _compile(r'(\d)\s*[x×]\s*(16|8|6)\s*-?\s*(?:핀|pin)')
_BARE_INPUT = _compile(r'^\s*(?:16|8|6)\s*-?\s*(?:핀|pin)\b.{0,24}$')
_BOARD_WATT = _compile(r'(?:사용|소비)\s*전력\s*[:：]?\s*(?:최대)?\s*(\d{2,3}|1,?\d{3})(?:\.\d+)?\s*W|\bT[GB]P\s*[:：]?\s*(\d{2,3})\s*W')
# "정격파워 750W 이상", "권장파워 850W", and "/ 850W /", which one shop writes for the same.
_SYSTEM_WATT = _compile(r'(?:정격|권장)\s*(?:파워|전원|PSU)\s*[:：]?\s*(\d{3,4})\s*W|recommended\s*PSU\s*[:：]?\s*(\d{3,4})\s*W'
                        r'|(?:^|/)\s*(\d{3,4})\s*W\s*이상\s*(?=/|$)|(?:^|/)\s*([4-9]\d{2}|1\d{3})\s*W\s*(?=/|$)')
_EXTERNAL_GPU = _compile(r'외부\s*AC\s*전원|\bAI\s*BOX\b|\beGPU\b|gaming\s*box|외장\s*(?:그래픽\s*)?(?:박스|독|도킹)')


@dataclass(frozen=True)
class _Listing:
    """The name belongs to one SKU, while the spec can describe grouped variants."""

    fields: Dict[str, str]
    name: str
    spec: str
    text: str

    def field(self, name: str) -> str:
        return self.fields.get(name, '')


def _first(pattern: Pattern[str], text: str) -> str:
    match = pattern.search(text)
    return match.group(1) if match else ''


def _choose(choices, text: str) -> str:
    """Return the first value, in order of preference, whose pattern occurs."""
    return next((value for value, pattern in choices if pattern.search(text)), '')


def number(value: Any) -> float:
    try:
        parsed = float(str(value).replace(',', ''))
    except (ValueError, TypeError):
        return 0
    return parsed if math.isfinite(parsed) else 0


def _range_label(value: Any, ranges) -> str:
    return next((label for low, high, label in ranges if low <= number(value) <= high), '')


def _single_capacity(spec: str) -> Optional[int]:
    """Read a capacity in GB; several in one grouped description are ambiguous."""
    values = set(_CAPACITY.findall(spec))
    if len(values) != 1:
        return None
    amount, unit = next(iter(values))
    return int(float(amount) * (1000 if unit.upper() == 'TB' else 1))


def normalize_specs(item: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """Return the known specifications of one product."""
    source = tuple((field, str(item[field])[:MAX_FIELD_LENGTH])
                   for field in _SOURCE_FIELDS if item.get(field) not in (None, ''))
    return dict(_read_specs(kind, source))


@lru_cache(maxsize=24000)
def _read_specs(kind: str, source) -> Tuple[Tuple[str, Any], ...]:
    fields = {field: ' '.join(value.split()) for field, value in source}
    name = fields.get('product_name') or fields.get('name', '')
    spec = fields.get('spec_text', '')
    listing = _Listing(fields, name, spec, f'{name} / {spec}')
    try:
        specs = {'manufacturer': _manufacturer(listing), 'socket': _socket(listing),
                 'memory_type': _memory_types(listing)}
        read = _READERS.get(kind)
        if read:
            specs.update(read(listing, specs))
        return tuple((key, _plain(value)) for key, value in specs.items() if value not in ('', None, (), 0))
    except (ArithmeticError, ValueError):
        # One odd listing must not take the whole catalog down with it.
        logger.warning('Unreadable specifications: %.80s', name, exc_info=True)
        return ()


def _plain(value: Any) -> Any:
    return str(int(value)) if isinstance(value, (int, float)) and float(value).is_integer() else value


def _manufacturer(listing: _Listing) -> str:
    stated = listing.field('manufacturer')
    known = _choose(_BRANDS, f'{stated} {listing.name}')
    if known:
        return known
    bracketed = _BRACKETED_MAKER.match(listing.name)
    candidate = (stated or (bracketed.group(1) if bracketed else listing.field('brand'))).strip('[] ')
    return '' if candidate in _CHIP_MAKERS or _CHIPSET_NAME.fullmatch(candidate) else candidate


def _socket(listing: _Listing) -> str:
    raw = (_first(_SPEC_SOCKET, listing.spec) or _first(_KOREAN_SOCKET, listing.spec)
           or listing.field('socket') or listing.field('cpu_socket') or _first(_NAME_SOCKET, listing.name))
    socket = re.sub(r'[ -]', '', raw).upper()
    if socket.isdigit():
        socket = 'LGA' + socket
    return socket if _CANONICAL_SOCKET.fullmatch(socket) else ''


def _memory_types(listing: _Listing) -> Tuple[str, ...]:
    generations = _DDR_WORD.findall(listing.spec) or _DDR_WORD.findall(listing.name) or _DDR.findall(
        listing.field('memory_type') or listing.field('ram_type') or listing.field('type'))
    return tuple(dict.fromkeys('DDR' + generation for generation in generations))


def _platform(listing: _Listing, socket: str) -> str:
    if _AMD_SOCKET.match(socket):
        return 'AMD'
    if socket.startswith('LGA'):
        return 'Intel'
    if _AMD_NAME.search(listing.text):
        return 'AMD'
    return 'Intel' if _INTEL_NAME.search(listing.text) else ''


def _cpu_family(name: str) -> str:
    if _CORE_ULTRA.search(name):
        return 'Core Ultra'
    tier = _first(_CORE_I, name) or _first(_KOREAN_CORE_I, name)
    if tier:
        return 'Core i' + tier
    tier = _first(_RYZEN_TIER, name)
    return 'Ryzen ' + tier if tier else ''


def _cpu_generation(listing: _Listing) -> str:
    intel = _first(_INTEL_GENERATION, listing.text) or _first(_INTEL_MODEL_GENERATION, listing.name)
    if intel:
        return 'Intel ' + intel
    ryzen = _first(_RYZEN_GENERATION, listing.name)
    return f'Ryzen {ryzen}000' if ryzen else ''


def _cpu_watts(spec: str) -> Dict[str, int]:
    base, most = [], []
    for label, low, high in _CPU_WATTS.findall(spec):
        label = label.upper()
        if label not in ('PPT', 'MTP') or high:
            base.append(int(low))
        if label in ('PPT', 'MTP') or high:
            most.append(int(high or low))
    return {'tdp': base[0] if base else 0, 'max_watt': max(most, default=0)}


def _cpu_specs(listing: _Listing, common) -> Dict[str, Any]:
    return {
        **_cpu_watts(listing.spec),
        'platform': _platform(listing, common['socket']),
        'cpu_family': _cpu_family(listing.name),
        'generation': _cpu_generation(listing),
        'cores': _first(_CORES, listing.text) or listing.field('cores'),
        'threads': _first(_THREADS, listing.text) or listing.field('threads'),
    }


def _memory_limit(listing: _Listing) -> int:
    limits = [int(amount) * (1024 if unit.upper() == 'TB' else 1) for amount, unit in _MEMORY_LIMIT.findall(listing.spec)]
    return max(limits, default=0)


def _motherboard_specs(listing: _Listing, common) -> Dict[str, Any]:
    text = listing.text
    slot = _first(_PCIE_X16, text)
    slots = _MEMORY_SLOTS.search(listing.spec)
    # Apart from that, only a list of slots tells that there is none for a graphics card.
    no_slot = not _X16_SLOT.search(text) and (_THIN_BOARD.search(text) or _OTHER_SLOTS.search(listing.spec))
    return {
        'platform': _platform(listing, common['socket']),
        'chipset': listing.field('chipset') or chipset_in(listing.name) or _first(_BOARD_CHIPSET, text),
        'form_factor': _choose(_BOARD_FORMS, listing.field('form_factor') + ' / ' + text),
        'pcie_x16': f'PCIe {slot}.0 x16' if slot else '',
        'graphics_slot': 'no' if no_slot else '',
        'memory_slots': (slots[1] or slots[2]) if slots else '',
        'max_memory_gb': _memory_limit(listing),
        'module': 'SO-DIMM' if _LAPTOP_MEMORY.search(text) else '',
        'power_phases': _first(_POWER_PHASES, listing.spec),
        'cooled_power_stage': 'yes' if _COOLED_POWER_STAGE.search(listing.spec) else '',
        'bios_flashback': 'yes' if _BIOS_FLASHBACK.search(text) else '',
    }


def _power_inputs(listing: _Listing) -> str:
    """Return the power connectors of a graphics card, such as '16핀 x1' or '6핀 x1 + 8핀 x1'."""
    if _EXTERNAL_GPU.search(listing.text):
        return '외부 전원'
    for part in listing.spec.split('/'):
        labelled = _INPUT_LABEL.search(part)
        if not labelled and not _BARE_INPUT.match(part) or ' to ' in part:
            continue
        if labelled and '없음' in part:
            return '없음'
        found = ([(pins, count) for count, pins in _INPUT_REVERSED.findall(part)]
                 or [(pins, first or second or '1') for pins, first, second in _INPUT.findall(part)])
        if found:
            return ' + '.join(f'{pins}핀 x{count}' for pins, count in found)
    return ''


def _supply_connectors(listing: _Listing) -> str:
    """Return the connectors for graphics cards that a power supply lists, such as '16핀 x1 + 8핀 x3'."""
    counts: Dict[str, int] = {}
    for part in listing.spec.split('/'):
        if _CHANGE_NOTE.search(part):
            continue
        pins = '16' if _CABLE_16.search(part) else '8' if _CABLE_8.search(part) else ''
        if pins and pins not in counts:
            count = _CABLE_COUNT.search(re.sub(r'\([^)]*\)|12V[- ]?2[x×*]6', ' ', part))
            counts[pins] = int(count[1] or count[2]) if count else 1
    return ' + '.join(f'{pins}핀 x{counts[pins]}' for pins in ('16', '8') if pins in counts)


def _largest(pattern: Pattern[str], text: str) -> float:
    return max((number(value) for groups in pattern.findall(text)
                for value in (groups if isinstance(groups, tuple) else (groups,))), default=0)


def _gpu_specs(listing: _Listing, common) -> Dict[str, Any]:
    chip = gpu_search_metadata(listing.fields)
    maker = chip.get('manufacturer')
    return {
        'gpu_vendor': chip.get('vendor') or gpu_vendor(listing.name, listing.spec),
        'series': chip.get('series', ''),
        'chipset': chip.get('chipset', ''),
        'vram_gb': listing.field('vram') or _first(_GIGABYTES, listing.name),
        'manufacturer': _BRAND_BY_KEY.get(maker, maker.upper()) if maker else common['manufacturer'],
        'board_watt': _largest(_BOARD_WATT, listing.spec),
        'system_watt': _largest(_SYSTEM_WATT, listing.spec),
        'power_input': _power_inputs(listing),
    }


def _memory_size(listing: _Listing, stated_capacity) -> Dict[str, Any]:
    """Total capacity and, when it is stated, how many modules provide it."""
    kit = _MEMORY_KIT.search(listing.text)
    if kit:
        size, count = map(int, kit.groups())
        return {'capacity_gb': size * count, 'kit': f'{size}GB × {count}'}
    count = int(_first(_MODULE_COUNT, listing.spec) or _first(_COUNT, listing.spec) or 0)
    total = number(stated_capacity)
    if count and total and total % count == 0:
        return {'capacity_gb': stated_capacity, 'kit': f'{int(total / count)}GB × {count}'}
    return {'capacity_gb': stated_capacity}


def _lighting(listing: _Listing) -> str:
    stated = listing.field('led').lower()
    if _NO_LIGHTING.search(listing.text) or stated == 'false':
        return 'no'
    return 'yes' if _LIGHTING.search(listing.text) or stated == 'true' else ''


def _ram_specs(listing: _Listing, _common) -> Dict[str, Any]:
    named = parse_ram_metadata(listing.name)
    text = listing.text
    capacity = named.get('gb') or listing.field('gb') or _single_capacity(listing.spec)
    # The label of the shop counts before any word that comes up in the description.
    usage = _choose(_MEMORY_USAGE, _first(_MEMORY_LABEL, text)) or _choose(_MEMORY_USAGE, text)
    volts = number(_first(_VOLTAGE, text) or listing.field('voltage'))
    return {
        **_memory_size(listing, capacity),
        'speed': named.get('speed') or _first(_MEMORY_SPEED, text) or listing.field('speed'),
        'cl': _first(_CAS_LATENCY, text) or listing.field('cl'),
        'voltage': f'{volts:.2f}' if volts else '',
        'usage': usage,
        'module': 'SO-DIMM' if usage == 'Laptop' else 'RDIMM' if _REGISTERED.search(text) else '',
        'excluded_socket': 'LGA1851' if _NOT_FOR_CORE_ULTRA.search(text) else '',
        'only_socket': 'LGA1851' if _ONLY_FOR_CORE_ULTRA.search(listing.name) else '',
        'color': _choose(_COLORS, f'{listing.name} {listing.field("color")} {_first(_SPEC_COLOR, listing.spec)}'),
        'led': _lighting(listing),
    }


def _drive_specs(listing: _Listing) -> Dict[str, Any]:
    text = listing.text
    inches = _first(_DRIVE_INCHES, text)
    return {
        'capacity_gb': (capacity_mb_from_text(listing.name) or listing.field('capacity')
                        or _single_capacity(listing.name) or _single_capacity(listing.spec)),
        'form_factor': inches + '-inch' if inches else '',
        'interface': 'SAS' if _SAS.search(text) else 'SATA III' if _SATA3.search(text) else '',
    }


def _transfer_speed(pattern: Pattern[str], listing: _Listing, field: str) -> float:
    stated = number(listing.field(field))
    if stated:
        return stated
    match = pattern.search(listing.text)
    return number(match[1]) * (1000 if match[2].lower() == 'gb/s' else 1) if match else 0


def _ssd_specs(listing: _Listing, _common) -> Dict[str, Any]:
    text = listing.text
    specs = _drive_specs(listing)
    if _M2.search(text):
        specs['form_factor'] = f'M.2 {_first(_M2_SIZE, text)}'.strip()
    elif _ADD_IN_CARD.search(text):
        specs['form_factor'] = 'AIC'
    generation = _first(_PCIE_X4, text)
    if generation:
        specs['interface'] = f'PCIe {generation}.0 x4'
    read = _transfer_speed(_READ_SPEED, listing, 'read_speed')
    write = _transfer_speed(_WRITE_SPEED, listing, 'write_speed')
    return {
        **specs,
        'protocol': f'NVMe {_first(_NVME_VERSION, text)}'.strip() if _NVME.search(text) else '',
        'nand': _first(_NAND, text).upper(),
        'nand_structure': _first(_NAND_STRUCTURE, text).upper(),
        'dram': 'no' if _NO_DRAM.search(text) else 'yes' if _DRAM.search(text) else '',
        'read_speed': read, 'read_range': _range_label(read, _SPEED_RANGES),
        'write_speed': write, 'write_range': _range_label(write, _SPEED_RANGES),
    }


def _hdd_specs(listing: _Listing, _common) -> Dict[str, Any]:
    text = listing.text
    return {
        **_drive_specs(listing),
        'usage': _choose(_HDD_USAGE, text),
        'rpm': _first(_RPM, text).replace(',', '') or listing.field('rpm'),
        'cache_mb': _first(_CACHE_SIZE, text) or _first(_CACHE_LABEL, text),
    }


def _psu_specs(listing: _Listing, _common) -> Dict[str, Any]:
    text = listing.text
    watts = infer_psu_watt(listing.name, listing.spec) or listing.field('watt')
    certificate = (_first(_EFFICIENCY, listing.spec) or _first(_EFFICIENCY, listing.name)
                   or listing.field('rating'))
    return {
        'watt': watts, 'watt_range': _range_label(watts, _WATT_RANGES),
        'rating': _choose(_EFFICIENCY_GRADES, certificate),
        'modular': _choose(_CABLES, text) or listing.field('modular'),
        'atx_version': _first(_ATX_VERSION, text) or listing.field('atx_version'),
        # "ATX 파워" describes the product; a filter word further down can be wrong.
        'form_factor': (_choose(_SMALL_PSU_FORMS, listing.name) or _choose(_PSU_FORMS, _first(_PSU_KIND, listing.spec))
                        or _choose(_PSU_FORMS, text)),
        'connector': tuple(name for name, pattern in _GPU_CONNECTORS if pattern.search(text)),
        'gpu_cables': _supply_connectors(listing) or listing.field('gpu_cables'),
    }


def _case_boards(stated: str) -> Tuple[str, ...]:
    # "지원파워규격 : 표준-ATX" is the size of the power supply.
    sizes = {size.strip() for part in stated.split('/') if '파워' not in part
             for size in _CASE_LABEL_OR_NOTE.sub(' ', part).split(',')}
    return tuple(board for board, pattern in _CASE_BOARDS if any(pattern.fullmatch(size) for size in sizes))


def _case_specs(listing: _Listing, _common) -> Dict[str, Any]:
    boards = _case_boards(listing.spec or listing.field('form_factor'))
    return {
        'boards': boards, 'largest_board': boards[0] if boards else '',
        'size': _first(_CASE_SIZE, listing.text),
        # A description lists the colours of all variants; the name has the one that is sold.
        'color': _choose(_COLORS, listing.name),
    }


def _software_specs(listing: _Listing, _common) -> Dict[str, Any]:
    # The same holds for the licences of a program.
    return {'license': _choose(_LICENSES, listing.name)}


_READERS = {
    'cpu': _cpu_specs, 'mb': _motherboard_specs, 'gpu': _gpu_specs, 'ram': _ram_specs,
    'storage': _ssd_specs, 'hdd': _hdd_specs, 'psu': _psu_specs, 'case': _case_specs, 'software': _software_specs,
}


_COMPUTED_FROM_REFERENCE = ('performance_ref_id', 'performance_index', 'performance_metric', 'value_per_10000krw')


def stated_facts(item: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """Return the fields that decide which parts fit together, or what was asked for, as the listing states them."""
    name, spec = item.get('product_name') or item.get('name') or '', item.get('spec_text') or ''
    if kind == 'gpu':
        vendor = gpu_vendor(name, spec)
        return {'vendor': vendor} if vendor else {}
    specs = normalize_specs({'name': name, 'spec_text': spec}, kind)
    facts: Dict[str, Any] = {}
    if kind == 'psu':
        facts['watt'] = int(number(specs.get('watt')))
    elif kind == 'cpu':
        facts.update(infer_cpu_metadata(name))
        facts['socket'] = specs.get('socket') or facts.get('socket')
        facts['tdp'] = int(number(specs.get('tdp')))
    elif kind == 'mb':
        facts.update(infer_mb_metadata(name, spec))
        memory = specs.get('memory_type') or ()
        facts['socket'] = specs.get('socket') or facts.get('socket')
        facts['ram_type'] = facts.get('ram_type') or (memory[0] if len(memory) == 1 else '')
    elif kind == 'case':
        facts.update(form_factor=specs.get('largest_board'), color=specs.get('color'))
    return {field: value for field, value in facts.items() if value}


def _refer_again(item: Dict[str, Any], kind: str, name: Any) -> None:
    """Take over the performance of the right reference part: a 7900X is not a 7900, and the catalogue grows."""
    reference = reference_part(kind, name) or {}
    if not has_model(kind, name) or (item.get('performance_ref_id') or '') == reference.get('id', ''):
        return
    fields, memory = REFERENCE_FIELDS[kind], item.get('vram')
    for field in (*fields, *_COMPUTED_FROM_REFERENCE):
        item.pop(field, None)
    if memory:
        item['vram'] = memory  # Stated by the listing itself.
    item.update({field: reference[field] for field in fields if field in reference}, performance_ref_id=reference.get('id', ''))


def with_stated_facts(item: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """Read a stored product again: an earlier version of this program may have misread its listing.

    A wrong output, socket, memory or board size would pair parts that do not fit, and a Radeon
    kept as an NVIDIA card would be missing among the cards with an AMD chip.
    """
    if kind not in ('cpu', 'gpu', 'mb', 'psu', 'case'):
        return item
    corrected = dict(item)
    if kind == 'gpu':
        corrected.pop('vendor', None)
    if kind in ('cpu', 'gpu'):
        _refer_again(corrected, kind, item.get('product_name') or item.get('name'))
    facts = stated_facts(item, kind)
    if kind == 'psu' and 'watt' not in facts and re.search(rf"[~∼～-]\s*{item.get('watt')}\s*W", str(item.get('spec_text') or ''), re.I):
        corrected.pop('watt', None)  # The end of a filter range such as 800~1199W is not an output.
    corrected.update(facts)
    return corrected
