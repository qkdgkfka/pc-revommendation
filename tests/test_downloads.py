"""Downloads against a hostile local server: destination, time and size limits."""
import socket
import threading
import time
import unittest
from contextlib import closing
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

from pcbuilder.common import downloads
from pcbuilder.common.downloads import AllowedRedirects, Download, download
from pcbuilder.products import product_images, product_pages
from pcbuilder.shops import retail


class HostileServer:
    """Answer each connection with a prepared script of (delay, bytes) steps."""

    def __init__(self, answers):
        self.answers = answers
        self.requests = []
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.origin = 'http://127.0.0.1:{}'.format(self.listener.getsockname()[1])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._answer, args=(connection,), daemon=True).start()

    def _answer(self, connection):
        with closing(connection):
            try:
                request = connection.recv(65536).decode('latin-1')
                path = request.split(' ')[1]
                self.requests.append(path)
                for delay, data in self.answers[path]:
                    time.sleep(delay)
                    connection.sendall(data)
            except (OSError, IndexError, KeyError):
                pass

    def close(self):
        self.listener.close()


def answer(body, status='200 OK', **headers):
    fields = {'Content-Length': str(len(body)), 'Content-Type': 'text/html', **headers}
    head = 'HTTP/1.1 {}\r\n{}\r\n\r\n'.format(status, '\r\n'.join(f'{k.replace("_", "-")}: {v}' for k, v in fields.items()))
    return [(0, head.encode('latin-1') + body)]


class DownloadTests(unittest.TestCase):
    def serve(self, answers):
        server = HostileServer(answers)
        self.addCleanup(server.close)
        return server

    @staticmethod
    def fetch(server, path='/', *, max_bytes=1000, timeout=5, **options):
        def allowed(url):
            return url if url.startswith(server.origin + '/') and '/forbidden' not in url else ''
        return download(server.origin + path, allowed=allowed, max_bytes=max_bytes, timeout=timeout, **options)

    def test_content_and_headers_arrive(self):
        server = self.serve({'/': answer(b'page')})
        result = self.fetch(server, headers={'User-Agent': 'test'})
        self.assertEqual((b'page', 'text/html'), (result.data, result.headers['Content-Type']))

    def test_address_is_checked_before_any_connection(self):
        server = self.serve({'/forbidden': answer(b'secret')})
        with self.assertRaises(ValueError):
            self.fetch(server, '/forbidden')
        self.assertEqual([], server.requests)

    def test_redirects_follow_only_allowed_addresses(self):
        for status in ('301 Moved', '302 Found', '303 See Other', '307 Temporary', '308 Permanent'):
            server = self.serve({
                '/allowed': answer(b'', status, Location='/target'), '/target': answer(b'photo'),
                '/refused': answer(b'', status, Location='/forbidden'), '/forbidden': answer(b'secret'),
                '/loop': answer(b'', status, Location='/loop'),
            })
            with self.subTest(status=status):
                self.assertEqual(b'photo', self.fetch(server, '/allowed').data)
                with self.assertRaises(ValueError):
                    self.fetch(server, '/refused')
                self.assertNotIn('/forbidden', server.requests)
                with self.assertRaises(HTTPError) as raised:
                    self.fetch(server, '/loop')
                raised.exception.close()

    def test_redirect_cannot_leave_http(self):
        for target in ('file:///etc/passwd', 'ftp://127.0.0.1/a', 'data:text/plain,secret'):
            with self.subTest(target=target), self.assertRaises(ValueError):
                AllowedRedirects(lambda url: '').redirect_request(None, None, 302, '', {}, target)

    def test_deadline_covers_slow_headers_and_slow_content(self):
        head = b'HTTP/1.1 200 OK\r\nContent-Length: 500\r\n'
        drip = [(.02, b'x')] * 400
        server = self.serve({'/headers': [(0, b'HTTP/1.1 200 OK\r\nX-Slow: '), *drip],
                             '/content': [(0, head + b'\r\n'), *drip],
                             '/silent': [(8, b'')]})
        for path in ('/headers', '/content', '/silent'):
            with self.subTest(path=path):
                started = time.monotonic()
                with self.assertRaises(OSError):
                    self.fetch(server, path, timeout=.4)
                self.assertLess(time.monotonic() - started, 2)

    def test_deadline_is_shared_by_all_redirects(self):
        hops = {f'/{n}': [(.15, answer(b'', '302 Found', Location=f'/{n + 1}')[0][1])] for n in range(9)}
        server = self.serve({**hops, '/9': answer(b'late')})
        started = time.monotonic()
        with self.assertRaises(OSError):
            self.fetch(server, '/0', timeout=.5)
        self.assertLess(time.monotonic() - started, 1.2)

    def test_content_above_the_limit_is_refused_or_cut(self):
        server = self.serve({'/': answer(b'x' * 1001), '/exact': answer(b'x' * 1000)})
        self.assertEqual(1000, len(self.fetch(server, '/exact').data))
        with self.assertRaises(ValueError):
            self.fetch(server)
        self.assertEqual(b'x' * 1000, self.fetch(server, truncate=True).data)

    def test_endless_data_stops_early_wherever_it_is_sent(self):
        block = [(0, b'x' * 65536)] * 400
        moved = b'HTTP/1.1 302 Found\r\nLocation: /target\r\n\r\n'
        server = self.serve({'/content': [(0, b'HTTP/1.1 200 OK\r\n\r\n'), *block],
                             '/redirect': [(0, moved), *block], '/target': answer(b'photo'),
                             '/chunk': [(0, b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n'), *block]})
        for path in ('/content', '/redirect', '/chunk'):
            with self.subTest(path=path), self.assertRaises((OSError, ValueError)):
                self.fetch(server, path)

    def test_interrupted_content_is_not_mistaken_for_a_complete_file(self):
        server = self.serve({'/': [(0, b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nhalf')]})
        with self.assertRaises(OSError):
            self.fetch(server)

    def test_malformed_responses_are_reported_as_connection_errors(self):
        for name, data in {'status': b'not http\r\n\r\n', 'line': b'HTTP/1.1 200 OK\r\nX: ' + b'a' * 70000 + b'\r\n\r\n',
                           'empty': b''}.items():
            server = self.serve({'/': [(0, data)]})
            with self.subTest(name=name), self.assertRaises(OSError):
                self.fetch(server)

    def test_only_web_character_sets_can_be_declared(self):
        def text(charset, data, default='utf-8'):
            headers = Message()
            headers['Content-Type'] = 'text/html' + (f'; charset={charset}' if charset else '')
            return Download(data, headers).text(default)
        self.assertEqual('가격', text('euc-kr', '가격'.encode('euc-kr')))
        self.assertEqual('가격', text('', '가격'.encode('cp949'), 'cp949'))
        for charset in ('punycode', 'idna', 'unicode_escape', 'zlib_codec', 'rot13', 'no-such-charset', 'utf-8\x00'):
            with self.subTest(charset=charset):
                self.assertEqual('가격 \\x41', text(charset, '가격 \\x41'.encode()))

    def test_certificates_are_verified(self):
        with patch('http.client.HTTPSConnection.connect', autospec=True, side_effect=OSError('stop')) as connect, \
                self.assertRaises(OSError):
            download('https://shop.example/', allowed=lambda url: url, max_bytes=10, timeout=1)
        context = connect.call_args.args[0]._context
        self.assertTrue(context.check_hostname)
        self.assertEqual('CERT_REQUIRED', context.verify_mode.name)


class DestinationTests(unittest.TestCase):
    """Every caller limits where a download, and thus a redirect, may lead."""

    PRODUCT = 'https://prod.danawa.com/info/?pcode=123'
    CALLERS = {
        'photo': (product_images, 'https://img.danuri.io/a.jpg', lambda url: product_images._download_photo(url)),
        'product page': (product_pages, PRODUCT,
                         lambda url: product_pages.download_product_page(url, max_bytes=1, timeout=1)),
        'danawa list': (retail, 'https://search.danawa.com/?query=ssd', lambda url: retail._market_fetch_html(url, 'danawa')),
        'compuzone list': (retail, 'https://www.compuzone.co.kr/search/?q=ssd',
                           lambda url: retail._market_fetch_html(url, 'compuzone')),
        'offline tool': (downloads, 'https://review.example/page', lambda url: downloads.download_source(url)),
    }

    def allowed_by(self, module, url, fetch):
        """Return the address check that the caller hands to the download."""
        with patch.object(product_images, 'disk_product_image', return_value=None), \
                patch.object(module, 'download', side_effect=OSError('stop')) as mocked:
            try:
                fetch(url)
            except OSError:
                pass
        return mocked.call_args.kwargs['allowed']

    def test_callers_reach_only_their_own_kind_of_address(self):
        never = ('http://127.0.0.1/admin', 'http://169.254.169.254/latest/meta-data/', 'http://[::1]/',
                 'http://evil.test/', 'https://user@prod.danawa.com/info/?pcode=123', 'file:///etc/passwd',
                 'ftp://prod.danawa.com/a', '//evil.test/a', '')
        outside = ('https://127.0.0.1/', 'https://evil.test/', 'https://danawa.com.evil.test/',
                   'https://evildanawa.com/', 'https://prod.danawa.com:8443/info/?pcode=123')
        for name, (module, url, fetch) in self.CALLERS.items():
            allowed = self.allowed_by(module, url, fetch)
            self.assertEqual(url, allowed(url), name)
            for target in never if name == 'offline tool' else never + outside:
                with self.subTest(caller=name, target=target):
                    self.assertEqual('', allowed(target))

    def test_plain_http_is_upgraded_or_refused(self):
        for name, (module, url, fetch) in self.CALLERS.items():
            with self.subTest(caller=name):
                self.assertIn(self.allowed_by(module, url, fetch)(url.replace('https:', 'http:')),
                              ('',) if name == 'offline tool' else (url,))


if __name__ == '__main__':
    unittest.main()
