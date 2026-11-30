"""HTTP handler contract: local-only access, bounded bodies, no generation outside the job queue, logged failures."""
import http.client
import importlib.util
import io
import json
import re
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('flux_server_http_test', Path(__file__).with_name('server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class StartupTests(unittest.TestCase):
    def test_a_second_studio_cannot_share_a_served_port(self):
        with server.StudioServer(('127.0.0.1', 0), server.Handler) as first:
            with self.assertRaises(OSError):
                server.StudioServer(('127.0.0.1', first.server_port), server.Handler).server_close()

    def test_unlisted_formats_are_not_decoded_by_import_or_png_paths(self):
        import base64
        from PIL import Image
        import preparation, processing
        buffer = io.BytesIO()
        Image.new('RGB', (8, 8)).save(buffer, format='TGA')
        data = base64.b64encode(buffer.getvalue()).decode()
        # A rejection alone would also pass with every decoder enabled, so check what Pillow was allowed to try.
        for module, call, allowed in ((preparation, lambda: preparation.import_image({'image': 'data:image/png;base64,' + data}), preparation.IMPORT_FORMATS),
                                      (processing, lambda: processing.decode('data:image/png;base64,' + data), ('PNG',))):
            with patch.object(module.Image, 'open', wraps=Image.open) as opened, self.assertRaises(ValueError):
                call()
            self.assertEqual(opened.call_args.kwargs.get('formats'), allowed)

    def test_path_source_must_really_be_png(self):
        import base64
        import pen_paths
        from PIL import Image
        buffer = io.BytesIO()
        Image.new('RGB', (8, 8), 'white').save(buffer, 'TIFF')
        disguised = 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()
        with self.assertRaises(ValueError):
            pen_paths.extract_paths({'image': disguised})


class HandlerTests(unittest.TestCase):
    def setUp(self):
        # These tests are about the handler behind the sign-in; test_account_proxy covers the sign-in itself.
        patcher = patch.object(server.account_proxy, 'verify', return_value=204)
        patcher.start()
        self.addCleanup(patcher.stop)

    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.httpd.server_port
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def request(self, method, path, body=None, host=None, origin='same', content_type='application/json'):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Host': host or f'127.0.0.1:{self.port}'}
        if origin:
            headers['Origin'] = f'http://127.0.0.1:{self.port}' if origin == 'same' else origin
        if body is not None:
            headers['Content-Type'] = content_type
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), json.loads(response.read() or b'null')
        finally:
            connection.close()

    def test_foreign_host_and_origin_are_refused(self):
        # A rebound DNS name reaches this server with its own Host, and with a matching Origin on POST.
        for host in ('evil.example:80', f'evil.example:{self.port}', '127.0.0.1', f'127.0.0.1.evil.example:{self.port}'):
            self.assertEqual(self.request('GET', '/api/status', host=host)[0], 403, host)
            self.assertEqual(self.request('GET', '/prepare', host=host)[0], 403, host)
            self.assertEqual(self.request('POST', '/api/editor', body='{}', host=host, origin='http://' + host)[0], 403, host)
            self.assertEqual(self.request('POST', '/api/editor', body='{}', host=host)[0], 403, host)
        self.assertEqual(self.request('GET', '/api/status', host=f'localhost:{self.port}')[0], 200)
        for origin in (None, 'null', 'http://evil.example'):
            self.assertEqual(self.request('POST', '/api/editor', body='{}', origin=origin)[0], 403)
        status, headers, _ = self.request('GET', '/api/status')
        self.assertEqual(status, 200)
        self.assertNotIn('Python', headers['Server'])
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])

    def test_bad_bodies_get_400_without_processing(self):
        with patch.object(server, 'process', side_effect=AssertionError('must not run')):
            self.assertEqual(self.request('POST', '/api/editor', body='{}', content_type='text/plain')[0], 400)
            self.assertEqual(self.request('POST', '/api/editor', body='[1]')[0], 400)
            self.assertEqual(self.request('POST', '/api/editor', body='{"a":' * 100_000)[0], 400)
            self.assertEqual(self.request('POST', '/api/editor', body='[' * 200_000)[0], 400)
        self.assertEqual(self.request('POST', '/server.py', body='{}')[0], 404)
        self.assertEqual(self.request('GET', '/server.py')[0], 404)

    def test_unexpected_failure_is_logged_and_hidden_from_the_client(self):
        with patch.object(server, 'process', side_effect=RuntimeError('C:/private/path detail')), self.assertLogs('flux-studio', 'ERROR') as logs:
            status, _, body = self.request('POST', '/api/editor', body='{}')
        self.assertEqual(status, 500)
        self.assertNotIn('private', body['error'])
        self.assertIn('private/path detail', logs.output[0])
        self.assertIn('/api/editor', logs.output[0])
        self.assertFalse(server.GATE.locked())

    def test_generation_status_is_readiness_only_and_the_direct_routes_are_gone(self):
        with patch('generation.availability', return_value=(True, 'ready')):
            for path in ('/api/generation', '/api/generation?summary=1', '/api/generation?job=' + 'a' * 32):
                self.assertEqual(self.request('GET', path)[2], {'available': True, 'reason': 'ready', 'processing': False,
                                                                'model': 'FLUX.2 Klein 4B Q5_K_M'})
        # Generation runs only through the job queue of the account server.
        for path in ('/api/generate', '/api/generation/cancel'):
            self.assertEqual(self.request('POST', path, body='{}')[0], 404)

    def test_everything_the_pages_load_is_served_and_nothing_private_is(self):
        # Follow the three pages through their scripts, stylesheets, icons and module imports.
        pending, seen = ['/prepare', '/projects', '/cut'], set()
        while pending:
            route = pending.pop()
            if route in seen:
                continue
            seen.add(route)
            file = server.ASSETS.get(route)
            self.assertTrue(file and file.is_file(), f'{route} is loaded by a page but not served')
            if file.suffix == '.html':
                found = re.findall(r'<(?:script|link|img)\b[^>]*?\b(?:src|href)="(/[^"#?]+)', file.read_text(encoding='utf-8'))
            elif file.suffix == '.js':
                found = ['/' + name for name in re.findall(r'''(?:from|import|new URL)\s*\(?\s*['"]\./([^'"]+)['"]''',
                                                           file.read_text(encoding='utf-8'))]
            else:
                found = []
            pending += found
        self.assertGreater(len(seen), 40)
        for path in ('/test-core.mjs', '/server.py', '/requirements-server.txt', '/README.md', '/server-errors.log'):
            self.assertEqual(self.request('GET', path)[0], 404, path)

    def test_shared_identity_stylesheets_and_fonts_are_served_with_their_types(self):
        root = Path(server.__file__).resolve().parent.parent
        font = next((root / 'assets/fonts').glob('*.woff2')).name
        for path, kind in (('/typography.css?v=1', 'text/css'), ('/assets/fonts/fonts.css', 'text/css'), ('/assets/fonts/' + font, 'font/woff2')):
            connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
            try:
                connection.request('GET', path, headers={'Host': f'127.0.0.1:{self.port}'})
                response = connection.getresponse()
                body = response.read()
            finally:
                connection.close()
            self.assertEqual((response.status, response.getheader('Content-Type').split(';')[0]), (200, kind), path)
            self.assertTrue(body)
        self.assertEqual(self.request('GET', '/assets/fonts/../server.py')[0], 404)

    def test_textual_assets_declare_utf8_and_binary_ones_do_not(self):
        for kind in ('text/html', 'application/javascript', 'application/json', 'image/svg+xml'):
            self.assertEqual(server.content_type(kind), kind + '; charset=utf-8')
        self.assertEqual(server.content_type('image/png'), 'image/png')

    def test_brand_icons_manifest_and_tokens_are_served_with_their_types(self):
        manifest = json.loads((server.BRAND / 'site.webmanifest').read_text(encoding='utf-8'))
        expected = {'/favicon.svg': 'image/svg+xml', '/favicon.ico': 'image/x-icon', '/apple-touch-icon.png': 'image/png', '/site.webmanifest': 'application/manifest+json', '/brand/masar/identity/tokens/tokens.css': 'text/css', '/brand/masar/identity/fonts/Almarai-Regular.ttf': 'font/ttf'}
        expected.update({icon['src']: 'image/png' for icon in manifest['icons']})
        for path, kind in expected.items():
            connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
            try:
                connection.request('GET', path, headers={'Host': f'127.0.0.1:{self.port}'})
                response = connection.getresponse()
                body = response.read()
            finally:
                connection.close()
            self.assertEqual((response.status, response.getheader('Content-Type').split(';')[0]), (200, kind), path)
            self.assertTrue(body)

    def test_refusal_reads_a_small_body_first_and_closes_on_a_large_one(self):
        # An unread body makes Windows reset the connection on close, which can beat the refusal to the client.
        def refuse(length, body):
            handler = server.Handler.__new__(server.Handler)
            handler.headers = {'Content-Length': length}
            handler.rfile, handler.close_connection = io.BytesIO(body), False
            with patch.object(server.Handler, 'reply') as reply:
                handler.refuse(403, 'x')
            return handler.rfile.tell(), handler.close_connection, reply.call_args.args
        self.assertEqual(refuse('12', b'{"job": "x"}'), (12, False, (403, {'error': 'x'})))
        self.assertEqual(refuse('70000', b'a' * 70_000), (0, True, (403, {'error': 'x'})))
        self.assertEqual(refuse('abc', b'{}'), (0, True, (403, {'error': 'x'})))

    @unittest.skipUnless(sys.platform == 'win32', 'name rendering uses Windows GDI+')
    def test_a_name_posted_to_the_cut_page_comes_back_as_one_piece(self):
        # The whole way: HTTP, validation, real text rendering, one connected SVG part. Arial: CI's Windows image lacks the Arabic fonts.
        import cut_design
        with patch.object(cut_design, 'FONTS', ('Arial',)):
            status, _, piece = self.request('POST', '/api/cut-piece', body=json.dumps({'name': 'Misk', 'sizeMm': 120, 'font': 'Arial'}))
            refused = self.request('POST', '/api/cut-piece', body=json.dumps({'name': 'Misk', 'sizeMm': 5}))
        self.assertEqual((status, piece['pieces'], max(piece['widthMm'], piece['heightMm'])), (200, 1, 120.0))
        for key in ('svg', 'mirroredSvg'):
            self.assertTrue(piece[key].lstrip().startswith('<svg') and '<path' in piece[key], key)
        self.assertEqual(refused[0], 400)
        self.assertFalse(server.GATE.locked())

    def test_background_removal_waits_for_the_card_and_gives_it_back(self):
        with patch.object(server, 'process', return_value={'ok': True}) as process, patch.object(server.CARD, 'release') as release:
            with patch.object(server.CARD, 'borrow', return_value=False):
                self.assertEqual(self.request('POST', '/api/background', body='{}')[0], 429)
            process.assert_not_called()
            with patch.object(server.CARD, 'borrow', return_value=True):
                self.assertEqual(self.request('POST', '/api/background', body='{}')[0], 200)
        self.assertEqual(release.call_count, 2)
        self.assertFalse(server.GATE.locked())


if __name__ == '__main__':
    unittest.main()
