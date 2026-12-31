"""HTTP responses: security headers, compression, validators and confined static files."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import zlib
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import unquote

from .. import runtime as state
from ..common.cache import MemoryCache
from ..common.files import file_stamp

JSON_TYPE = 'application/json; charset=utf-8'
SECURITY_HEADERS = {
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'SAMEORIGIN',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Resource-Policy': 'same-origin',
    'Permissions-Policy': 'camera=(), geolocation=(), microphone=(), payment=(), usb=()',
    'Content-Security-Policy': (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; font-src 'self'; connect-src 'self'; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"),
}
_TEXT_TYPE = 'text/plain; charset=utf-8'
_CONTENT_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': JSON_TYPE,
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.svg': 'image/svg+xml',
    '.ico': 'image/x-icon',
    '.woff2': 'font/woff2',
    '.txt': _TEXT_TYPE,
}
_COMPRESSIBLE = ('text/', 'application/javascript', 'application/json', 'image/svg+xml')
_COMPRESS_FROM_BYTES = 512  # A smaller body hardly shrinks.
# The build puts a hash of the content in these names, so they never change.
_HASHED_ASSET = re.compile(r'/assets/.*-[A-Za-z0-9_-]{8,}\.[A-Za-z0-9.]+')
_BUILD_MISSING = b'Frontend build missing. Run npm ci and npm run build, then start the server again.'
_static_cache = MemoryCache(max_entries=128, max_bytes=32 * 1024 * 1024)


@dataclass(frozen=True)
class Document:
    """A response body with its optional gzip form and its validator."""

    raw: bytes
    compressed: Optional[bytes]
    etag: str

    @property
    def size(self):
        return len(self.raw) + len(self.compressed or b'')


def prepare_document(raw: bytes, compressed: Optional[bytes] = None) -> Document:
    # A weak validator covers the same document in either content encoding.
    return Document(raw, compressed, 'W/"' + hashlib.sha256(raw).hexdigest() + '"')


def compress(raw: bytes) -> Optional[bytes]:
    return gzip.compress(raw, compresslevel=6, mtime=0) if len(raw) >= _COMPRESS_FROM_BYTES else None


def _request_header(handler, name):
    """Return a request header; a request that could not be parsed has none."""
    return (getattr(handler, 'headers', None) or {}).get(name) or ''


def _accepts_gzip(handler):
    qualities = {}
    for item in _request_header(handler, 'Accept-Encoding').lower().split(','):
        name, *parameters = (piece.strip() for piece in item.split(';'))
        quality = 1.0
        for parameter in parameters:
            if parameter.startswith('q='):
                try:
                    quality = float(parameter[2:])
                except ValueError:
                    quality = 0
        qualities[name] = quality
    return qualities.get('gzip', qualities.get('*', 0)) > 0


def _client_has(handler, etag):
    known = [value.strip() for value in _request_header(handler, 'If-None-Match').split(',')]
    return '*' in known or any(value.removeprefix('W/') == etag.removeprefix('W/') for value in known)


def send_security_headers(handler):
    for name, value in SECURITY_HEADERS.items():
        handler.send_header(name, value)


def send_bytes(handler: BaseHTTPRequestHandler, status: int, raw: bytes, content_type: str, *,
               cache_control: str = 'no-store', compressed: Optional[bytes] = None, etag: str = '') -> None:
    zipped = compressed is not None and _accepts_gzip(handler)
    data = compressed if zipped else raw
    handler.send_response(status)
    handler.send_header('Content-Type', content_type)
    handler.send_header('Cache-Control', cache_control)
    send_security_headers(handler)
    handler.send_header('Vary', 'Accept-Encoding')
    handler.send_header('Content-Length', str(len(data)))
    if zipped:
        handler.send_header('Content-Encoding', 'gzip')
    if etag:
        handler.send_header('ETag', etag)
    handler.end_headers()
    if status != 304 and getattr(handler, 'command', '') != 'HEAD':
        handler.wfile.write(data)


def send_document(handler: BaseHTTPRequestHandler, document: Document, content_type: str, cache_control: str) -> None:
    """Send a prepared document, or only confirm the copy the client already has."""
    status = 304 if _client_has(handler, document.etag) else 200
    send_bytes(handler, status, document.raw, content_type,
               cache_control=cache_control, compressed=document.compressed, etag=document.etag)


def send_json(handler: BaseHTTPRequestHandler, status: int, payload: Dict[str, Any]) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    send_bytes(handler, status, raw, JSON_TYPE, compressed=compress(raw))


def send_static(handler: BaseHTTPRequestHandler, request_path: str) -> None:
    root = Path(state.STATIC_DIR).resolve()
    requested = unquote(request_path)
    if requested in {'', '/'}:
        requested = '/index.html'
    try:
        document, content_type = _static_document(root, _confined_file(root, requested))
    except (OSError, ValueError):
        if requested == '/index.html' or not root.is_dir():
            send_bytes(handler, 503, _BUILD_MISSING, _TEXT_TYPE)
        else:
            send_bytes(handler, 404, b'404 Not Found', _TEXT_TYPE)
        return
    send_document(handler, document, content_type,
                  'public, max-age=31536000, immutable' if _HASHED_ASSET.fullmatch(requested) else 'no-cache')


def _confined_file(root: Path, requested: str) -> Path:
    """Find a requested file; raises OSError or ValueError unless it lies inside the root."""
    if '\x00' in requested or '\\' in requested or '..' in requested.split('/'):
        raise ValueError('Path leaves the static folder')
    path = (root / requested.lstrip('/')).resolve(strict=True)
    path.relative_to(root)  # A link or a drive name can still lead outside.
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def _static_document(root: Path, path: Path) -> Tuple[Document, str]:
    content_type = _CONTENT_TYPES.get(path.suffix.lower(), 'application/octet-stream')
    sidecar = path.with_name(path.name + '.gz')

    def read():
        raw = path.read_bytes()
        if not content_type.startswith(_COMPRESSIBLE):
            return prepare_document(raw)
        return prepare_document(raw, _prebuilt_gzip(root, sidecar, raw) or compress(raw))

    document = _static_cache.get_or_compute(
        (file_stamp(path), file_stamp(sidecar)), read, ttl=300, size=lambda value: value.size)
    return document, content_type


def _prebuilt_gzip(root: Path, sidecar: Path, raw: bytes) -> Optional[bytes]:
    """Return the compressed copy written by the build, if it matches the file."""
    try:
        confined = sidecar.resolve(strict=True)
        confined.relative_to(root)
        compressed = confined.read_bytes()
        return compressed if gzip.decompress(compressed) == raw else None
    except (OSError, ValueError, EOFError, zlib.error):
        return None
