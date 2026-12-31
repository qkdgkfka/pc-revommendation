"""Downloads from other hosts, limited in destination, time and size.

The hosts are known, but their answers are not trusted: a redirect must stay
within what the caller allows, one deadline covers the whole exchange, and the
size is limited while reading rather than afterwards.
"""
from __future__ import annotations

import codecs
import io
import socket
import ssl
import time
from dataclasses import dataclass
from email.message import Message
from functools import lru_cache, partial
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection
from typing import Callable, Mapping, Optional
from urllib.request import HTTPHandler, HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from .bounded_io import BoundedReader
from .url_safety import https_url

# Room for the status line, headers and chunk framing around the content.
_PROTOCOL_BYTES = 256 * 1024
# Python also registers codecs that are not character sets of web pages, some
# of them slow enough on large input to stall the server.
_TEXT_ENCODINGS = frozenset({'utf-8', 'euc_kr', 'cp949', 'iso8859-1', 'cp1252', 'ascii'})


@dataclass(frozen=True)
class Download:
    data: bytes
    headers: Message

    def text(self, default='utf-8'):
        """Decode with the declared character set, or the default without a usable one."""
        try:
            declared = codecs.lookup(self.headers.get_content_charset() or default).name
        except (LookupError, ValueError):
            declared = ''
        return self.data.decode(declared if declared in _TEXT_ENCODINGS else default, errors='replace')


class AllowedRedirects(HTTPRedirectHandler):
    """Follow a redirect only to an address the caller allows."""

    # urllib does not follow 308 before Python 3.11.
    http_error_308 = HTTPRedirectHandler.http_error_307

    def __init__(self, allowed):
        self._allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = self._allowed(newurl)
        if not target:
            raise ValueError('Redirected to an address that is not allowed')
        return super().redirect_request(req, fp, 307 if code == 308 else code, msg, headers, target)


class _BoundedConnections(HTTPHandler, HTTPSHandler):
    """Let every connection of one download share its deadline."""

    def __init__(self, deadline, max_bytes):
        super().__init__(context=_tls_context())
        self._deadline = deadline
        self._max_bytes = max_bytes

    def http_open(self, req):
        return self.do_open(partial(self._connection, HTTPConnection), req)

    def https_open(self, req):
        return self.do_open(partial(self._connection, HTTPSConnection), req, context=_tls_context())

    def _connection(self, connection_class, host, **options):
        options['timeout'] = self._deadline - time.monotonic()
        if options['timeout'] <= 0:
            raise socket.timeout('no time left for another connection')
        connection = connection_class(host, **options)
        connection.response_class = self._response
        return connection

    def _response(self, sock, *args, **options):
        response = HTTPResponse(sock, *args, **options)
        response.fp = io.BufferedReader(
            BoundedReader(response.fp.detach(), sock, self._deadline, self._max_bytes))
        return response


@lru_cache(maxsize=None)
def _tls_context():
    return ssl.create_default_context()  # Reading the system certificates takes a while.


def download(url: str, *, allowed: Callable[[str], str], max_bytes: int, timeout: float,
             headers: Optional[Mapping[str, str]] = None, truncate: bool = False) -> Download:
    """Fetch one address. `allowed` returns the address to use, or '' to refuse it.

    Raises OSError or ValueError. Content above max_bytes is an error, unless
    its beginning is all the caller needs (truncate).
    """
    target = allowed(url)
    if not target:
        raise ValueError('Address is not allowed')
    opener = build_opener(
        AllowedRedirects(allowed),
        _BoundedConnections(time.monotonic() + timeout, max_bytes + _PROTOCOL_BYTES))
    try:
        with opener.open(Request(target, headers=dict(headers or {}))) as response:
            data = response.read(max_bytes if truncate else max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError('Content is larger than expected')
            if response.length and not truncate:
                raise OSError('The connection ended before the content did')
            return Download(data, response.headers)
    except HTTPException as error:
        raise OSError('The host sent an invalid HTTP response') from error


def download_source(url: str, *, headers: Optional[Mapping[str, str]] = None,
                    max_bytes: int = 8_000_000, timeout: float = 30) -> Download:
    """Fetch data for an offline refresh tool, from any host but only over HTTPS."""
    return download(url, allowed=https_url, max_bytes=max_bytes, timeout=timeout,
                    headers=headers or {'User-Agent': 'Mozilla/5.0'})
