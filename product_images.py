"""Photographs of retail products: fetched only from known hosts, then kept on disk and in memory."""
from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import os
from pathlib import Path
from threading import BoundedSemaphore, RLock, Thread
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit

from atomic_files import write_atomically
from downloads import download
from pcbuilder.cache import MemoryCache
from product_pages import download_product_page, product_page_url
from url_safety import allowed_https_url, host_in_domains

Photo = Tuple[bytes, str]  # The content and its MIME type.

DISK_CACHE_DIR = Path(__file__).resolve().parent / 'data' / 'product_images'
DISK_CACHE_BYTES = 1024 * 1024 * 1024
MEMORY_CACHE_BYTES = 24 * 1024 * 1024
MAX_BYTES = 5 * 1024 * 1024
# An older photo is still shown at once, and fetched again meanwhile.
RENEW_AFTER_SECONDS = 6 * 60 * 60
MAX_RENEWALS = 4  # At the same time.

IMAGE_DOMAINS = (
    'danuri.io', 'danawa.com', 'compuzone.co.kr',
    'amd.com', 'nvidia.com', 'asus.com', 'msi.com', 'gigabyte.com', 'asrock.com',
    'samsung.com', 'skhynix.com', 'crucial.com', 'corsair.com', 'seasonic.com',
    'fsplifestyle.com', 'westerndigital.com', 'wd.com', 'kingston.com', 'teamgroupinc.com',
)
# By preference; a retailer may refuse a photo that is not asked for from its own pages.
_REFERERS = (
    (('compuzone.co.kr',), 'https://www.compuzone.co.kr/'),
    (('danawa.com', 'danuri.io'), 'https://prod.danawa.com/'),
)
_PLACEHOLDER_NAMES = ('noimg', 'noimage', 'no_img')

_cache = MemoryCache(max_entries=256, max_bytes=MEMORY_CACHE_BYTES)
_disk_lock = RLock()
_disk_usage: Dict[Path, int] = {}
_renewals = BoundedSemaphore(MAX_RENEWALS)


def retailer_image_url(value: Any) -> str:
    """The public image endpoint must not become a general URL proxy."""
    return allowed_https_url(value, IMAGE_DOMAINS)


def image_source_priority(url: Any) -> int:
    host = urlsplit(retailer_image_url(url)).hostname or ''
    return next((rank for rank, (domains, _referer) in enumerate(_REFERERS) if host_in_domains(host, domains)),
                len(_REFERERS))


class ProductPhotoParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.photos: List[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and (attrs.get('property') or attrs.get('name')) in ('og:image', 'twitter:image'):
            self.photos.append(attrs.get('content') or '')


def fetch_product_page_image(value: Any) -> str:
    """Recover a changed/missing photo from a known sales page, even if sold out."""
    url = product_page_url(value)
    if not url:
        return ''
    parser = ProductPhotoParser()
    try:
        # The head of the page names the photo, so its beginning is enough.
        parser.feed(download_product_page(url, timeout=4, max_bytes=2 * 1024 * 1024, truncate=True))
        photos = [retailer_image_url(urljoin(url, photo)) for photo in parser.photos]
    except (OSError, ValueError):
        return ''
    return next((photo for photo in photos
                 if photo and not any(name in photo.lower() for name in _PLACEHOLDER_NAMES)), '')


def image_content_type(data: bytes) -> str:
    """Recognize a photo by its content; '' for anything else, whatever the server called it."""
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image/webp'
    if data[4:8] == b'ftyp' and data[8:12] in (b'avif', b'avis'):
        return 'image/avif'
    return ''


def _disk_path(url: str) -> Path:
    return DISK_CACHE_DIR / (hashlib.sha256(url.encode()).hexdigest() + '.img')


def _disk_stamp(url: str) -> Optional[Tuple[float, int, int]]:
    """Return when the stored photo was fetched, with what else identifies the file; None without one."""
    try:
        stat = _disk_path(url).stat()
    except OSError:
        return None
    return stat.st_mtime, stat.st_size, stat.st_ino


def disk_product_image(url: str) -> Optional[Photo]:
    try:
        data = _disk_path(url).read_bytes()
    except OSError:
        return None
    content_type = image_content_type(data)
    return (data, content_type) if content_type and len(data) <= MAX_BYTES else None


def _reserve_disk_space(size: int) -> None:
    """Keep the photo folder under its limit by deleting its oldest files.

    The folder is scanned on the first write and when it is full; in between,
    a running total is enough. Whatever an interrupted write left behind counts
    as well.
    """
    used = _disk_usage.get(DISK_CACHE_DIR)
    if used is None or used + size > DISK_CACHE_BYTES:
        with os.scandir(DISK_CACHE_DIR) as entries:
            stored = sorted((entry.stat().st_mtime, entry.stat().st_size, entry.path)
                            for entry in entries if entry.is_file())
        used = sum(file_size for _, file_size, _ in stored)
        # Free some extra room so a full folder is not rescanned every time.
        limit = DISK_CACHE_BYTES if used + size <= DISK_CACHE_BYTES else DISK_CACHE_BYTES * 0.9
        for _, file_size, path in stored:
            if used + size <= limit:
                break
            try:
                os.unlink(path)
                used -= file_size
            except OSError:
                pass  # In use, or already gone: the next oldest makes room instead.
    _disk_usage[DISK_CACHE_DIR] = used + size


def persist_product_image(url: str, data: bytes) -> None:
    try:
        with _disk_lock:
            DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _reserve_disk_space(len(data))
        write_atomically(_disk_path(url), data)
    except OSError:
        pass  # A read-only or full disk only costs the next request a download.


def fetch_product_image(value: Any) -> Optional[Photo]:
    """Return a photo: the stored one at once, however old it is, else from its host."""
    url = retailer_image_url(value)
    if not url:
        return None
    stamp = _disk_stamp(url)
    photo = _cache.get_or_compute(
        (url, stamp), lambda: disk_product_image(url) or _download_photo(url),
        # What was just stored is found under its new stamp from now on.
        ttl=lambda _photo: RENEW_AFTER_SECONDS if _disk_stamp(url) == stamp else 0,
        size=lambda photo: len(photo[0]) if photo else 0)
    if photo and stamp and time.time() - stamp[0] > RENEW_AFTER_SECONDS:
        _renew_in_background(url)
    return photo


def product_image_available(value: Any) -> bool:
    """Whether the photo can be shown, without reading one that is stored already."""
    url = retailer_image_url(value)
    return bool(url and (_disk_stamp(url) or fetch_product_image(url)))


def _download_photo(url: str) -> Optional[Photo]:
    host = urlsplit(url).hostname or ''
    referer = next((referer for domains, referer in _REFERERS if host_in_domains(host, domains)), f'https://{host}/')
    try:
        data = download(url, allowed=retailer_image_url, timeout=5, max_bytes=MAX_BYTES, headers={
            'User-Agent': 'Mozilla/5.0', 'Referer': referer,
            'Accept': 'image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8',
        }).data
    except (OSError, ValueError):
        return None  # A transient failure must not replace the photo by a placeholder.
    content_type = image_content_type(data)
    if not content_type:
        return None
    persist_product_image(url, data)
    return data, content_type


def _renew_in_background(url: str) -> None:
    """Fetch an old photo again without a visitor waiting; when many are due, later requests do it."""
    if _renewals.acquire(blocking=False):
        Thread(target=_renew, args=(url,), name='photo-renewal', daemon=True).start()


def _renew(url: str) -> None:
    try:
        # Even if this fails, the next attempt is due only after the same time.
        os.utime(_disk_path(url))
        _download_photo(url)
    except OSError:
        pass  # Deleted meanwhile, or the folder is read-only.
    finally:
        _renewals.release()
