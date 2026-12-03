#!/usr/bin/env python3
"""Guarded, rollback-capable v0.19.75 album-download upgrade."""
from __future__ import annotations
import ast
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import upgrade_audio as audio
import upgrade_catalog as common
import upgrade_ui as legacy

HERE = Path(__file__).resolve().parent


def patched(source: str) -> str:
    desired = (HERE / 'tools/portal-v0.19.75.html').read_text(encoding='utf-8')
    version = ast.literal_eval(audio.literal(source, 'VERSION'))
    if version == '0.19.75':
        current = ast.literal_eval(audio.literal(source, 'INDEX_HTML'))
        if current != desired or any(marker not in source for marker in (
            'def pcga_album_download_manifest(', 'def send_album_download(self, album_id):',
            "if path.startswith('/api/jellyfin/music/albums/'):",
        )):
            raise ValueError('Incomplete or locally modified v0.19.75 album UI; no files changed')
        return source
    prior = legacy.patched(source)
    old_html = (HERE / 'tools/portal-v0.19.74.html').read_text(encoding='utf-8')
    if ast.literal_eval(audio.literal(prior, 'INDEX_HTML')) != old_html:
        raise ValueError('Installed music UI differs from v0.19.74; no files changed')
    result = audio.replace_node(prior, audio.literal(prior, 'INDEX_HTML'), "r'''" + desired + "'''")
    result = audio.replace_node(result, audio.literal(result, 'VERSION'), '"0.19.75"')
    anchor = 'def valid_jellyfin_id(value: str) -> bool:'
    if result.count(anchor) != 1 or 'def pcga_album_download_manifest(' in result:
        raise ValueError('Unexpected album helper in server; no files changed')
    helper = (HERE / 'tools/pcga-album-download-helper-v0.19.75.py').read_text(encoding='utf-8')
    result = result.replace(anchor, helper + '\n' + anchor, 1)
    anchor = '    def handle_playlists(self):'
    if result.count(anchor) != 1 or 'def send_album_download(self,' in result:
        raise ValueError('Unexpected album handler in server; no files changed')
    handler = (HERE / 'tools/pcga-album-download-handler-v0.19.75.txt').read_text(encoding='utf-8')
    result = result.replace(anchor, handler + anchor, 1)
    anchor = '    def do_GET(self) -> None:\n        path = urlparse(self.path).path\n'
    if result.count(anchor) != 1:
        raise ValueError('Unsupported HTTP routing; no files changed')
    route = (HERE / 'tools/pcga-album-download-route-v0.19.75.txt').read_text(encoding='utf-8')
    result = result.replace(anchor, anchor + route, 1)
    compile(result, 'status/server.py', 'exec')
    return result


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run the upgrade with sudo')
    sys.dont_write_bytecode = True
    portal = common.STACK / 'status/server.py'
    before = portal.read_bytes()
    updated = patched(before.decode('utf-8')).encode('utf-8')
    if updated == before:
        print('PCGA v0.19.75 is already installed; no changes needed')
        return
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('v0.19.75-' + stamp)
    backup.mkdir(parents=True, mode=0o700)
    shutil.copy2(portal, backup / 'server.py')
    (backup / 'restore.json').write_text(json.dumps([{'path': str(portal), 'backup': str(backup / 'server.py')}], indent=2))
    mode = portal.stat().st_mode & 0o777
    compose = common.compose()
    if (common.STACK / 'compose.soulbeet.yml').is_file():
        compose += ['-f', str(common.STACK / 'compose.soulbeet.yml')]
    common.VERSION = '0.19.75'
    try:
        common.atomic_write(portal, updated, mode)
        common.run(compose + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], timeout=90)
        common.validate_portal()
    except BaseException:
        common.atomic_write(portal, before, mode)
        common.run(compose + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], check=False, timeout=90)
        raise
    print('PCGA v0.19.75 installed. Backup:', backup)

if __name__ == '__main__':
    main()
