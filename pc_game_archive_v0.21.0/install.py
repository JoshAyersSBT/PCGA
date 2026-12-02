#!/usr/bin/env python3
"""Upgrade PCGA 0.20.0 to 0.21.0 with Play! web integration and rollback."""
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import time
import urllib.request

HERE = Path(__file__).resolve().parent
VERSION = '0.21.0'
MARKER = '# PCGA Play! web integration 0.21.0'


def patch_server(source):
    if MARKER in source: return source
    version = next((ast.literal_eval(n.value) for n in ast.parse(source).body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'VERSION' for t in n.targets)), None)
    if version != '0.20.0': raise ValueError('The PCGA 0.21.0 upgrade requires PCGA 0.20.0')
    for old, new in (("VERSION = '0.20.0'", "VERSION = '0.21.0'"),
                     ("PORTAL_BUILD_VERSION='0.20.0'", "PORTAL_BUILD_VERSION='0.21.0'")):
        if source.count(old) != 1: raise ValueError('Unsupported portal version declaration')
        source = source.replace(old, new, 1)
    # The deployed 0.20.0 pairing upgrader also supports the original static
    # 0.19.30 Control Center label. Backend and frontend build must still be 0.20.0.
    displays = ('id="cc-system-version">0.20.0<', 'id="cc-system-version">0.19.30<')
    if sum(source.count(display) for display in displays) != 1:
        raise ValueError('Unsupported Control Center version display')
    for display in displays:
        source = source.replace(display, 'id="cc-system-version">0.21.0<', 1)
    required = ('normalize_romm_platform', 'normalize_romm_rom', 'emulator_capabilities', 'emulator_player_html')
    names = {n.name for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
    if not set(required) <= names: raise ValueError('Unsupported portal API')
    anchor = '\ndef bootstrap_ready(name):'
    if source.count(anchor) != 1: raise ValueError('Unsupported portal structure')
    source = source.replace(anchor, '\n' + (HERE / 'server-addon.py').read_text(encoding='utf-8') + '\n' + anchor, 1)
    for method in ('GET', 'HEAD'):
        anchor = f'    def do_{method}(self) -> None:\n'
        if source.count(anchor) != 1: raise ValueError('Unsupported HTTP handler')
        source = source.replace(anchor, anchor + f'        if serve_playjs(self, urlparse(self.path).path, head_only={method == "HEAD"}): return\n', 1)
    anchor = "info=d;if(!d.playable"
    if source.count(anchor) != 1: raise ValueError('Unsupported player initialization')
    source = source.replace(anchor, "info=d;if(d.engine==='playjs'&&d.player_url){{location.replace(d.player_url);return}}if(!d.playable", 1)
    source = source.replace('RomM + bundled EmulatorJS, managed by PCGA.', 'RomM + EmulatorJS and experimental Play! PS2, managed by PCGA.')
    compile(source, 'server.py', 'exec')
    return source


def patch_compose(source, assets):
    mount = f'      - "{assets.as_posix()}:/app/playjs:ro"\n'
    if '/app/playjs:' in source:
        if mount.strip() not in source: raise ValueError('Custom Play! mount requires review')
        return source
    match = re.search(r'^  pcga-status:\s*\n(?:(?!^  \S|^\S).)*?^    volumes:\s*\n', source, re.M | re.S)
    if not match: raise ValueError('No standard pcga-status volume list in compose.status.yml')
    return source[:match.end()] + mount + source[match.end():]


def verify_package():
    manifest = json.loads((HERE / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Package checksum mismatch: ' + name)


def compose(stack):
    files = ('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml',
             'compose.arm.yml','compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml',
             'compose.game-lan.yml','compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml')
    return ['docker','compose'] + [arg for name in files if (stack / name).is_file() for arg in ('-f',str(stack / name))]


def run(command, stack):
    return subprocess.run(command, cwd=stack, check=True, capture_output=True, text=True, timeout=120)


def atomic(path, data, mode=0o644, owner=None):
    temp = path.with_name(path.name + '.playjs-new')
    temp.write_bytes(data); temp.chmod(mode)
    if owner is not None: os.chown(temp, *owner)
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stack', type=Path, default=Path('/opt/pc-game-archive'))
    parser.add_argument('--check', action='store_true', help='Validate the package and show planned changes without installing')
    parser.add_argument('--source', type=Path, help='Patch a local portal into --output for review')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(); verify_package()
    if args.source:
        if not args.output: parser.error('--source requires --output')
        args.output.write_text(patch_server(args.source.read_text(encoding='utf-8')), encoding='utf-8'); return
    if args.output: parser.error('--output requires --source')
    stack = args.stack.resolve(); portal = stack / 'status/server.py'; config = stack / 'compose.status.yml'
    assets = stack / 'status/playjs-0.21.0'
    candidate = patch_server(portal.read_text(encoding='utf-8')); candidate_config = patch_compose(config.read_text(encoding='utf-8'), assets)
    print('Plan: install local Play! assets, enable RomM PS2 launch, recreate pcga-status only.')
    if args.check: print('Preflight passed. No files changed.'); return
    if os.name != 'posix' or os.geteuid() != 0: raise SystemExit('Run on the PCGA Linux host with sudo.')
    command = compose(stack)
    run(command + ['config','--quiet'], stack)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('v0.21.0-' + stamp); backup.mkdir(parents=True, mode=0o700)
    for path in (portal, config): shutil.copy2(path, backup / path.name)
    original = {path: (path.read_bytes(), path.stat().st_mode & 0o777, (path.stat().st_uid,path.stat().st_gid)) for path in (portal,config)}
    restart = command + ['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
    print('Backup:', backup)
    try:
        # Versioned immutable assets: never replace a runtime beneath a playing browser.
        if assets.exists():
            for file in (HERE / 'assets').iterdir():
                if not (assets / file.name).is_file() or (assets / file.name).read_bytes() != file.read_bytes():
                    raise ValueError('Existing versioned Play! assets differ')
        else: shutil.copytree(HERE / 'assets', assets)
        for file in assets.iterdir(): file.chmod(0o644)
        assets.chmod(0o755)
        for path, data in ((portal,candidate.encode()),(config,candidate_config.encode())):
            atomic(path,data,original[path][1],original[path][2])
        run(command + ['config','--quiet'], stack); run(restart, stack)
        context = ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
        last = None
        for attempt in range(20):
            try:
                for route in ('/health','/api/games/playjs/health','/api/games/playjs/Play.wasm'):
                    with urllib.request.urlopen('https://127.0.0.1:8443'+route,context=context,timeout=3) as response:
                        if response.status != 200: raise RuntimeError('Portal health check failed')
                        if route.endswith('playjs/health') and not json.load(response).get('available'): raise RuntimeError('Play! unavailable')
                last = None; break
            except Exception as error: last = error; time.sleep(1)
        if last: raise last
    except BaseException:
        for path,(data,mode,owner) in original.items(): atomic(path,data,mode,owner)
        run(restart, stack)
        print('Restored original portal and Compose configuration. Backup:', backup)
        raise
    print('PCGA 0.21.0 installed. Open Console Games → PlayStation 2 in the trusted HTTPS portal.')
    print('Rollback: restore server.py and compose.status.yml from', backup, 'and recreate pcga-status with the same Compose files.')


if __name__ == '__main__': main()
