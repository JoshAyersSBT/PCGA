"""Narrow, server-side album operations for the PCGA Soulbeet integration.

Installed as part of the PCGA audio-source control plane.
"""
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import time

from pcga_soulbeet_client import SoulbeetClient, SoulbeetError


def read_env(path):
    values = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        name, sep, value = line.partition('=')
        if sep:
            parsed = shlex.split(value)
            values[name] = parsed[0] if parsed else ''
    return values


class AlbumBridge:
    def __init__(self, client, cache_dir):
        self.client = client
        self.cache_dir = Path(cache_dir)

    def _load(self, token):
        if not re.fullmatch(r'[a-f0-9]{48}', str(token)):
            raise SoulbeetError('Invalid source search')
        path = self.cache_dir / (token + '.json')
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise SoulbeetError('Source search expired; search again') from None
        if time.time() - record['created'] > 900:
            path.unlink(missing_ok=True)
            raise SoulbeetError('Source search expired; search again')
        return record

    def _save(self, token, record):
        self.cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.cache_dir / (token + '.json')
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(record, stream)

    def search(self, query):
        result = self.client.search_albums(query)
        return {'ok': True, 'albums': result['results']}

    def start(self, album_id):
        details = self.client.album_details(album_id)
        query = details['album']
        search_id = self.client.find_sources(query)
        token = secrets.token_hex(24)
        if self.cache_dir.is_dir():
            for path in self.cache_dir.iterdir():
                try:
                    if re.fullmatch(r'[a-f0-9]{48}\.(json|submitted)', path.name) and time.time() - path.stat().st_mtime > 900:
                        path.unlink(missing_ok=True)
                except OSError:
                    pass
        self._save(token, {'created': time.time(), 'search_id': search_id, 'groups': []})
        return {'ok': True, 'search': token}

    def poll(self, token):
        record = self._load(token)
        results = self.client.poll_sources(record['search_id'])
        record['groups'] = results.get('groups') or []
        self._save(token, record)
        groups = []
        for index, group in enumerate(record['groups']):
            groups.append({key: group.get(key) for key in
                           ('source', 'title', 'artist', 'item_count', 'total_size', 'quality', 'score')})
            groups[-1]['index'] = index
        return {'ok': True, 'state': results.get('state'), 'groups': groups}

    def queue(self, token, index):
        record = self._load(token)
        if type(index) is not int or not 0 <= index < len(record['groups']):
            raise SoulbeetError('Select a source from the current search')
        folder = self.client.ensure_album_folder()
        if folder.get('path', '').rstrip('/') != '/music':
            raise SoulbeetError('The PCGA music folder is unavailable')
        items = record['groups'][index].get('items')
        if not isinstance(items, list) or not items:
            raise SoulbeetError('The selected source has no files')
        # A queue request must not be submitted twice, even if the upstream
        # connection drops after accepting it. A fresh search permits retry.
        lock_path = self.cache_dir / (token + '.submitted')
        try:
            fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise SoulbeetError('This search has already been submitted; start a new search') from None
        os.close(fd)
        result = self.client.queue_album(items)
        return {'ok': True, 'queued': result}


def album_operation(operation, payload, credentials_path, slskd_path, cache_dir):
    """Authenticate using root-only appliance secrets and run a narrow operation."""
    credentials = read_env(credentials_path)
    slskd = read_env(slskd_path)
    client = SoulbeetClient(credentials['PCGA_APPLIANCE_ADMIN_USER'],
                            credentials['PCGA_APPLIANCE_ADMIN_PASSWORD'])
    client.login()
    client.ensure_slskd(slskd['SLSKD_API_KEY'])
    bridge = AlbumBridge(client, cache_dir)
    if operation == 'album-search':
        return bridge.search(payload.get('query', ''))
    if operation == 'album-sources':
        return bridge.start(payload.get('album_id', ''))
    if operation == 'album-poll':
        return bridge.poll(payload.get('search', ''))
    if operation == 'album-queue':
        return bridge.queue(payload.get('search', ''), payload.get('index'))
    raise SoulbeetError('Unsupported album operation')
