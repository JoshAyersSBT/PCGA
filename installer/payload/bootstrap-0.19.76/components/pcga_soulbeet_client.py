"""PCGA server-side client for the reviewed Soulbeet API.

Installed as part of the PCGA audio-source control plane.
Secrets and session cookies must stay in the privileged PCGA service.
"""
import http.cookiejar
import json
import urllib.error
import urllib.request


class SoulbeetError(RuntimeError):
    pass


class SoulbeetClient:
    def __init__(self, username, password, base_url='http://127.0.0.1:9765'):
        self.base_url = base_url.rstrip('/')
        self.username, self.password = username, password
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def _request(self, method, path, value=None):
        data = None if value is None else json.dumps(value).encode('utf-8')
        request = urllib.request.Request(self.base_url + path, data=data, method=method,
                                         headers={'Accept': 'application/json', 'Content-Type': 'application/json'})
        try:
            with self.opener.open(request, timeout=30) as response:
                body = response.read(2 * 1024 * 1024 + 1)
                if len(body) > 2 * 1024 * 1024:
                    raise SoulbeetError('Soulbeet response is too large')
                return json.loads(body) if body else None
        except (urllib.error.URLError, ValueError) as exc:
            # Never propagate upstream response bodies, cookies, or request data.
            raise SoulbeetError('Soulbeet request failed: ' + type(exc).__name__) from None

    def login(self):
        result = self._request('POST', '/api/auth/login',
                               {'username': self.username, 'password': self.password})
        if not any(cookie.name == 'auth_token' for cookie in self.cookies):
            raise SoulbeetError('Soulbeet did not establish a session')
        return result

    def ensure_album_folder(self):
        folders = self._request('GET', '/api/folders')
        if not isinstance(folders, list):
            raise SoulbeetError('Unexpected folder response')
        for folder in folders:
            if folder.get('path', '').rstrip('/') == '/music' and folder.get('id'):
                return folder
        return self._request('POST', '/api/folders', {'name': 'PCGA Music', 'path': '/music'})

    def ensure_slskd(self, api_key):
        current = self._request('GET', '/api/config')
        expected = {'slskd_url': 'http://slskd:5030', 'slskd_api_key': api_key}
        # An independently configured source is a user choice; never replace it.
        if any(current.get(k) and current[k] != v for k, v in expected.items()):
            raise SoulbeetError('Soulbeet already has a different source configuration')
        if not all(current.get(k) == v for k, v in expected.items()):
            self._request('POST', '/api/config', {'config': expected})

    def search_albums(self, query):
        query = str(query).strip()
        if not 1 <= len(query) <= 200:
            raise SoulbeetError('Enter an album or artist to search')
        return self._request('POST', '/api/metadata/search/album',
                             {'input': {'artist': None, 'query': query, 'provider': 'musicbrainz'}})

    def album_details(self, album_id):
        album_id = str(album_id).strip()
        if not album_id or len(album_id) > 200:
            raise SoulbeetError('Invalid album identifier')
        return self._request('POST', '/api/metadata/album',
                             {'input': {'id': album_id, 'provider': 'musicbrainz'}})

    def find_sources(self, album):
        # Metadata must originate from our own search result, not arbitrary UI input.
        return self._request('POST', '/api/download/search/start',
                             {'data': {'album': album, 'tracks': [], 'backend': None}})

    def poll_sources(self, search_id):
        return self._request('POST', '/api/download/search/poll',
                             {'input': {'search_id': search_id, 'backend': None}})

    def queue_album(self, items):
        # Items must be selected from server-side search results by the caller.
        return self._request('POST', '/api/downloads/queue',
                             {'req': {'items': items, 'target_folder': '/music', 'backend': None}})
