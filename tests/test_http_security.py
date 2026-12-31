"""Exercise untrusted HTTP input before it reaches application services."""
import io
import json
import socket
import threading
import time
import unittest
from email.message import Message
from html.parser import HTMLParser
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from backend_patch import patch_saved_products
from pcbuilder import runtime
from pcbuilder.common.downloads import AllowedRedirects, Download
from pcbuilder.common.url_safety import safe_external_url
from pcbuilder.products import product_pages
from pcbuilder.products.product_images import retailer_image_url
from pcbuilder.products.product_import import parse_product_page
from pcbuilder.server import AppServer
from pcbuilder.web import http, page_preview, part_images
from pcbuilder.web.requests import MAX_REQUEST_TARGET_LENGTH, MAX_TEXT_LENGTH


class HttpSecurityTests(unittest.TestCase):
    def request(self, method='POST', path='/api/recommend', body=b'{}', headers=None):
        handler = http.Handler.__new__(http.Handler)
        handler.path = path
        handler.headers = Message()
        for key, value in (headers if headers is not None else {
            'Content-Length': str(len(body)), 'Content-Type': 'application/json',
        }).items():
            handler.headers[key] = value
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        getattr(handler, 'do_' + method)()
        return (handler.send_response.call_args.args[0],
                dict(call.args for call in handler.send_header.call_args_list),
                handler.wfile.getvalue())

    def test_json_must_be_an_object_with_finite_numbers(self):
        for raw in (b'null', b'[]', b'"text"', b'1', b'{"budget":NaN}',
                    b'{"budget":Infinity}', b'{"budget":1e999}', b'{"budget":' + b'9' * 200 + b'}'):
            with self.subTest(raw=raw), patch.object(http.recommendation, 'recommend', return_value={'ok': True}):
                status, _, _ = self.request(body=raw)
                self.assertEqual(400, status)

    def test_oversized_body_is_rejected_before_reading(self):
        with patch.object(http.recommendation, 'recommend', return_value={'ok': True}):
            status, _, _ = self.request(headers={
                'Content-Length': '1000000', 'Content-Type': 'application/json',
            })
        self.assertEqual(413, status)

    def test_invalid_framing_is_rejected(self):
        for extra in ({'Content-Length': '-1'}, {'Content-Length': 'abc'}, {'Content-Length': '+2'},
                      {'Content-Length': '2, 2'}, {'Content-Length': '9' * 5000},
                      {'Transfer-Encoding': 'chunked', 'Content-Length': '2'}):
            with self.subTest(extra=extra), patch.object(http.recommendation, 'recommend', return_value={}):
                status, _, _ = self.request(headers={'Content-Type': 'application/json', **extra})
                self.assertEqual(400, status)

    def test_body_shorter_than_announced_is_rejected(self):
        with patch.object(http.recommendation, 'recommend', return_value={}):
            status, _, _ = self.request(headers={'Content-Length': '10', 'Content-Type': 'application/json'})
        self.assertEqual(400, status)

    def test_content_length_is_required(self):
        with patch.object(http.recommendation, 'recommend', return_value={}):
            status, _, _ = self.request(headers={'Content-Type': 'application/json'})
        self.assertEqual(411, status)

    def test_non_json_content_type_is_rejected(self):
        with patch.object(http.recommendation, 'recommend', return_value={}):
            status, _, _ = self.request(headers={'Content-Length': '2', 'Content-Type': 'text/plain'})
        self.assertEqual(415, status)

    def test_deeply_nested_json_is_rejected(self):
        raw = b'{"items":' + b'[' * 80 + b'0' + b']' * 80 + b'}'
        with patch.object(http.recommendation, 'recommend', return_value={}):
            status, _, _ = self.request(body=raw)
        self.assertEqual(400, status)

    def test_valid_json_reaches_the_service_and_preserves_response(self):
        def recommend(body):
            return {'input': body, 'results': {}}
        raw = b'{"budget":1500000}'
        with patch.object(http.recommendation, 'recommend', side_effect=recommend):
            status, headers, body = self.request(body=raw)
        self.assertEqual(200, status)
        self.assertEqual({'input': {'budget': 1500000}, 'results': {}}, json.loads(body))
        self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_internal_exception_details_are_not_exposed(self):
        with self.assertLogs(http.logger, level='ERROR'), \
                patch.object(http.recommendation, 'recommend', side_effect=RuntimeError('secret database /private/db')):
            status, _, body = self.request()
        self.assertEqual(500, status)
        self.assertNotIn(b'secret', body)
        self.assertNotIn(b'/private', body)

    def test_invalid_fps_selection_returns_a_client_error(self):
        status, _, _ = self.request(path='/api/estimate-fps', body=b'{"gpu":"unknown"}')
        self.assertEqual(400, status)

    def test_cross_origin_browser_requests_are_rejected(self):
        for method, path in (('GET', '/health'), ('POST', '/api/recommend'), ('OPTIONS', '/api/recommend')):
            with self.subTest(method=method), patch.object(http.recommendation, 'recommend', return_value={}):
                status, _, _ = self.request(method, path, headers={
                    'Host': '127.0.0.1:4000', 'Origin': 'https://untrusted.example',
                    'Content-Length': '2', 'Content-Type': 'application/json',
                })
                self.assertEqual(403, status)

    def test_same_origin_and_development_proxy_requests_work(self):
        for authority in ('127.0.0.1:4000', 'localhost:5173'):
            with self.subTest(authority=authority), patch.object(http.recommendation, 'recommend', return_value={}):
                status, _, _ = self.request(headers={
                    'Host': authority, 'Origin': 'http://' + authority,
                    'Content-Length': '2', 'Content-Type': 'application/json',
                })
                self.assertEqual(200, status)

    def test_another_localhost_port_cannot_embed_api_requests(self):
        status, _, _ = self.request('GET', '/health', headers={
            'Host': 'localhost:4000', 'Sec-Fetch-Site': 'same-site',
        })
        self.assertEqual(403, status)

    def test_responses_have_security_headers(self):
        status, headers, _ = self.request('GET', '/health')
        self.assertEqual(200, status)
        self.assertEqual('nosniff', headers.get('X-Content-Type-Options'))
        policy = dict(rule.split(' ', 1) for rule in headers['Content-Security-Policy'].split('; '))
        for directive, sources in {'default-src': "'self'", 'script-src': "'self'", 'connect-src': "'self'",
                                   'object-src': "'none'", 'base-uri': "'self'", 'form-action': "'self'",
                                   'frame-ancestors': "'self'"}.items():
            self.assertEqual(sources, policy[directive], directive)
        self.assertEqual('strict-origin-when-cross-origin', headers.get('Referrer-Policy'))

    def test_malformed_query_returns_a_client_error(self):
        status, _, _ = self.request('GET', '/api/products?' + '&'.join('x=1' for _ in range(150)))
        self.assertEqual(400, status)

    def test_rebound_domain_cannot_reach_the_api_or_the_pages(self):
        # After DNS rebinding the browser considers the page same-origin, so
        # only the Host name still tells the two apart.
        rebound = {'Host': 'rebound.example:4000', 'Origin': 'http://rebound.example:4000',
                   'Sec-Fetch-Site': 'same-origin', 'Content-Length': '2', 'Content-Type': 'application/json'}
        for method, path in (('GET', '/'), ('GET', '/health'), ('GET', '/api/catalog'),
                             ('POST', '/api/recommend'), ('OPTIONS', '/api/recommend')):
            with self.subTest(method=method, path=path), \
                    patch.object(http.recommendation, 'recommend', side_effect=AssertionError('reached the service')):
                status, headers, _ = self.request(method, path, headers=rebound)
                self.assertEqual(403, status)
                self.assertEqual('nosniff', headers.get('X-Content-Type-Options'))

    def test_only_addresses_and_configured_names_are_accepted_as_host(self):
        accepted = ('localhost', 'LOCALHOST:4000', '127.0.0.1:4000', '[::1]:4000', '192.168.0.10:4000', 'my-pc.local:4000')
        rejected = ('', 'localhost.evil.example', '127.0.0.1.evil.example', 'evil.example', 'localhost/evil',
                    'user@localhost', 'localhost:0', 'localhost:99999', 'local host')
        with patch.object(runtime, 'TRUSTED_HOSTS', runtime.TRUSTED_HOSTS | {'my-pc.local'}):
            for host in accepted + rejected:
                with self.subTest(host=host):
                    status, _, _ = self.request('GET', '/health', headers={'Host': host})
                    self.assertEqual(host in accepted, status == 200)

    def test_oversized_text_never_reaches_a_service_or_its_caches(self):
        text = 'x' * (MAX_TEXT_LENGTH + 1)
        for body in ({'game': text}, {'items': [{'name': text}]}, {text: 1}):
            with self.subTest(field=next(iter(body))[:10]), \
                    patch.object(http.recommendation, 'recommend', side_effect=AssertionError('reached the service')):
                status, _, _ = self.request(body=json.dumps(body).encode())
                self.assertEqual(400, status)
        status, _, _ = self.request('GET', '/api/part-image?type=gpu&name=' + text)
        self.assertEqual(400, status)

    def test_oversized_address_is_rejected(self):
        status, _, _ = self.request('GET', '/health?' + 'x' * MAX_REQUEST_TARGET_LENGTH)
        self.assertEqual(414, status)

    def test_undocumented_debug_route_is_gone(self):
        with patch.object(http.recommendation, 'recommend', side_effect=AssertionError('reached the service')):
            status, _, _ = self.request(path='/api/debug_raw')
        self.assertEqual(404, status)

    def test_failure_after_the_response_started_does_not_append_a_second_one(self):
        def interrupted(handler, params):
            handler._response_started = True
            raise RuntimeError('failed while streaming')
        with patch.object(http, 'send_part_image', side_effect=interrupted), self.assertLogs(http.logger, level='ERROR'):
            handler = http.Handler.__new__(http.Handler)
            handler.path, handler.headers, handler.wfile = '/api/part-image', Message(), io.BytesIO()
            handler.do_GET()
        self.assertEqual(b'', handler.wfile.getvalue())
        self.assertTrue(handler.close_connection)


class ConnectionLimitTests(unittest.TestCase):
    """Use real sockets: these defences live below the request handlers."""

    def start_server(self, **options):
        server = AppServer(('127.0.0.1', 0), http.Handler, **options)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def connect(self, server):
        client = socket.create_connection(server.server_address, timeout=5)
        self.addCleanup(client.close)
        return client

    @staticmethod
    def read_all(client):
        chunks = []
        try:
            while True:
                chunk = client.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        except ConnectionError:
            pass
        return b''.join(chunks)

    def exchange(self, server, request):
        client = self.connect(server)
        client.sendall(request)
        return self.read_all(client)

    def test_slow_client_cannot_hold_a_thread_by_dripping_bytes(self):
        server = self.start_server()
        with patch.object(http, 'REQUEST_READ_SECONDS', .4):
            client = self.connect(server)
            started = time.monotonic()
            with self.assertRaises(OSError):
                for byte in b'GET /health HTTP/1.1\r\nX-Slow: ' + b'a' * 200:
                    client.sendall(bytes([byte]))
                    time.sleep(.02)
                    client.setblocking(False)
                    try:
                        if client.recv(1) == b'':
                            raise ConnectionResetError
                    except BlockingIOError:
                        pass
                    finally:
                        client.settimeout(5)
        self.assertLess(time.monotonic() - started, 3)

    def test_incomplete_body_is_answered_when_the_deadline_passes(self):
        server = self.start_server()
        with patch.object(http, 'REQUEST_READ_SECONDS', .3):
            response = self.exchange(server, b'POST /api/recommend HTTP/1.1\r\nHost: 127.0.0.1\r\n'
                                             b'Content-Type: application/json\r\nContent-Length: 50\r\n\r\n{')
        self.assertIn(b' 408 ', response.split(b'\r\n', 1)[0])

    def test_connections_above_the_limit_are_refused_and_slots_are_returned(self):
        server = self.start_server(max_connections=2)
        request = b'GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n'
        idle = [self.connect(server) for _ in range(2)]
        for client in idle:
            client.sendall(b'GET /health HTTP/1.1\r\n')
        deadline = time.monotonic() + 3
        while server._connection_slots._value and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertNotIn(b'200 OK', self.exchange(server, request))
        for client in idle:
            client.close()
        while server._connection_slots._value < 2 and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertIn(b'200 OK', self.exchange(server, request))

    def test_protocol_errors_use_json_and_reveal_no_version(self):
        server = self.start_server()
        for request in (b'DELETE /api/recommend HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n',
                        b'GET /<script>alert(1)</script> HTTP/9.9\r\n\r\n', b'nonsense\r\n\r\n'):
            with self.subTest(request=request[:20]):
                response = self.exchange(server, request)
                self.assertNotIn(b'Python', response)
                self.assertNotIn(b'<script>', response)
                if response.startswith(b'HTTP/'):
                    self.assertIn(b'application/json', response)
                    self.assertIn(b'Content-Security-Policy', response)

    def test_head_errors_have_no_body(self):
        response = self.exchange(self.start_server(), b'HEAD / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
        self.assertTrue(response.endswith(b'\r\n\r\n'))


def tags_of(page):
    """List the elements of a page with their attribute names."""
    tags = []
    parser = HTMLParser()
    parser.handle_starttag = lambda tag, attrs: tags.append((tag, sorted(name for name, _ in attrs)))
    parser.feed(page)
    return tags


class PreviewSecurityTests(unittest.TestCase):
    def test_non_product_urls_do_not_trigger_server_requests(self):
        for url in ('http://127.0.0.1/admin', 'http://169.254.169.254/latest/meta-data/',
                    'https://untrusted.example/', 'https://prod.danawa.com/bridge/go_link_goods.php?pcode=123'):
            with self.subTest(url=url), patch.object(page_preview, 'fetch_product_page') as fetch, \
                    patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('Unexpected network request')) as network:
                result = page_preview.page_preview_meta(url, 'Fallback')
                fetch.assert_not_called()
                network.assert_not_called()
                self.assertEqual('Fallback', result['title'])

    def test_supported_product_metadata_is_reused_without_caching_fallbacks(self):
        url = 'https://prod.danawa.com/info/?pcode=123456789123'
        with patch.object(page_preview, 'fetch_product_page', return_value={
            'name': '', 'spec_text': 'Product details', 'image_url': '',
        }):
            first = page_preview.page_preview_meta(url, 'First')
            second = page_preview.page_preview_meta(url, 'Second')
        self.assertEqual('First', first['title'])
        self.assertEqual('Second', second['title'])
        self.assertEqual('Product details', second['description'])

    def test_safe_external_url_rejects_invalid_authority_and_control_characters(self):
        for url in ('https://', 'https://[broken', 'https://user:pass@example.com/',
                    'https://example.com:invalid/', 'https://example.com/\r\nInjected:1',
                    'javascript:alert(1)', 'https://example.com\\@127.0.0.1/',
                    'https://example.com/' + 'a' * 2048):
            with self.subTest(url=url[:40]):
                self.assertEqual('', safe_external_url(url))

    def test_retail_image_validation_does_not_silently_strip_control_characters(self):
        self.assertEqual('', retailer_image_url('https://img.danuri.io/photo.jpg\r\nX-Header:1'))

    def test_product_redirect_cannot_escape_retailer_or_change_sku(self):
        with patch.object(product_pages, 'download', side_effect=OSError) as download, self.assertRaises(OSError):
            product_pages.download_product_page('https://prod.danawa.com/info/?pcode=123', max_bytes=1, timeout=1)
        redirect = AllowedRedirects(download.call_args.kwargs['allowed'])
        for target in ('http://127.0.0.1/admin', 'https://prod.danawa.com/info/?pcode=999'):
            with self.subTest(target=target), self.assertRaises(ValueError):
                redirect.redirect_request(None, None, 302, '', {}, target)

    def test_only_html_is_read_as_a_product_page(self):
        headers = Message()
        headers['Content-Type'] = 'application/octet-stream'
        with patch.object(product_pages, 'download', return_value=Download(b'<title>SSD</title>', headers)), \
                self.assertRaises(ValueError):
            product_pages.download_product_page('https://prod.danawa.com/info/?pcode=123', max_bytes=1, timeout=1)

    def test_preview_page_escapes_retailer_and_request_text(self):
        hostile = '"\'><script>alert(1)</script>'
        harmless = {'url': '', 'title': 'SSD', 'description': 'x', 'image_url': '', 'domain': ''}
        expected = tags_of(page_preview.render_preview(harmless, 'x'))
        for field in harmless:
            with self.subTest(field=field):
                page = page_preview.render_preview({**harmless, field: hostile}, 'x')
                self.assertEqual(expected, tags_of(page))
        self.assertEqual(expected, tags_of(page_preview.render_preview(harmless, hostile)))

    def test_preview_links_only_to_web_addresses(self):
        for url in ('javascript:alert(1)', 'data:text/html,<script>alert(1)</script>', 'https://user@example.com/'):
            with self.subTest(url=url):
                self.assertEqual('', page_preview.page_preview_meta(url, 'SSD')['url'])

    def test_placeholder_image_is_well_formed_for_any_name(self):
        for name in ('<b onload="x">&', 'A & B', '"double" \'single\'', ']]> <!-- '):
            with self.subTest(name=name):
                image = ElementTree.fromstring(part_images.placeholder_svg(name))
                self.assertEqual(name.strip(), image.find('{http://www.w3.org/2000/svg}text').text)

    def test_photo_request_neither_fetches_nor_redirects_to_a_foreign_site(self):
        for url in ('https://evil.test/a.jpg', 'http://127.0.0.1/a.jpg', 'https://img.danuri.io.evil.test/a.jpg'):
            handler = Mock(wfile=io.BytesIO())
            with self.subTest(url=url), patch_saved_products(), \
                    patch.object(part_images.retail, 'fetch_market_top_product', return_value={'image_url': url}), \
                    patch.object(part_images, 'fetch_product_image', return_value=None) as fetch:
                part_images.send_part_image(handler, {'name': 'RTX 4070', 'type': 'gpu', 'image_url': url})
                fetch.assert_not_called()
                handler.send_response.assert_called_once_with(200)

    def test_hostile_product_details_are_read_as_missing(self):
        url = 'https://prod.danawa.com/info/?pcode=123'
        for name, details in {
            'infinite price': '{"@type": "Product", "name": "SSD", "offers": {"price": "1e999"}}',
            'undefined price': '{"@type": "Product", "name": "SSD", "offers": {"price": "nan"}}',
            'deep nesting': '[' * 200_000,
        }.items():
            with self.subTest(name=name):
                product = parse_product_page(
                    f'<title>SSD</title><script type="application/ld+json">{details}</script>', url)
                self.assertEqual(('SSD', 0), (product['name'], product['price']))


if __name__ == '__main__':
    unittest.main()
