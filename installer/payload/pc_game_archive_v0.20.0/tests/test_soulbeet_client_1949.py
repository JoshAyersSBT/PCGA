import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'components'))
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pcga_soulbeet_client import SoulbeetClient, SoulbeetError


class Stub(BaseHTTPRequestHandler):
    requests = []
    config = {}

    def log_message(self, *args):
        pass

    def answer(self, result, cookie=False):
        body = json.dumps(result).encode()
        self.send_response(200)
        if cookie:
            self.send_header('Set-Cookie', 'auth_token=local-test; Path=/; HttpOnly')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.requests.append((self.path, None, self.headers.get('Cookie')))
        if self.path == '/api/config':
            return self.answer(self.config)
        if self.path == '/api/folders':
            return self.answer([])
        self.send_error(404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.requests.append((self.path, body, self.headers.get('Cookie')))
        if self.path == '/api/auth/login':
            return self.answer({'username': body['username']}, cookie=True)
        if self.path == '/api/folders':
            return self.answer({'id': 'folder', **body})
        if self.path == '/api/config':
            self.config = body['config']
            return self.answer(self.config)
        if self.path == '/api/metadata/search/album':
            return self.answer({'provider': 'musicbrainz', 'results': []})
        if self.path == '/api/download/search/start':
            return self.answer('search-123')
        if self.path == '/api/download/search/poll':
            return self.answer({'search_id': 'search-123', 'groups': [], 'state': 'Completed'})
        if self.path == '/api/downloads/queue':
            return self.answer([])
        self.send_error(404)


class SoulbeetClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Stub)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        Stub.requests = []
        Stub.config = {}
        self.client = SoulbeetClient('pcga-admin', 'example-secret',
                                     'http://127.0.0.1:' + str(self.server.server_port))

    def test_session_and_album_search(self):
        self.client.login()
        self.client.ensure_slskd('example-key')
        folder = self.client.ensure_album_folder()
        self.client.search_albums('Blue Train')
        self.client.find_sources({'id': 'album-id', 'title': 'Blue Train', 'artist': 'John Coltrane'})
        self.client.poll_sources('search-123')
        self.client.queue_album([])
        self.assertEqual(folder['path'], '/music')
        self.assertTrue(all(cookie == 'auth_token=local-test' for _, _, cookie in Stub.requests[1:]))
        self.assertEqual(Stub.requests[1][0], '/api/config')
        self.assertEqual(Stub.requests[-1][1]['req']['target_folder'], '/music')

    def test_existing_different_configuration_is_not_overwritten(self):
        self.client.login()
        Stub.config = {'slskd_url': 'http://other:5030', 'slskd_api_key': 'other-key'}
        with self.assertRaises(SoulbeetError):
            self.client.ensure_slskd('example-key')
        self.assertFalse(any(path == '/api/config' and data is not None for path, data, _ in Stub.requests))

    def test_empty_search_rejected(self):
        with self.assertRaises(SoulbeetError):
            self.client.search_albums(' ')


if __name__ == '__main__':
    unittest.main()
