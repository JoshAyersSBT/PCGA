#!/usr/bin/env python3
"""Standard PCGA incremental upgrade: theme polish and Soulbeet audio sources."""
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sys
import time
import ssl
import urllib.request

import upgrade_catalog as common

HERE = Path(__file__).resolve().parent
VERSION = '0.19.49'
STACK = common.STACK
SBIN = common.SBIN


def literal(source, name):
    nodes = [n.value for n in ast.parse(source).body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    if len(nodes) != 1:
        raise ValueError('Unsupported installed ' + name)
    return nodes[0]


def replace_node(source, node, replacement):
    data = source.encode('utf-8')
    lines = data.splitlines(keepends=True)
    start = sum(map(len, lines[:node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[:node.end_lineno - 1])) + node.end_col_offset
    return (data[:start] + replacement.encode('utf-8') + data[end:]).decode('utf-8')


def version(source, portal=False):
    node = literal(source, 'VERSION')
    if ast.literal_eval(node) not in ('0.19.42', '0.19.43', '0.19.48', VERSION):
        raise ValueError('Upgrade requires installed v0.19.42, v0.19.43 v0.19.48 or an identical v0.19.49 retry')
    result = replace_node(source, node, '"' + VERSION + '"')
    if portal:
        result = result.replace("const PORTAL_BUILD_VERSION='0.19.43'", "const PORTAL_BUILD_VERSION='0.19.49'", 1)
        result = result.replace("const PORTAL_BUILD_VERSION='0.19.48'", "const PORTAL_BUILD_VERSION='0.19.49'", 1)
    compile(result, 'versioned-component', 'exec')
    return result


def function_node(source, name, parent=None):
    nodes = ast.parse(source).body
    if parent:
        matches = [n for n in nodes if isinstance(n, ast.ClassDef) and n.name == parent]
        if len(matches) != 1:
            raise ValueError('Unsupported installed class ' + parent)
        nodes = matches[0].body
    matches = [n for n in nodes if isinstance(n, ast.FunctionDef) and n.name == name]
    if len(matches) != 1:
        raise ValueError('Unsupported installed function ' + name)
    return matches[0]


def guarded_function(source, original, replacement, name, parent=None, alternate=None):
    current_node = function_node(source, name, parent)
    current = ast.get_source_segment(source, current_node)
    before = ast.get_source_segment(original, function_node(original, name, parent))
    desired = ast.get_source_segment(replacement, function_node(replacement, name, parent))
    allowed = [before, desired]
    if alternate is not None:
        allowed.append(ast.get_source_segment(alternate, function_node(alternate, name, parent)))
    if current not in allowed:
        raise ValueError('Locally modified ' + (parent + '.' if parent else '') + name + '; no files changed')
    return replace_node(source, current_node, desired)


def patch_control(source):
    desired = (HERE / 'components/pcga-control').read_text(encoding='utf-8')
    # Recover the reviewed old functions from the release's preserved fixture.
    original = (HERE / 'tools/control-v0.19.43.txt').read_text(encoding='utf-8')
    previous = (HERE / 'tools/pcga-control-v0.19.42.txt').read_text(encoding='utf-8')
    result = source
    for name in ('compose_files', 'audio_get', 'action', 'audio_post', 'audio_state', '_audio_default_state'):
        try:
            result = guarded_function(result, original, desired, name, alternate=previous)
        except ValueError:
            prior = (HERE / 'tools/control-v0.19.48.txt').read_text(encoding='utf-8')
            result = guarded_function(result, original, desired, name, alternate=prior)
    # These functions are new since v0.19.42. Never overwrite an independent implementation.
    for name in ('radio_search', 'radio_favorites', 'radio_favorite', 'radio_count_click'):
        functions = [n for n in ast.parse(result).body if isinstance(n, ast.FunctionDef) and n.name == name]
        target = ast.get_source_segment(desired, function_node(desired, name))
        if not functions:
            result = result.replace('def audio_get(', target + '\n\ndef audio_get(', 1)
        elif len(functions) != 1 or ast.get_source_segment(result, functions[0]) != target:
            raise ValueError('Unsupported existing radio function: ' + name)
    names = [n for n in ast.parse(result).body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'RADIO_BROWSER_API' for t in n.targets)]
    if not names:
        result = result.replace('def radio_search(', 'RADIO_BROWSER_API = "https://de1.api.radio-browser.info"\n\ndef radio_search(', 1)
    elif len(names) != 1 or ast.literal_eval(names[0].value) != 'https://de1.api.radio-browser.info':
        raise ValueError('Unsupported radio provider configuration')
    node = literal(result, 'DOCKER_SERVICES')
    values = ast.literal_eval(node)
    for name in ('soulbeet', 'slskd', 'navidrome'):
        if name in values and values[name] != 'pcga-' + name:
            raise ValueError('Conflicting audio service mapping: ' + name)
        values[name] = 'pcga-' + name
    result = replace_node(result, node, json.dumps(values, indent=4))
    if not any(isinstance(n, ast.FunctionDef) and n.name == 'soulbeet_source' for n in ast.parse(result).body):
        node = function_node(desired, 'soulbeet_source')
        result = result.replace('def audio_get(', ast.get_source_segment(desired, node) + '\n\ndef audio_get(', 1)
    else:
        actual = ast.get_source_segment(result, function_node(result, 'soulbeet_source'))
        target = ast.get_source_segment(desired, function_node(desired, 'soulbeet_source'))
        if actual != target:
            raise ValueError('Unsupported existing audio source helper')
    return version(result)


def patch_portal(source):
    desired = (HERE / 'components/pcga-status-server.py').read_text(encoding='utf-8')
    original = (HERE / 'tools/server-v0.19.43.txt').read_text(encoding='utf-8')
    result = source
    for name, parent in [('main', None), ('proxy_control', 'Handler')]:
        prior = (HERE / 'tools/server-v0.19.48.txt').read_text(encoding='utf-8')
        result = guarded_function(result, original, desired, name, parent, alternate=prior)
    node = literal(result, 'INDEX_HTML')
    current = ast.literal_eval(node)
    target = ast.literal_eval(literal(desired, 'INDEX_HTML'))
    accepted = [target]
    for filename in ('portal-v0.19.42.html', 'portal-baseline.html', 'portal-ui1945.html', 'portal-v0.19.48.html'):
        accepted.append((HERE / 'tools' / filename).read_text(encoding='utf-8'))
    if current not in accepted:
        raise ValueError('Installed portal differs from the reviewed baseline or UI candidate; no files changed')
    if "'''" in target or target.endswith('\\'):
        raise ValueError('Unsafe HTML literal representation')
    result = replace_node(result, node, "r'''" + target + "'''")
    return version(result, portal=True)


def compose():
    return common.compose() + ['-f', str(STACK / 'compose.soulbeet.yml')]


def validate_source_proxy():
    context = ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
    for attempt in range(30):
        try:
            with urllib.request.urlopen('https://127.0.0.1:8445/', context=context, timeout=3) as response:
                if response.status != 200 or 'text/html' not in response.headers.get('Content-Type', ''):
                    raise RuntimeError('Soulbeet proxy did not serve its sign-in page')
            return
        except Exception:
            if attempt == 29:
                raise
            time.sleep(1)


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run sudo bash ./upgrade.sh')
    sys.dont_write_bytecode = True
    control_path = SBIN / 'pcga-control'
    portal_path = STACK / 'status/server.py'
    updates = {control_path: patch_control(control_path.read_text(encoding='utf-8')).encode(),
               portal_path: patch_portal(portal_path.read_text(encoding='utf-8')).encode(),
               STACK / 'status/pcga_soulbeet_proxy.py': (HERE / 'components/pcga_soulbeet_proxy.py').read_bytes(),
               SBIN / 'pcga-soulbeet': (HERE / 'components/pcga-soulbeet').read_bytes(),
               SBIN / 'pcga_soulbeet_client.py': (HERE / 'components/pcga_soulbeet_client.py').read_bytes(),
               SBIN / 'pcga_soulbeet_bridge.py': (HERE / 'components/pcga_soulbeet_bridge.py').read_bytes()}
    # Include the v0.19.43 NetBird enrollment prerequisites when upgrading v0.19.42.
    for name in ('pcga-netbird-remote', 'pcga-thin-client-bootstrap'):
        path = SBIN / name
        previous = (HERE / 'tools' / (name + '-v0.19.42.txt')).read_bytes()
        desired = (HERE / 'components' / name).read_bytes()
        existing = path.read_bytes()
        if existing not in (previous, desired):
            raise ValueError('Locally modified ' + name + '; no files changed')
        updates[path] = desired
    root = Path('/etc/pc-game-archive/archive-root').read_text().strip()
    archive = Path(root)
    if not archive.is_absolute() or '\n' in root or '"' in root or '$' in root:
        raise ValueError('Unsupported archive path')
    music = archive / 'media/library/music/soulbeet'
    template = (HERE / 'components/compose.soulbeet.yml').read_text()
    updates[STACK / 'compose.soulbeet.yml'] = template.replace('@PCGA_MUSIC_ROOT@', str(music)).encode()
    # Never silently adopt an independently managed source stack or occupied port.
    for name in ('soulbeet', 'slskd', 'navidrome'):
        existing = common.run(['docker', 'inspect', name], check=False)
        if existing.returncode == 0:
            raise RuntimeError('Existing standalone ' + name + ' requires an explicit migration; no files changed')
    for port in (8445, 9765, 4533, 5030):
        probe = socket.socket()
        try:
            probe.bind(('0.0.0.0', port))
        except OSError:
            # An installed, managed retry is allowed; Compose still validates bindings.
            if common.run(['docker', 'inspect', 'pcga-soulbeet'], check=False).returncode:
                raise RuntimeError(f'Port {port} is already occupied; no files changed')
        finally:
            probe.close()
    data = Path('/var/lib/pc-game-archive/audio-sources')
    if not data.exists() and shutil.disk_usage(archive).free < 5 * 1024**3:
        raise RuntimeError('At least 5 GiB free is required before adding audio source images')
    docker_root = common.run(['docker', 'info', '--format', '{{.DockerRootDir}}'], check=False).stdout.strip()
    if docker_root and Path(docker_root).is_absolute() and shutil.disk_usage(docker_root).free < 5 * 1024**3:
        raise RuntimeError('The Docker data filesystem needs at least 5 GiB free before pulling audio source images')
    common.VERSION = VERSION
    # Newly generated credentials must survive failed installs alongside any new
    # databases. Removing their encryption key would make a retry destructive.
    paths = list(updates)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('v' + VERSION + '-' + stamp)
    backup.mkdir(parents=True, mode=0o700)
    metadata = []
    for index, path in enumerate(paths):
        saved = backup / (str(index) + '-' + path.name)
        exists = path.is_file()
        if exists:
            shutil.copy2(path, saved)
        metadata.append({'path': str(path), 'backup': str(saved) if exists else None})
    (backup / 'restore.json').write_text(json.dumps(metadata, indent=2))
    common.log('Backup: ' + str(backup))
    running_before = {name: common.run(['docker', 'inspect', '-f', '{{.State.Running}}', 'pcga-' + name], check=False).stdout.strip() == 'true'
                      for name in ('soulbeet', 'slskd', 'navidrome')}
    try:
        for path, payload in updates.items():
            mode = path.stat().st_mode & 0o777 if path.exists() else (0o755 if path == SBIN / 'pcga-soulbeet' else 0o644)
            common.atomic_write(path, payload, mode)
        music.mkdir(parents=True, exist_ok=True)
        # Bootstrap stable secrets before Compose validates env_file paths.
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('pcga_soulbeet_bootstrap', str(SBIN / 'pcga-soulbeet'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        helper = importlib.util.module_from_spec(spec)
        loader.exec_module(helper)
        helper.bootstrap()
        # Use the established Compose selection and portal refresh conventions.
        common.run(compose() + ['config', '--quiet'], timeout=45)
        common.run(compose() + ['pull', 'soulbeet', 'slskd', 'navidrome'], timeout=900)
        result = helper.execute('start')
        if not result.get('running'):
            raise RuntimeError('Audio source containers did not remain running')
        if not result.get('appliance_account_ready'):
            raise RuntimeError('Navidrome appliance sign-in could not be provisioned; existing users were not reset')
        common.run(['systemctl', 'restart', 'pcga-control.service'])
        common.run(['systemctl', 'restart', 'pcga-thin-client-bootstrap.service'])
        common.run(compose() + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], timeout=90)
        common.validate_portal()
        validate_source_proxy()
        common.log('v' + VERSION + ' installed. Soulbeet account/source setup may still be required; see release notes.')
    except BaseException:
        common.log('Upgrade failed; restoring previous components and portal')
        try:
            logs = common.run(['docker', 'logs', '--tail', '120', 'pcga-status'], check=False, timeout=20)
            (backup / 'pcga-status-startup.log').write_text((logs.stdout + logs.stderr)[-40000:], encoding='utf-8')
            common.log('Portal startup logs saved in the root-only backup directory')
        except Exception:
            common.log('Portal startup logs could not be captured')
        for name, was_running in running_before.items():
            if not was_running:
                common.run(['docker', 'stop', 'pcga-' + name], check=False, timeout=60)
        for record in metadata:
            path = Path(record['path'])
            if record['backup']:
                shutil.copy2(record['backup'], path)
            elif path.exists():
                path.unlink()
        common.run(['systemctl', 'restart', 'pcga-control.service'], check=False)
        common.run(['systemctl', 'restart', 'pcga-thin-client-bootstrap.service'], check=False)
        common.run(common.compose() + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], check=False, timeout=90)
        raise


if __name__ == '__main__':
    main()
