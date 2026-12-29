"""Product details from a retailer's page, and locally confirmed products."""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from threading import RLock
from urllib.parse import urljoin
import json
import re

from product_images import retailer_image_url
from product_pages import download_product_page, product_page_url


IMPORT_PATH = Path(__file__).resolve().parent / "data" / "imported_products.json"
_lock = RLock()


class ProductPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.title = ""
        self.text = []
        self.jsonld = []
        self._capture = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").lower()
            if key and attrs.get("content"):
                self.meta[key] = unescape(attrs["content"]).strip()
        if tag == "title":
            self._capture = "title"
        elif tag == "script" and attrs.get("type", "").lower() == "application/ld+json":
            self._capture = "jsonld"
        elif tag in ("script", "style"):
            self._capture = "skip"

    def handle_endtag(self, tag):
        if tag in ("title", "script", "style"):
            self._capture = ""

    def handle_data(self, data):
        if self._capture == "title":
            self.title += data
        elif self._capture == "jsonld":
            self.jsonld.append(data)
        elif not self._capture:
            value = " ".join(data.split())
            if value and len(value) < 300:
                self.text.append(value)


def _jsonld_product(chunks):
    def walk(value):
        if isinstance(value, list):
            for item in value:
                yield from walk(item)
        elif isinstance(value, dict):
            if str(value.get("@type", "")).lower() == "product":
                yield value
            for child in value.values():
                if isinstance(child, (list, dict)):
                    yield from walk(child)
    for chunk in chunks:
        try:
            return next(walk(json.loads(chunk)))
        except (ValueError, StopIteration, RecursionError):
            continue
    return {}


def parse_product_page(html, url):
    parser = ProductPageParser()
    parser.feed(html)
    structured = _jsonld_product(parser.jsonld)
    offers = structured.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        offers = {}
    image = structured.get("image") or parser.meta.get("og:image") or parser.meta.get("twitter:image") or ""
    if isinstance(image, list):
        image = image[0] if image else ""
    if isinstance(image, dict):
        image = image.get("url", "")
    image = retailer_image_url(urljoin(url, str(image))) if image else ""
    brand = structured.get("brand") or ""
    if isinstance(brand, dict):
        brand = brand.get("name", "")
    title = structured.get("name") or parser.meta.get("og:title") or parser.title
    title = re.sub(r"\s+", " ", unescape(str(title))).strip()
    price = offers.get("price") or parser.meta.get("product:price:amount") or parser.meta.get("og:price:amount")
    try:
        price = int(float(str(price).replace(",", "")))
    except (ValueError, OverflowError):
        price = 0
    description = structured.get("description") or parser.meta.get("og:description") or ""
    spec = re.sub(r"\s+", " ", unescape(str(description) + " " + " ".join(parser.text[:180])))[:2500]
    return {"name": title, "brand": str(brand).strip(), "price": price if 1000 <= price <= 20_000_000 else 0,
            "image_url": image, "spec_text": spec, "url": url}


def fetch_product_page(value, timeout=6):
    return parse_product_page(
        download_product_page(value, timeout=timeout, max_bytes=2_000_000), product_page_url(value))


def imported_products(part_type=None):
    with _lock:
        try:
            payload = json.loads(IMPORT_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {} if part_type is None else []
    products = payload.get("products", {})
    if not isinstance(products, dict):
        return {} if part_type is None else []
    return products if part_type is None else list(products.get(part_type, []))
