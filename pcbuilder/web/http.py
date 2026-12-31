"""HTTP routing. Every response, including failures, leaves through transport."""
from __future__ import annotations

import io
import logging
import socket
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse

from .. import runtime as state
from ..catalogs.part_catalog import CATALOGS
from ..common.bounded_io import BoundedReader
from ..performance import fps as fps_service
from ..prices import price_trend, pricing
from ..products.product_filters import FIELDS as PRODUCT_FILTER_FIELDS
from ..products.product_metadata import normalize_browse_part_type
from ..recommendation import service as recommendation
from ..shops import product_browser
from . import catalog, compatibility
from .page_preview import send_page_preview
from .part_images import send_part_image
from .requests import (
    decode_json_object,
    InvalidRequest,
    MAX_REQUEST_TARGET_LENGTH,
    query_parameters,
    read_json_object,
    require_same_origin,
    require_trusted_host,
)
from .transport import JSON_TYPE, send_document, send_json, send_security_headers, send_static

logger = logging.getLogger(__name__)
ENGINE_NAME = 'sqlite_hybrid_v1'
IDLE_TIMEOUT_SECONDS = 10
REQUEST_READ_SECONDS = 20


def health_payload():
    return {
        'model_loaded': True,
        'engine': ENGINE_NAME,
        'db_loaded': state.DB_CACHE.get('loaded', False),
        'catalog_sizes': {kind: len(items) for kind, items in CATALOGS.items()},
        'db_summary': state.DB_CACHE.get('summary', {}),
    }


def _specification_filters(params, kind):
    """Combine the JSON filter object with the individual filter parameters."""
    filters = decode_json_object(params.get('filters') or '{}')
    filters.update({key: params[key].split(',')
                    for key, _label in PRODUCT_FILTER_FIELDS.get(kind, []) if params.get(key)})
    return filters


class Handler(BaseHTTPRequestHandler):
    timeout = IDLE_TIMEOUT_SECONDS
    _response_started = False

    def setup(self):
        super().setup()
        self.rfile = io.BufferedReader(
            BoundedReader(self.rfile.detach(), self.connection, time.monotonic() + REQUEST_READ_SECONDS))

    def version_string(self):
        return 'PCBuilder'  # The default advertises the exact Python version.

    def log_message(self, format, *args):  # noqa: A002 - signature defined by the base class
        return

    def send_response(self, code, message=None):
        self._response_started = True
        super().send_response(code, message)

    def send_error(self, code, message=None, explain=None):
        """Answer protocol errors with the same JSON and headers as the API."""
        reason = self.responses.get(code, ('invalid request',))[0]
        self._send_failure(int(code), reason)

    def _send_failure(self, status, message):
        self.close_connection = True
        if self._response_started:
            return  # A second status line would corrupt the response already sent.
        try:
            send_json(self, status, {'error': message})
        except OSError:
            logger.debug('Client left before the error response', exc_info=True)

    def _serve(self, action):
        """Run one request and turn any failure into a JSON error without internals."""
        try:
            if len(self.path) > MAX_REQUEST_TARGET_LENGTH:
                raise InvalidRequest(414, 'request target too long')
            require_trusted_host(self.headers, state.TRUSTED_HOSTS)
            action()
        except InvalidRequest as error:
            self._send_failure(error.status, str(error))
        except ConnectionError:
            self.close_connection = True
        except (TimeoutError, socket.timeout):
            self._send_failure(408, 'request timed out')
        except ValueError:
            logger.debug('Request rejected', exc_info=True)
            self._send_failure(400, 'invalid request')
        except Exception:
            logger.exception('HTTP request failed')
            self._send_failure(500, 'internal server error')

    def do_OPTIONS(self) -> None:
        self._serve(self._options)

    def do_GET(self) -> None:
        self._serve(self._get)

    def do_POST(self) -> None:
        self._serve(self._post)

    def _options(self):
        require_same_origin(self.headers)
        self.send_response(204)
        self.send_header('Allow', 'GET, POST, OPTIONS')
        self.send_header('Content-Length', '0')
        send_security_headers(self)
        self.end_headers()

    def _get(self):
        target = urlparse(self.path)
        params = query_parameters(target.query)
        if target.path.startswith('/api/') or target.path == '/health':
            require_same_origin(self.headers)

        if target.path == '/health':
            send_json(self, 200, health_payload())
        elif target.path == '/api/catalog':
            document = catalog.catalog_document(compact=params.get('compact') == '1')
            send_document(self, document, JSON_TYPE, cache_control='private, no-cache')
        elif target.path == '/api/products':
            self._send_products(params, default_source='all')
        elif target.path == '/api/danawa-products':
            self._send_products(params, default_source='danawa')
        elif target.path == '/api/part-image':
            send_part_image(self, params)
        elif target.path == '/api/page-preview':
            send_page_preview(self, params)
        else:
            send_static(self, target.path)

    def _send_products(self, params, default_source):
        part_type = params.get('type') or params.get('part_type') or ''
        try:
            filters = _specification_filters(params, normalize_browse_part_type(part_type))
        except InvalidRequest:
            send_json(self, 400, {'ok': False, 'error': '필터 형식이 올바르지 않습니다.', 'items': []})
            return
        payload = product_browser.market_products_response(
            part_type,
            params.get('query') or '',
            params.get('page') or 1,
            params.get('limit') or 50,
            params.get('refresh') or '',
            params.get('source') or default_source,
            series=params.get('series', ''), model=params.get('model', ''), maker=params.get('maker', ''),
            sort=params.get('sort', 'popular'), vendor=params.get('vendor', ''), vram=params.get('vram', ''),
            cursor=params.get('cursor', ''), saved_only=params.get('saved') == '1', filters=filters,
        )
        send_json(self, 200 if payload.get('ok') else 502, payload)

    def _post(self):
        require_same_origin(self.headers)
        services = {
            '/api/recommend': recommendation.recommend,
            '/api/price-lookup': pricing.price_lookup_response,
            '/api/price-history': price_trend.price_history_response,
            '/api/product-search': pricing.product_search_response,
            '/api/estimate-fps': fps_service.fps_estimate_response,
            '/api/compatibility': compatibility.compatibility_response,
        }
        service = services.get(urlparse(self.path).path)
        if service is None:
            send_json(self, 404, {'error': 'not found'})
            return
        send_json(self, 200, service(read_json_object(self)))
