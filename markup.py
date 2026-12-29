"""A small HTML reader whose cost stays proportional to the page, however broken it is.

Retail pages are untrusted, up to 8 MB long, and read while a visitor waits.
One unambiguous pattern divides them into tags and text, so hostile markup
costs no more than ordinary markup of the same length. Nothing is executed.
"""
from __future__ import annotations

from html import unescape
import re
from typing import Iterator, List, Optional, Pattern

MAX_DEPTH = 100

# As in a browser, a quote opens a value only right after `=`: shops do leave
# stray ones behind. Each repeated part starts with a character that its
# neighbours cannot hold, so a tag that is never closed fails at once instead
# of trying other divisions.
_TAG = re.compile(
    r'''<(/?)([a-z][\w:-]*)(?![\w:-])([^<>=]*(?:=(?:\s*"[^"]*"|\s*'[^']*'|(?!\s*["']))[^<>=]*){0,60})>''', re.I)
_ATTRIBUTE = re.compile(r'''([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>][^\s<>]*)))?''')
_VOID_TAGS = frozenset({'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
                        'link', 'meta', 'param', 'source', 'track', 'wbr'})


class Element:
    """One element of a fragment, and through `inside` every element within it."""

    __slots__ = ('tag', 'parent', '_markup', '_elements', '_texts', '_first', '_end', '_text_start', '_text_end')

    def __init__(self, tag: str, markup: str, parent: Optional[Element], elements: List[Element], texts: List[str]):
        self.tag = tag
        self.parent = parent
        self._markup = markup
        # Shared by the whole fragment and in document order, so that a range
        # of each describes what this element contains.
        self._elements = elements
        self._texts = texts
        self._first = self._end = len(elements) + 1
        self._text_start = self._text_end = len(texts)

    def _close(self) -> None:
        self._end = len(self._elements)
        self._text_end = len(self._texts)

    def text(self, separator: str = '') -> str:
        """Return the visible text, with the separator wherever a tag divides it."""
        return ' '.join(unescape(separator.join(self._texts[self._text_start:self._text_end])).split())

    def attribute(self, name: str) -> str:
        """Return the value of an attribute, or '' without one."""
        if name not in self._markup.lower():
            return ''
        for match in _ATTRIBUTE.finditer(self._markup):
            if match.group(1).lower() == name:
                return unescape(match.group(2) or match.group(3) or match.group(4) or '')
        return ''

    def has_class(self, name: str) -> bool:
        return name in self._markup and name in self.attribute('class').split()

    def inside(self, *tags: str) -> Iterator[Element]:
        """Yield the elements within this one in document order, only those with one of the tags if any is given."""
        for index in range(self._first, self._end):
            element = self._elements[index]
            if not tags or element.tag in tags:
                yield element

    def first(self, tag: str, class_name: str = '') -> Optional[Element]:
        return next((element for element in self.inside(tag)
                     if not class_name or element.has_class(class_name)), None)


def opening_tag(tag: str, attribute: str, value: str) -> Pattern[str]:
    """Match the start tags whose attribute begins with the value, a regular expression."""
    return re.compile(rf'''<{tag}\b(?=[^<>]*\s{attribute}=["']{value})''', re.I)


def read_all(html: str, opening: Pattern[str]) -> Iterator[Element]:
    """Yield the element of each matching start tag.

    One ends where the next begins at the latest: what an unclosed element
    lacks is never taken from its neighbour.
    """
    starts = [match.start() for match in opening.finditer(html)]
    for start, end in zip(starts, starts[1:] + [len(html)]):
        yield read_element(html[start:end])


def read_element(html: str) -> Element:
    """Read the element that starts the fragment. Raises ValueError if it is nested too deeply."""
    html = _without_comments(html)
    elements: List[Element] = []
    texts: List[str] = []
    unclosed: List[Element] = []
    position = 0
    for match in _TAG.finditer(html):
        closing, tag, markup = match.groups()
        if match.start() > position:
            texts.append(html[position:match.start()])
        position = match.end()
        tag = tag.lower()
        if closing:
            _close_up_to(tag, unclosed)
            if not unclosed:
                break
            continue
        element = Element(tag, markup, unclosed[-1] if unclosed else None, elements, texts)
        elements.append(element)
        if tag in _VOID_TAGS or markup.endswith('/'):
            continue
        if len(unclosed) == MAX_DEPTH:
            raise ValueError('The page nests its elements too deeply')
        unclosed.append(element)
    if unclosed:
        texts.append(html[position:])
    for element in unclosed:
        element._close()
    if not elements:
        raise ValueError('The fragment holds no element')
    return elements[0]


def _close_up_to(tag: str, unclosed: List[Element]) -> None:
    """Close the innermost element with this tag and all within it; ignore a stray end tag."""
    for index in range(len(unclosed) - 1, -1, -1):
        if unclosed[index].tag == tag:
            for element in unclosed[index:]:
                element._close()
            del unclosed[index:]
            return


def _without_comments(html: str) -> str:
    kept, position = [], 0
    while True:
        start = html.find('<!--', position)
        end = html.find('-->', start + 4) if start >= 0 else -1
        if end < 0:
            kept.append(html[position:])
            return ''.join(kept)
        kept.append(html[position:start])
        position = end + 3
