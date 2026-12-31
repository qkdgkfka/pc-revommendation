"""Small preview card for one supported retailer product page."""
from __future__ import annotations

import json
import logging
from html import escape
from http.server import BaseHTTPRequestHandler
from typing import Dict
from urllib.parse import urlencode, urlparse

from .. import runtime as state
from ..common.url_safety import safe_external_url
from ..products.product_images import retailer_image_url
from ..products.product_import import fetch_product_page
from ..products.product_pages import product_page_url
from ..products.product_parsing import clean_visible_text
from .transport import send_bytes

logger = logging.getLogger(__name__)
_FETCH_TIMEOUT_SECONDS = 3
_CACHE_SECONDS = 900
_STYLE = """
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#fff;color:#10203f}
.wrap{width:100%;height:100%;padding:10px}
.card{border:1px solid #dbe5f5;border-radius:14px;overflow:hidden;box-shadow:0 10px 30px rgba(0,30,80,.14);background:#fff}
.img{height:132px;background:#eef4ff;display:flex;align-items:center;justify-content:center}
.img img{max-width:100%;max-height:132px;object-fit:contain;display:block}
.body{padding:10px 12px}
.domain{font-size:10px;font-weight:800;color:#0052cc;margin-bottom:5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.title{font-size:13px;font-weight:900;line-height:1.35;max-height:38px;overflow:hidden}
.desc{font-size:11px;color:#667799;line-height:1.35;max-height:30px;overflow:hidden;margin-top:5px}
.price{font-size:12px;font-weight:900;color:#0052cc;margin-top:7px}
.open{display:block;margin-top:8px;font-size:11px;font-weight:800;color:#0052cc;text-decoration:none}
"""


def _product_metadata(url: str) -> Dict[str, str]:
    product_url = product_page_url(url)
    if not product_url:
        return {}
    try:
        return state.PREVIEW_CACHE.get_or_compute(
            product_url, lambda: fetch_product_page(product_url, timeout=_FETCH_TIMEOUT_SECONDS),
            ttl=_CACHE_SECONDS, size=lambda value: len(json.dumps(value).encode('utf-8')))
    except (OSError, ValueError):
        logger.debug('Product preview unavailable', exc_info=True)
        return {}


def page_preview_meta(url: str, fallback_name: str = '', fallback_image: str = '') -> Dict[str, str]:
    target = safe_external_url(url)
    metadata = _product_metadata(target)
    parsed = urlparse(target)
    host = parsed.hostname or ''
    return {
        'url': target,
        'title': clean_visible_text(metadata.get('name') or fallback_name) or parsed.netloc or '미리보기',
        'description': clean_visible_text(metadata.get('spec_text'))[:400],
        'image_url': retailer_image_url(metadata.get('image_url')) or retailer_image_url(fallback_image),
        'domain': host[4:] if host.startswith('www.') else host,
    }


def _optional_block(css_class: str, text: str) -> str:
    return f'<div class="{css_class}">{escape(text)}</div>' if text else ''


def render_preview(meta: Dict[str, str], price: str) -> str:
    image = meta['image_url'] or '/api/part-image?' + urlencode({'name': meta['title']})
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<style>{_STYLE}</style></head><body><div class="wrap"><div class="card">
<div class="img"><img src="{escape(image)}" alt=""/></div><div class="body">
<div class="domain">{escape(meta['domain'] or 'preview')}</div>
<div class="title">{escape(meta['title'])}</div>
{_optional_block('desc', meta['description'])}
{_optional_block('price', price)}
<a class="open" href="{escape(meta['url'] or '#')}" target="_blank" rel="noopener noreferrer">상품 페이지 열기</a>
</div></div></div></body></html>"""


def send_page_preview(handler: BaseHTTPRequestHandler, params: Dict[str, str]) -> None:
    meta = page_preview_meta(params.get('url') or '', params.get('name') or '', params.get('image') or '')
    html = render_preview(meta, clean_visible_text(params.get('price') or ''))
    send_bytes(handler, 200, html.encode('utf-8'), 'text/html; charset=utf-8')
