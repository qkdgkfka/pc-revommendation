"""Server start-up: exclusive port ownership and a cap on open connections."""
from __future__ import annotations

import argparse
import errno
import os
import socket
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from . import runtime as state
from .catalogs.part_catalog import CATALOGS
from .prices import database
from .web.http import Handler
from .web.requests import trusted_host_names

DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 4000
MAX_CONNECTIONS = 64
# A page loads hundreds of icons at once and Windows refuses, rather than
# delays, connections beyond this queue. The standard library allows only 5.
LISTEN_BACKLOG = 256
_BUSY_RESPONSE = (b'HTTP/1.0 503 Service Unavailable\r\n'
                  b'Retry-After: 1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')


class AppServer(ThreadingHTTPServer):
    """Threaded server that never shares its port and bounds its threads."""

    # On Windows SO_REUSEADDR lets a second process take over a port that is
    # already being served. Elsewhere it only skips the TIME_WAIT delay.
    allow_reuse_address = os.name != 'nt'
    request_queue_size = LISTEN_BACKLOG

    def __init__(self, address, handler, max_connections=MAX_CONNECTIONS):
        self._connection_slots = BoundedSemaphore(max_connections)
        super().__init__(address, handler)

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def process_request(self, request, client_address):
        if not self._connection_slots.acquire(blocking=False):
            self._refuse(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._connection_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connection_slots.release()

    def _refuse(self, request):
        try:
            request.sendall(_BUSY_RESPONSE)
        except OSError:
            pass  # The client already left; there is nobody to inform.
        self.shutdown_request(request)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='PC 견적 도우미 서버')
    parser.add_argument('--static-dir', default=str(state.STATIC_DIR))
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('--allowed-host', action='append', default=[], metavar='NAME',
                        help='접속을 허용할 호스트 이름 (예: my-pc.local). 여러 번 지정할 수 있습니다.')
    return parser.parse_args()


def create_server(host: str, port: int) -> AppServer:
    """Bind the requested port, or let the OS reserve a free one when it is taken."""
    try:
        return AppServer((host, port), Handler)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
    # Leave the existing listener running rather than stopping an unrelated process.
    server = AppServer((host, 0), Handler)
    print(f'Port {port} is already in use; using port {server.server_port} instead.', flush=True)
    return server


def announce(server: AppServer, host: str) -> None:
    print('Server ready.')
    print(f"  DB loaded: {state.DB_CACHE.get('loaded', False)}")
    print('  Catalog sizes: ' + ', '.join(f'{kind}={len(items)}' for kind, items in CATALOGS.items()))
    if state.DB_CACHE.get('loaded'):
        print(f"  DB summary: {state.DB_CACHE.get('summary', {})}")
    print(f'Serving at http://{host}:{server.server_port}', flush=True)


def main() -> None:
    args = parse_args()
    state.STATIC_DIR = Path(args.static_dir).resolve()
    state.TRUSTED_HOSTS = trusted_host_names(args.host, *args.allowed_host)
    database.load_db_cache()

    with create_server(args.host, args.port) as server:
        announce(server, args.host)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('\nServer stopped.', flush=True)
