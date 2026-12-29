"""Dependency-free text, price and model primitives for product parsers.

Callers choose their preprocessing before extracting model tokens: the offline
crawler preserves retail text, while runtime metadata removes marketing words.
"""
from __future__ import annotations

import re
from html import unescape
from typing import Any, Iterator, Match, Optional, Pattern, Tuple


PRODUCT_MARKETING_TERMS = (
    "geforce", "radeon", "graphics", "graphic", "series", "desktop", "(tm)", "(r)", "processor",
)
PRODUCT_VARIANT_TOKENS = frozenset({"super", "ti", "xtx", "xt", "gre", "x3d", "kf", "f", "k", "u"})
_MODEL_PATTERNS = (
    r"\b(?:rtx|gtx|rx)\s*\d{3,5}\b",
    r"\bultra\s*[3579]?\s*\d{3}[a-z]*\b",
    r"\bi[3579][-\s]?\d{4,5}[a-z]*\b",
    r"\b(?:a|b|h|x|z)\d{3,4}\b",
    r"\bddr[45]\b",
    r"\b\d+\s*(?:gb|tb|w)\b",
    r"\b\d{4,5}x3d\b",
    r"\b\d{3}[a-z]\b",
    r"\b\d{4,5}[a-z]{0,3}\b",
)
# Python refuses to convert numbers of thousands of digits; no price has this many.
MAX_PRICE_DIGITS = 15
_UNFINISHED_TAG = re.compile(r"<(?!!)(?![^<>]*>)")


def normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def normalize_text(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def clean_visible_text(value: Any) -> str:
    return normalize_whitespace(unescape(str(value or "")))


def strip_html_tags(value: str) -> str:
    """Replace every tag with a space; the time grows only linearly with hostile text."""
    text = value or ""
    kept, position = [], 0
    start = text.find("<")
    while start >= 0:
        end = text.find(">", start + 1)
        if end < 0:
            break
        if end > start + 1:  # "<>" is text.
            kept += (text[position:start], " ")
            position = end + 1
        start = text.find("<", max(position, start + 1))
    kept.append(text[position:])
    return "".join(kept)


def complete_tags(html: str) -> str:
    """Escape each "<" that no ">" closes, so that patterns stay within one tag."""
    return _UNFINISHED_TAG.sub("&lt;", html)


def elements(opening: Pattern[str], closing: str, html: str) -> Iterator[Tuple[Match[str], str]]:
    """Yield (opening tag, content) of each element.

    One pattern for "opening, anything, closing" would rescan the rest of the
    page for every opening tag that is never closed.
    """
    end_tag = re.compile(re.escape(closing), re.I)
    match = opening.search(html)
    while match:
        end = end_tag.search(html, match.end())
        if not end:
            return
        yield match, html[match.end():end.start()]
        match = opening.search(html, end.end())


def element_content(opening: Pattern[str], closing: str, html: str, default: str = "") -> str:
    """Return the content of the first matching element, or the default without one."""
    return next((content for _tag, content in elements(opening, closing, html)), default)


def strip_html(value: str) -> str:
    return clean_visible_text(strip_html_tags(value))


def remove_product_marketing_terms(text: str) -> str:
    for token in PRODUCT_MARKETING_TERMS:
        text = text.replace(token, "")
    return text


def canonical_name(value: Any) -> str:
    # Preserve runtime's legacy spacing after removing adjacent marketing words.
    return remove_product_marketing_terms(normalize_text(value)).replace("  ", " ").strip()


def parse_price_value(text: Any) -> Optional[int]:
    digits = re.sub(r"[^\d]", "", str(text or ""))
    if not digits or len(digits) > MAX_PRICE_DIGITS:
        return None
    value = int(digits)
    return value if value >= 1000 else None


def model_tokens_from_text(text: str) -> set:
    found = []
    for pattern in _MODEL_PATTERNS:
        found.extend(re.findall(pattern, text))
    return {re.sub(r"[^a-z0-9]", "", token) for token in found}
