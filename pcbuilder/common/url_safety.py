"""Validate browser-facing URLs and restrict outbound fetches to known hosts."""
import re
from urllib.parse import urlsplit, urlunsplit

MAX_URL_LENGTH = 2048
RETAILER_DOMAINS = ('danawa.com', 'compuzone.co.kr')
# Hosts whose product pages identify one exact retail product.
PRODUCT_PAGE_HOSTS = frozenset({'prod.danawa.com', 'www.compuzone.co.kr', 'compuzone.co.kr'})
LOOPBACK_NAMES = frozenset({'localhost', '127.0.0.1', '::1'})  # Of this computer itself.
_UNSAFE_CHARACTERS = re.compile(r'[\x00-\x20\x7f\\]')


def safe_external_url(value):
    """Return an absolute HTTP(S) link; outbound fetches use allowed_https_url."""
    if not isinstance(value, str) or len(value) > MAX_URL_LENGTH:
        return ''
    raw = value.strip(' ')
    if not raw or _UNSAFE_CHARACTERS.search(raw):
        return ''
    try:
        parsed = urlsplit(raw)
        if (parsed.scheme not in {'http', 'https'} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return ''
        # Accessing port validates malformed and out-of-range authorities.
        if parsed.port == 0:
            return ''
    except ValueError:
        return ''
    return raw


def https_url(value):
    """Return the link if it is HTTPS, otherwise ''."""
    raw = safe_external_url(value)
    return raw if raw.startswith('https://') else ''


def host_in_domains(host, domains):
    """Match a domain itself or its subdomains, never a lookalike suffix."""
    return any(host == domain or host.endswith('.' + domain) for domain in domains)


def retailer_url(value):
    """Return the link as HTTPS if it leads to a supported retailer, otherwise ''."""
    return allowed_https_url(value, RETAILER_DOMAINS)


def allowed_https_url(value, domains):
    """Return the link as HTTPS on its default port, or '' outside the allowlist."""
    raw = safe_external_url(value)
    if not raw:
        return ''
    parsed = urlsplit(raw)
    host = parsed.hostname.lower()
    if parsed.port not in (None, 80, 443) or not host_in_domains(host, domains):
        return ''
    return urlunsplit(('https', host, parsed.path, parsed.query, ''))
