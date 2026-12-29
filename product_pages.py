"""Retail product pages: which exact product one shows, and fetching only that page."""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from downloads import download
from url_safety import retailer_url

# What each retailer's pages use when they do not declare a character set.
_DEFAULT_ENCODINGS = {'danawa': 'utf-8', 'compuzone': 'euc-kr'}
_HEADERS = {'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'ko-KR,ko;q=0.9', 'Accept': 'text/html'}


def product_page_key(value):
    """Identify the actual retailer SKU, independent of search/tracking parameters."""
    parsed = urlparse(retailer_url(value))
    params = parse_qs(parsed.query)
    if parsed.hostname == 'prod.danawa.com' and parsed.path.rstrip('/') == '/info':
        code = params.get('pcode', [''])[0]
        return ('danawa', code) if code.isdigit() else None
    if parsed.hostname in ('www.compuzone.co.kr', 'compuzone.co.kr') and parsed.path == '/product/product_detail.htm':
        code = params.get('ProductNo', [''])[0]
        return ('compuzone', code) if code.isdigit() else None
    return None


def product_page_url(value):
    """Return the link as HTTPS if it shows one exact product, otherwise ''."""
    return retailer_url(value) if product_page_key(value) else ''


def download_product_page(value, *, max_bytes, timeout, truncate=False):
    """Return the HTML of a product page; a redirect may not lead to another product."""
    key = product_page_key(value)
    if not key:
        raise ValueError('Not a product page of a supported retailer')

    def same_product(url):
        return product_page_url(url) if product_page_key(url) == key else ''

    page = download(value, allowed=same_product, headers=_HEADERS,
                    max_bytes=max_bytes, timeout=timeout, truncate=truncate)
    if page.headers.get_content_type() != 'text/html':
        raise ValueError('The product page is not HTML')
    return page.text(_DEFAULT_ENCODINGS[key[0]])
