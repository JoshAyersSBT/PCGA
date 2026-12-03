#!/usr/bin/env python3
"""Upgrade the PCGA portal to v0.19.74, preserving local non-UI code."""
import ast
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import upgrade_audio as audio
import upgrade_catalog as common

HERE = Path(__file__).resolve().parent

def fix_emulator(source):
    import re
    tree = ast.parse(source)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'emulator_player_html']
    if len(nodes) != 1:
        raise ValueError('Unsupported emulator route; no files changed')
    node = nodes[0]
    function = ast.get_source_segment(source, node)
    selectors = r'review-title-controls(?: select)?|review-title-preview(?: summary| video)?'
    pattern = re.compile(r'(?P<sel>\.(?:' + selectors + r'))\{(?P<body>[^{}]*)\}')
    updated, count = pattern.subn(lambda m: m.group('sel') + '{{' + m.group('body') + '}}', function)
    if count not in (0, 5) or (count == 0 and len(re.findall(r'\.(?:' + selectors + r')\{\{', function)) != 5):
        raise ValueError('Unsupported emulator CSS; no files changed')
    result = audio.replace_node(source, node, updated) if count else source
    check = ast.parse(updated)
    namespace = {}
    exec(compile(check, '<emulator-check>', 'exec'), namespace)
    namespace['emulator_player_html'](2)
    return result

def inject_playlist_routes(source):
    if 'def pcga_playlist_action(' in source:
        if 'def handle_playlists(self):' not in source:
            raise ValueError('Partial playlist integration; no files changed')
        return source
    helper = (HERE / 'tools/pcga-playlist-helper-v0.19.74.py').read_text(encoding='utf-8')
    handler = (HERE / 'tools/pcga-playlist-handler-v0.19.74.txt').read_text(encoding='utf-8')
    anchor = 'def valid_jellyfin_id(value: str) -> bool:'
    if source.count(anchor) != 1:
        raise ValueError('Unsupported Jellyfin backend; no files changed')
    source = source.replace(anchor,helper+'\n'+anchor,1)
    for method in ('GET','POST','DELETE'):
        anchor=f'    def do_{method}(self) -> None:\n        path = urlparse(self.path).path\n'
        if source.count(anchor) != 1:
            raise ValueError('Unsupported portal route handler; no files changed')
        source = source.replace(anchor,anchor+"        if path == '/api/jellyfin/music/playlists' or path.startswith('/api/jellyfin/music/playlists/'):\n            self.handle_playlists()\n            return\n",1)
    anchor='    def do_DELETE(self) -> None:'
    if source.count(anchor) != 1:
        raise ValueError('Unsupported DELETE handler; no files changed')
    return source.replace(anchor,handler+anchor,1)

def patched(source):
    desired = (HERE / 'tools/server-v0.19.74-reference.py').read_text(encoding='utf-8')
    current = ast.literal_eval(audio.literal(source, 'INDEX_HTML'))
    target = ast.literal_eval(audio.literal(desired, 'INDEX_HTML'))
    ver = ast.literal_eval(audio.literal(source, 'VERSION'))
    baselines = {f'0.19.{n}': (HERE / f'tools/portal-v0.19.{n}.html').read_text(encoding='utf-8') for n in range(49, 73)}
    if not ((ver in baselines and current == baselines[ver]) or (ver in ('0.19.73','0.19.74') and current in (baselines['0.19.72'],target))):
        raise ValueError('Installed portal differs from supported v0.19.49–v0.19.72 baselines; no files changed')
    if "'''" in target or target.endswith('\\'):
        raise ValueError('Unsupported portal literal')
    result = audio.replace_node(source, audio.literal(source, 'INDEX_HTML'), "r'''" + target + "'''")
    result = audio.replace_node(result, audio.literal(result, 'VERSION'), '"0.19.74"')
    result = fix_emulator(result)
    result = inject_playlist_routes(result)
    compile(result, 'server.py', 'exec')
    return result

def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run the upgrade with sudo')
    sys.dont_write_bytecode = True
    portal = common.STACK / 'status/server.py'
    before = portal.read_bytes()
    updated = patched(before.decode('utf-8')).encode('utf-8')
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('v0.19.74-' + stamp)
    backup.mkdir(parents=True, mode=0o700)
    shutil.copy2(portal, backup / 'server.py')
    (backup / 'restore.json').write_text(json.dumps([{'path': str(portal), 'backup': str(backup / 'server.py')}], indent=2))
    mode = portal.stat().st_mode & 0o777
    compose = common.compose()
    if (common.STACK / 'compose.soulbeet.yml').is_file():
        compose += ['-f', str(common.STACK / 'compose.soulbeet.yml')]
    common.VERSION = '0.19.72'
    try:
        common.atomic_write(portal, updated, mode)
        common.run(compose + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], timeout=90)
        common.validate_portal()
    except BaseException:
        common.atomic_write(portal, before, mode)
        common.run(compose + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], check=False, timeout=90)
        raise
    print('PCGA v0.19.74 installed. Backup:', backup)

if __name__ == '__main__':
    os.execv('/bin/bash', ['bash', str(HERE / 'upgrade.sh'), *sys.argv[1:]])
