import argparse
import errno
import io
import os
import socket
import unittest
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from pcbuilder import runtime, server as startup
from pcbuilder.web import http


class ServerStartupTests(unittest.TestCase):
    def run_server_until_interrupt(self, port, allowed_host=()):
        servers = []
        app_server = startup.AppServer

        def create_server(address, handler):
            server = app_server(address, handler)
            servers.append(server)
            self.addCleanup(server.server_close)
            return server

        args = argparse.Namespace(host='127.0.0.1', port=port, static_dir='dist', allowed_host=list(allowed_host))
        output = io.StringIO()
        with patch.object(startup, 'parse_args', return_value=args), \
                patch.object(startup.database, 'load_db_cache'), \
                patch.object(runtime, 'STATIC_DIR', runtime.STATIC_DIR), \
                patch.object(runtime, 'TRUSTED_HOSTS', runtime.TRUSTED_HOSTS), \
                patch.object(startup, 'AppServer', side_effect=create_server), \
                patch.object(ThreadingHTTPServer, 'serve_forever', side_effect=KeyboardInterrupt), \
                redirect_stdout(output):
            try:
                startup.main()
                self.trusted_hosts = runtime.TRUSTED_HOSTS
            except (OSError, KeyboardInterrupt) as error:
                self.fail('Server startup/stop must handle this: {!r}'.format(error))
        return servers, output.getvalue()

    def test_busy_port_starts_on_another_port_and_preserves_existing_listener(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), http.Handler) as existing:
            port = existing.server_port
            servers, output = self.run_server_until_interrupt(port)
            self.assertEqual(1, len(servers))
            self.assertNotEqual(port, servers[0].server_port)
            self.assertGreater(servers[0].server_port, 0)
            self.assertIn('http://127.0.0.1:{}'.format(servers[0].server_port), output)
            self.assertGreaterEqual(existing.socket.fileno(), 0)
            self.assertEqual(-1, servers[0].socket.fileno())

    def test_port_zero_reports_actual_port_and_interrupt_releases_socket(self):
        servers, output = self.run_server_until_interrupt(0)
        self.assertGreater(servers[0].server_port, 0)
        self.assertIn('http://127.0.0.1:{}'.format(servers[0].server_port), output)
        self.assertNotIn('http://127.0.0.1:0', output)
        self.assertEqual(-1, servers[0].socket.fileno())

    def test_another_process_cannot_take_over_the_port(self):
        with startup.AppServer(('127.0.0.1', 0), http.Handler) as server:
            for intruder in (startup.AppServer, ThreadingHTTPServer):
                with self.subTest(server=intruder.__name__), self.assertRaises(OSError):
                    intruder(('127.0.0.1', server.server_port), http.Handler).server_close()
            if os.name == 'nt':
                # Without this option another program could still answer on one
                # address of a server that listens on all of them (0.0.0.0).
                self.assertTrue(server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE))

    def test_a_burst_of_page_resources_fits_the_listen_queue(self):
        with startup.AppServer(('127.0.0.1', 0), http.Handler) as server:
            # Nobody accepts yet, so every connection has to wait in the queue.
            clients = []
            try:
                for _ in range(100):
                    clients.append(socket.create_connection(server.server_address, timeout=2))
            finally:
                for client in clients:
                    client.close()
        self.assertEqual(100, len(clients))

    def test_configured_names_are_trusted_in_addition_to_loopback(self):
        self.run_server_until_interrupt(0, allowed_host=['My-PC.local'])
        self.assertEqual({'localhost', '127.0.0.1', '::1', 'my-pc.local'}, self.trusted_hosts)
        self.assertNotIn('my-pc.local', runtime.TRUSTED_HOSTS)

    def test_unrelated_bind_error_does_not_report_ready(self):
        output = io.StringIO()
        args = argparse.Namespace(host='127.0.0.1', port=4000, static_dir='dist', allowed_host=[])
        with patch.object(startup, 'parse_args', return_value=args), \
                patch.object(startup.database, 'load_db_cache'), \
                patch.object(runtime, 'STATIC_DIR', runtime.STATIC_DIR), \
                patch.object(startup, 'AppServer', side_effect=OSError(errno.EACCES, 'denied')), \
                redirect_stdout(output):
            with self.assertRaises(OSError) as raised:
                startup.main()
        self.assertEqual(errno.EACCES, raised.exception.errno)
        self.assertNotIn('Server ready.', output.getvalue())
        self.assertNotIn('Serving at', output.getvalue())
