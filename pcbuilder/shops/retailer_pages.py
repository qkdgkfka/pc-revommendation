"""Read the products that one page of a retailer's product list shows.

Each option of a product (a capacity, a kind of package) has its own code and
price at the shop, so each becomes an entry of its own: mixing the lowest price
of a group with another option's capacity would misprice a build. The entries
hold what the page says; whether one is a usable part is for the caller to check.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
import re
from typing import Dict, Iterable, Iterator, List, Optional, Pattern, Tuple
from urllib.parse import parse_qsl, urljoin, urlsplit

from ..common.markup import Element, opening_tag, read_all
from ..products.product_parsing import parse_price_value

MAX_NAME_LENGTH = 300
MAX_SPEC_LENGTH = 2_000
MAX_OPTIONS = 100
# Several times what a page of either shop lists.
MAX_ENTRIES = 200
COMPUZONE_BASE_URL = 'https://www.compuzone.co.kr/product/'

_DANAWA_CARD = opening_tag('li', 'data-product-seq', r'\d')
_OLDER_DANAWA_ITEM = opening_tag('li', '(?:id|class)', '''(?:productItem|[^"'<>]*prod_item)''')
_OLDER_DANAWA_FEATURE = opening_tag('div', 'class', '''[^"'<>]*prod_main_info''')
_COMPUZONE_ROW = opening_tag('li', 'id', r'li-pno-\d')

_OPTION_PRICE = re.compile(r'([\d,]{1,20})\s*원')
_ANY_PRICE = re.compile(r'(?<!\d)(\d[\d,]{3,20})\s*원')
_PRICE_PER_UNIT = re.compile(r'\d[\d,]{0,20}원/.*$')
_PLACEHOLDER_IMAGE = re.compile('noimg|no_img|nodata|noimage', re.I)
_SOLD_OUT = re.compile('soldout|sold_out|stock_none', re.I)

_LATER_PAGES = (re.compile(r'''onclick=["']paging\((\d{1,6})\)''', re.I),
                re.compile(r'''aria-label=["']페이지\s{1,9}(\d{1,6})["']'''))
_NEXT_PAGE_GROUP = re.compile(r'''<button\b(?![^<>]*\bdisabled(?:\s|=|/?>))(?=[^<>]*\baria-label=["']다음 페이지 그룹["'])''', re.I)
_MERCHANT_LINK = re.compile(r'''<a\b[^<>]*\bhref=["']https://prod\.danawa\.com/bridge/go_link_goods\.php\?''', re.I)


@dataclass(frozen=True)
class ListedProduct:
    code: str
    name: str
    price: int
    url: str
    category: str
    image_url: str
    spec_text: str
    rank: int


@dataclass(frozen=True)
class ProductPage:
    products: List[ListedProduct]
    recognized: bool  # An error or blocking page is not an empty list of products.
    has_more: bool


def read_danawa_page(html: str, url: str, *, page: int = 1, limit: int = 40) -> ProductPage:
    cards = _entries(html, _DANAWA_CARD)
    older = _older_danawa_items(html)
    products = [product for rank, card in enumerate(cards, 1) for product in _card_options(card, url, rank)]
    products += [product for rank, item in enumerate(older, 1) for product in _older_options(item, url, rank)]
    entries = len(cards) + len(older)
    return ProductPage(
        products,
        recognized=bool(entries) or 'productListArea' in html or '검색결과가 없습니다' in html or _lists_merchants(html),
        has_more=entries >= limit or _links_to_later_page(html, page),
    )


def read_compuzone_page(html: str, *, limit: int = 20) -> ProductPage:
    rows = _entries(html, _COMPUZONE_ROW)
    products = (_compuzone_product(row, rank) for rank, row in enumerate(rows, 1))
    return ProductPage(
        [product for product in products if product],
        recognized=bool(rows) or '상품이 없습니다' in html or 'IsMaxPageing' in html,
        has_more=len(rows) >= limit,
    )


def _entries(html: str, opening: Pattern) -> List[Element]:
    return list(islice(read_all(html, opening), MAX_ENTRIES))


def _card_options(card: Element, page_url: str, rank: int) -> Iterator[ListedProduct]:
    """Read one product card of the current Danawa site."""
    images = list(card.inside('img'))
    title = next((link.text() for link in card.inside('a')
                  if link.parent.tag == 'p' and 'prod.danawa.com/info/' in link.attribute('href')), '')
    name = title or (images[0].attribute('alt').strip() if images else '')
    if not name:
        return
    labels = _labels_by_row(card)
    category = next((text for text in (part.text() for part in card.inside('dl')) if '상품분류' in text), '')
    image_url = _image_url(images, ('data-src', 'src'), page_url)
    spec_text = card.text()[:MAX_SPEC_LENGTH]
    for link, price in islice(_priced_links(card), MAX_OPTIONS):
        url = link.attribute('href')
        code = _query(url).get('pcode', '')
        label = _label_beside(link, labels)
        if code.isdigit() and label is not None:
            yield ListedProduct(code, _with_label(name, label), price, urljoin(page_url, url),
                                category, image_url, spec_text, rank)


def _priced_links(card: Element) -> Iterator[Tuple[Element, int]]:
    for link in card.inside('a'):
        match = _OPTION_PRICE.fullmatch(link.text())
        price = parse_price_value(match.group(1)) if match else None
        if price:
            yield link, price


def _labels_by_row(card: Element) -> Dict[Element, Optional[Element]]:
    """Map the elements around each option label to that label, or to None if they hold several.

    A list entry is never crossed, so an option without a label of its own
    cannot take one, and with it another capacity, from the option next to it.
    """
    rows: Dict[Element, Optional[Element]] = {}
    for label in card.inside('span'):
        if not label.has_class('truncate'):
            continue
        row = label.parent
        while row.tag not in ('ul', 'li') and rows.get(row, label) is not None:
            rows[row] = None if row in rows else label
            row = row.parent
    return rows


def _label_beside(link: Element, labels: Dict[Element, Optional[Element]]) -> Optional[str]:
    """Return the label that shares the price's row, or None if that is not certain."""
    row = link.parent
    while row.tag not in ('ul', 'li'):
        if row in labels:
            label = labels[row]
            return label.text() if label else None
        row = row.parent
    return None


def _older_danawa_items(html: str) -> List[Element]:
    if 'prod_item' not in html and 'productItem' not in html and 'prod_main_info' not in html:
        return []
    return _entries(html, _OLDER_DANAWA_ITEM) or _entries(html, _OLDER_DANAWA_FEATURE)


def _older_options(item: Element, page_url: str, rank: int) -> Iterator[ListedProduct]:
    """Read one entry of the older Danawa layout, which lists a product's options below it."""
    images = list(item.inside('img'))
    link = _link(item.first('p', 'prod_name') or item)
    name = (link.text(' ') if link else '') or (images[0].attribute('alt').strip() if images else '')
    category = _input_value(item, 'productItem_categoryInfo_')
    image_url = _image_url(images, ('data-original', 'data-src', 'src'), page_url)
    specification = item.first('div', 'spec_list')
    spec_text = specification.text(' ')[:MAX_SPEC_LENGTH] if specification else ''
    order = item.attribute('data-product-order')
    rank = int(order) if order.isdigit() and len(order) < 9 else rank

    options = [option for option in item.inside('li') if option.attribute('id').startswith('productInfoDetail_')]
    if options:
        found = (_older_option(option) for option in options[:MAX_OPTIONS])
    else:
        price = parse_price_value(_input_value(item, 'min_price_')) or _price_in(item.first('p', 'price_sect') or item)
        found = iter([('', price, link.attribute('href') if link else '')])
    for label, price, url in found:
        code = _query(url).get('pcode', '')
        if code.isdigit() and price:
            yield ListedProduct(code, _with_label(name, label), price, urljoin(page_url, url),
                                category, image_url, spec_text, rank)


def _older_option(option: Element) -> Tuple[str, Optional[int], str]:
    """Return the label, price and link of one option."""
    price_area, label_area = option.first('p', 'price_sect'), option.first('p', 'memory_sect')
    link = _link(price_area) if price_area else None
    if not link:
        return '', None, ''
    label = label_area.first('span', 'text') if label_area else None
    return _PRICE_PER_UNIT.sub('', label.text(' ')).strip() if label else '', _price_in(link), link.attribute('href')


def _compuzone_product(row: Element, rank: int) -> Optional[ListedProduct]:
    link, price_tag = row.first('a', 'prdTxt'), row.first('div', 'prd_price')
    # The public price excludes discounts for one card or for members only.
    price = parse_price_value(price_tag.attribute('data-price')) if price_tag else None
    if not link or not price or any(_SOLD_OUT.search(part.attribute('class')) for part in row.inside()):
        return None
    url = urljoin(COMPUZONE_BASE_URL, link.attribute('href'))
    query = _query(url)
    photo, specification = row.first('a', 'prd_info_main_img'), row.first('div', 'prd_subTxt')
    return ListedProduct(
        code=query.get('ProductNo', ''),
        name=link.text(' ')[:MAX_NAME_LENGTH],
        price=price,
        url=url,
        category=query.get('MediumDivNo', ''),
        image_url=_image_url(photo.inside('img'), ('data-original', 'data-src', 'src'), url) if photo else '',
        spec_text=specification.text(' ')[:MAX_SPEC_LENGTH] if specification else '',
        rank=rank,
    )


def _link(area: Element) -> Optional[Element]:
    return next((link for link in area.inside('a') if link.attribute('href')), None)


def _input_value(area: Element, id_prefix: str) -> str:
    return next((part.attribute('value').strip() for part in area.inside('input')
                 if part.attribute('id').startswith(id_prefix)), '')


def _price_in(area: Element) -> Optional[int]:
    match = _ANY_PRICE.search(area.text())
    return parse_price_value(match.group(1)) if match else None


def _with_label(name: str, label: str) -> str:
    return (f'{name} ({label})' if label and label not in name else name)[:MAX_NAME_LENGTH]


def _query(url: str) -> Dict[str, str]:
    try:
        return dict(parse_qsl(urlsplit(url).query))
    except ValueError:
        return {}


def _image_url(images: Iterable[Element], attributes: Tuple[str, ...], page_url: str) -> str:
    """Return the first real photo; a page that loads photos late names them in its own attributes."""
    images = list(images)
    for attribute in attributes:
        for image in images:
            source = image.attribute(attribute).strip()
            if source and not source.startswith('data:') and not _PLACEHOLDER_IMAGE.search(source):
                url = urljoin(page_url, source)
                if url.startswith(('https://', 'http://')):
                    return url
    return ''


def _links_to_later_page(html: str, page: int) -> bool:
    return bool(_NEXT_PAGE_GROUP.search(html)) or any(
        int(number) > page for pattern in _LATER_PAGES for number in pattern.findall(html))


def _lists_merchants(html: str) -> bool:
    """Recognise search results that link only to shops, without products of the catalogue."""
    return 'searchProductArea' in html and bool(_MERCHANT_LINK.search(html))
