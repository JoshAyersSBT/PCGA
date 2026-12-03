#!/usr/bin/env python3
"""Guarded PCGA 0.19.76 -> 0.20.0 upgrade with service/file rollback."""
from __future__ import annotations
import argparse
import ast
import datetime
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
VERSION = '0.20.0'
STACK = Path('/opt/pc-game-archive')
ETC = Path('/etc/pc-game-archive/device-pairing')
RUNTIME = Path('/opt/pcga-pairing/releases') / VERSION
UNIT = Path('/etc/systemd/system/pcga-pairing.service')
HOST_HELPER = Path('/usr/local/sbin/pcga-device-pairing')
NB_HELPER = Path('/usr/local/sbin/pcga-netbird-remote')
CONTROL = Path('/usr/local/sbin/pcga-control')
DNS_HELPER = Path('/usr/local/sbin/pcga-lan-dns')
PEER_ENTRYPOINT = Path('/usr/local/sbin/pcga-netbird-container-entrypoint')
PEER_CA = Path('/etc/pc-game-archive/netbird/pcga-ca.crt')


def patch_peer_entrypoint(source):
    current = (HERE / 'components/pcga-netbird-container-entrypoint').read_text()
    addition = current.split('set -eu\n', 1)[1].split('\nNETBIRD=', 1)[0]
    baseline = current.replace(addition, '', 1)
    if source not in (baseline, current):
        raise ValueError('Unrecognized NetBird peer entrypoint; no files changed')
    return current


def patch_dns(source):
    added = 'host-record=netbird.pcga.${ip},${ip}\n'
    reference = (HERE / 'components/pcga-lan-dns').read_text()
    if source == reference: return source
    if source != reference.replace(added, ''):
        raise ValueError('Unrecognized LAN DNS helper; no files changed')
    return reference
ADAPTER_BEGIN = '# PCGA QR adapter 0.20.0 BEGIN\n'
ADAPTER_END = '# PCGA QR adapter 0.20.0 END\n'


def literal(source, name):
    return next(node.value for node in ast.parse(source).body if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name for target in node.targets))


def replace_node(source, node, value):
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [value + '\n']
    return ''.join(lines)


def portal_html(*, legacy_version_display=False):
    baseline = (HERE / 'tools/server-v0.19.76-reference.py').read_text(encoding='utf-8')
    html = ast.literal_eval(literal(baseline, 'INDEX_HTML'))
    marker = '<section class="settings-card wide"><h2>NetBird</h2>'
    if html.count(marker) != 1 or html.count('</body>') != 1:
        raise ValueError('Unsupported reference portal structure')
    fragment = (HERE / 'tools/pairing/portal-pairing.html').read_text(encoding='utf-8')
    script = (HERE / 'tools/pairing/portal-pairing.js').read_text(encoding='utf-8')
    html = html.replace(marker, fragment + '\n' + marker).replace('</body>', '<script>\n' + script + '\n</script>\n</body>')
    field = '<input id="cc-nb-api-token" type="password" autocomplete="new-password" placeholder="NetBird API token">'
    field += '</div></div>'
    group = field + '<div class="settings-row"><div><label class="settings-label" for="cc-nb-mobile-group">Mobile access group ID</label><div class="settings-help">Required for QR enrollment. Choose the NetBird group granting intended mobile media access. Leave blank to keep a saved group. API credentials stay on the server.</div></div><div class="settings-control"><input id="cc-nb-mobile-group" type="text" autocomplete="off" placeholder="NetBird group ID"></div></div>'
    action = "req.api_token=document.getElementById('cc-nb-api-token')?.value||'';"
    if html.count(field) != 1 or html.count(action) != 1 or html.count("const PORTAL_BUILD_VERSION='0.19.76'") != 1:
        raise ValueError('Unsupported NetBird enrollment UI')
    entry = 'async function controlAction(name){'
    if html.count(entry) != 1: raise ValueError('Unsupported enrollment action handler')
    html = html.replace(entry, entry + "if(['netbird-configure-api','netbird-connect'].includes(name)&&location.protocol!=='https:'){showStatus('Use HTTPS','Open the trusted HTTPS portal before saving NetBird credentials.','warn',8000);return;}")
    if not legacy_version_display:
        display = '<strong id="cc-system-version">0.19.30</strong>'
        render = 'function renderControlCenter(){'
        if html.count(display) != 1 or html.count(render) != 1:
            raise ValueError('Unsupported system version display')
        html = html.replace(display, f'<strong id="cc-system-version">{VERSION}</strong>')
        html = html.replace(render, render + "document.getElementById('cc-system-version').textContent=latestStatus?.version||PORTAL_BUILD_VERSION;", 1)
    return html.replace(field, group).replace(action, action + "req.mobile_group_id=document.getElementById('cc-nb-mobile-group')?.value||'';").replace('Optional NetBird API token with setup-key permissions. PCGA creates one-use, 24-hour client keys and stores this token root-only.', 'NetBird API token with setup-key permissions. Leave blank to keep the saved credential. PCGA creates one-use, 24-hour client keys; the credential stays in protected server/service files.').replace('Enable client auto-enrollment', 'Save enrollment &amp; pairing').replace("const PORTAL_BUILD_VERSION='0.19.76'", "const PORTAL_BUILD_VERSION='0.20.0'")


def patched(source):
    version = ast.literal_eval(literal(source, 'VERSION'))
    adapter = (HERE / 'components/pcga_portal_pairing.py').read_text(encoding='utf-8').rstrip() + '\n'
    block = ADAPTER_BEGIN + adapter + ADAPTER_END
    target = portal_html()
    route = '        if urlparse(self.path).path == "/api/mobile-pairing":\n            return self.mobile_pairing()\n'
    secure = "if source_action in ('soulbeet-configure', 'netbird-configure-api', 'netbird-connect') and not isinstance(self.connection, ssl.SSLSocket):"
    if version == VERSION:
        existing_html = ast.literal_eval(literal(source, 'INDEX_HTML'))
        if existing_html not in (target, portal_html(legacy_version_display=True)) or source.count(block) != 1 or source.count(route) != 2 or secure not in source or 'class Handler(PairingPortalMixin, BaseHTTPRequestHandler):' not in source:
            raise ValueError('Incomplete or locally modified 0.20.0 pairing code; no files changed')
        if existing_html != target:
            source = replace_node(source, literal(source, 'INDEX_HTML'), "INDEX_HTML = r'''" + target + "'''")
            compile(source, 'status/server.py', 'exec')
        return source
    baseline = (HERE / 'tools/server-v0.19.76-reference.py').read_text(encoding='utf-8')
    if version != '0.19.76' or ast.literal_eval(literal(source, 'INDEX_HTML')) != ast.literal_eval(literal(baseline, 'INDEX_HTML')):
        raise ValueError('Requires the recognized 0.19.76 portal; no files changed')
    if "'''" in target: raise ValueError('Unsupported portal quoting; no files changed')
    source = replace_node(source, literal(source, 'INDEX_HTML'), "INDEX_HTML = r'''" + target + "'''")
    source = replace_node(source, literal(source, 'VERSION'), "VERSION = '0.20.0'")
    marker = 'class Handler(BaseHTTPRequestHandler):'
    if source.count(marker) != 1 or ADAPTER_BEGIN in source:
        raise ValueError('Unsupported installed handler; no files changed')
    source = source.replace(marker, block + '\nclass Handler(PairingPortalMixin, BaseHTTPRequestHandler):')
    for method in ('GET', 'POST'):
        marker = f'    def do_{method}(self) -> None:\n'
        if source.count(marker) != 1:
            raise ValueError('Unsupported route dispatcher; no files changed')
        source = source.replace(marker, marker + route, 1)
    old = "if source_action == 'soulbeet-configure' and not isinstance(self.connection, ssl.SSLSocket):"
    if source.count(old) != 1:
        raise ValueError('Unsupported HTTPS mutation guard; no files changed')
    source = source.replace(old, secure, 1)
    compile(source, 'status/server.py', 'exec')
    return source


def patch_control_version(source):
    """Update the patch installer's release identity, retaining host customizations."""
    node = literal(source, 'VERSION')
    version = ast.literal_eval(node)
    if version not in {VERSION, *(f'0.19.{minor}' for minor in range(49, 77))}:
        raise ValueError('Unsupported control plane version; no files changed')
    source = replace_node(source, node, 'VERSION = ' + repr(VERSION))
    compile(source, 'pcga-control', 'exec')
    return source


def patch_netbird(source):
    def function(text):
        node = next(node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef) and node.name == 'configure_api')
        return node, ast.get_source_segment(text, node)
    node, actual = function(source)
    baseline = (HERE / 'tools/netbird-remote-v0.19.76-reference.py').read_text(encoding='utf-8')
    desired = (HERE / 'tools/pairing/configure_api.py').read_text(encoding='utf-8').strip()
    previous = (HERE / 'tools/pairing/configure-api-v0.20.0-reference.py').read_text().strip()
    if actual not in (function(baseline)[1], previous, desired):
        raise ValueError('Locally modified NetBird enrollment helper; no files changed')
    source = replace_node(source, node, desired)
    version = ast.literal_eval(literal(source, 'VERSION'))
    if version not in ('0.19.43', VERSION):
        raise ValueError('Unsupported NetBird helper version; no files changed')
    source = replace_node(source, literal(source, 'VERSION'), "VERSION = '0.20.0'")
    compile(source, 'pcga-netbird-remote', 'exec')
    return source


def compose_patch(source, address):
    """Add owned settings to a recognized service block; preserve other YAML."""
    environment = {'PCGA_PAIRING_ORIGIN': f'https://{address}:8446',
        'PCGA_PAIRING_CERT_FILE': '/pcga/secrets/pairing-server.crt',
        'PCGA_PAIRING_TOKEN_FILE': '/pcga/secrets/pairing-portal-token'}
    volumes = ['/etc/pc-game-archive/device-pairing/server.crt:/pcga/secrets/pairing-server.crt:ro',
        '/etc/pc-game-archive/device-pairing/portal.token:/pcga/secrets/pairing-portal-token:ro']
    if not source.strip():
        return json.dumps({'services': {'pcga-status': {'environment': environment, 'volumes': volumes}}}, indent=2) + '\n'
    if source.lstrip().startswith('{'):
        data = json.loads(source); service = data.get('services', {}).get('pcga-status')
        if not isinstance(service, dict) or not isinstance(service.get('environment', {}), dict) or not isinstance(service.get('volumes', []), list):
            raise ValueError('Unsupported existing status Compose JSON')
        service.setdefault('environment', {}).update(environment)
        service.setdefault('volumes', [])
        for value in volumes:
            target = value.split(':')[1]
            if any(target in str(item) and item != value for item in service['volumes']):
                raise ValueError('Conflicting pairing secret mount')
            if value not in service['volumes']: service['volumes'].append(value)
        return json.dumps(data, indent=2) + '\n'
    lines = source.splitlines()
    starts = [i for i, line in enumerate(lines) if re.fullmatch(r'  pcga-status:\s*', line)]
    if len(starts) != 1:
        raise ValueError('Unsupported status Compose service layout; no files changed')
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() and not lines[i].lstrip().startswith('#') and len(lines[i]) - len(lines[i].lstrip()) <= 2), len(lines))
    service = lines[start:end]
    for key, values in (('environment', environment), ('volumes', volumes)):
        indices = [i for i, line in enumerate(service) if re.match(r'^    ' + key + r'\s*:', line)]
        if len(indices) > 1: raise ValueError('Duplicate Compose attribute')
        if not indices:
            service.append('    ' + key + ':'); index = len(service) - 1
        else:
            index = indices[0]
            if not re.fullmatch(r'    ' + key + r':\s*', service[index]):
                raise ValueError('Inline/anchored status Compose attributes need review; no files changed')
        stop = next((i for i in range(index + 1, len(service)) if service[i].strip() and not service[i].lstrip().startswith('#') and len(service[i]) - len(service[i].lstrip()) <= 4), len(service))
        block = service[index + 1:stop]
        if key == 'environment':
            entries = [line for line in block if line.strip() and not line.lstrip().startswith('#')]
            list_form = bool(entries and entries[0].startswith('      - '))
            for name, value in values.items():
                matches = [i for i, line in enumerate(block) if re.search(r'\b' + name + r'\b', line)]
                entry = '      - ' + json.dumps(name + '=' + value) if list_form else '      ' + name + ': ' + json.dumps(value)
                if len(matches) > 1: raise ValueError('Duplicate pairing environment setting')
                if matches: block[matches[0]] = entry
                else: block.append(entry)
        else:
            for value in values:
                target = value.split(':')[1]
                matches = [line for line in block if target in line]
                if matches and not any(value in line for line in matches): raise ValueError('Conflicting pairing secret mount')
                if not matches: block.append('      - ' + json.dumps(value))
        service[index + 1:stop] = block
    lines[start:end] = service
    return '\n'.join(lines) + '\n'


def atomic(path, payload, mode, owner=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.pcga-0200.new')
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(payload); output.flush(); os.fsync(output.fileno())
        temporary.chmod(mode)
        if owner and hasattr(os, 'chown'): os.chown(temporary, *owner)
        os.replace(temporary, path)
    finally: temporary.unlink(missing_ok=True)


def transaction(updates, extra_paths, backup, prepare, activate, validate, stop_new, restore_services):
    """Back up before activation and restore every tracked file on failure."""
    backup.mkdir(parents=True, mode=0o700)
    metadata = []
    for index, path in enumerate(dict.fromkeys([*updates, *extra_paths])):
        if path.is_symlink(): raise ValueError('Refusing a symlinked managed file: ' + str(path))
        exists = path.is_file(); state = path.stat() if exists else None
        saved = backup / (str(index) + '-' + path.name)
        if exists: atomic(saved, path.read_bytes(), 0o600)
        metadata.append({'path': str(path), 'backup': str(saved) if exists else None,
            'mode': state.st_mode & 0o777 if exists else None, 'uid': state.st_uid if exists else None, 'gid': state.st_gid if exists else None})
    atomic(backup / 'restore.json', (json.dumps(metadata, indent=2) + '\n').encode(), 0o600)
    owners = {Path(record['path']): (record['uid'], record['gid']) for record in metadata if record['backup']}
    try:
        for path, (payload, mode) in updates.items(): atomic(path, payload, mode, owners.get(path))
        prepare(); activate(); validate()
    except BaseException as failure:
        rollback_errors = []
        try: stop_new()
        except Exception as error: rollback_errors.append(type(error).__name__)
        for record in reversed(metadata):
            path = Path(record['path'])
            try:
                if record['backup']:
                    atomic(path, Path(record['backup']).read_bytes(), record['mode'], (record['uid'], record['gid']))
                else: path.unlink(missing_ok=True)
            except Exception as error: rollback_errors.append(type(error).__name__)
        try: restore_services()
        except Exception as error: rollback_errors.append(type(error).__name__)
        if rollback_errors: raise RuntimeError('Upgrade failed; rollback needs attention. Protected backup: ' + str(backup)) from failure
        raise


def host_plan(address=None):
    import upgrade_catalog as common
    common.STACK = STACK
    portal = STACK / 'status/server.py'
    helper = NB_HELPER
    # Parse and guard application changes before creating a runtime or secrets.
    candidate = patched(portal.read_text(encoding='utf-8'))
    peer = patch_netbird(helper.read_text(encoding='utf-8'))
    control = CONTROL
    control_candidate = patch_control_version(control.read_text(encoding='utf-8'))
    interfaces = json.loads(common.run(['ip', '-j', '-4', 'address', 'show']).stdout)
    physical = []
    for interface in interfaces:
        if re.match(r'^(lo$|docker|br-|veth|virbr|tailscale|netbird|wt|zt|tun|tap|wg)', interface['ifname']): continue
        for info in interface.get('addr_info', []):
            if info.get('family') == 'inet' and info.get('scope') == 'global':
                physical.append((info['local'], str(ipaddress.ip_network(f"{info['local']}/{info['prefixlen']}", strict=False))))
    env = (STACK / '.env').read_text() if (STACK / '.env').is_file() else ''
    saved = re.findall(r'^PCGA_LAN_IP=(.*)$', env, re.M)
    portal_ports = re.findall(r'^STATUS_PORT=(.*)$', env, re.M)
    portal_port = int(portal_ports[-1].strip().strip('"\'')) if portal_ports else 8098
    if not 1 <= portal_port <= 65535: raise ValueError('Invalid existing portal port')
    address = address or (saved[-1].strip().strip('"\'') if saved else '')
    if not address and len(physical) == 1: address = physical[0][0]
    sys.path.insert(0, str(HERE / 'components'))
    import pcga_pairing_runtime as runtime
    address = runtime.private_ip(address)
    if address not in [item[0] for item in physical]: raise ValueError('Choose a live physical LAN address with --lan-ip; no files changed')
    networks = {network for ip, network in physical if ip == address}
    attached = json.loads(common.run(['docker', 'inspect', 'pcga-status']).stdout)[0]['NetworkSettings']['Networks']
    for name in attached:
        rows = json.loads(common.run(['docker', 'network', 'inspect', name]).stdout)
        for entry in (rows[0].get('IPAM', {}).get('Config') or []):
            block = ipaddress.ip_network(entry.get('Subnet', '0.0.0.0/0'))
            if block.version == 4 and any(block.subnet_of(ipaddress.ip_network(r)) for r in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')): networks.add(str(block))
    compose_file = STACK / 'compose.status.yml'
    compose = compose_patch(compose_file.read_text() if compose_file.exists() else '', address)
    config = {'name': 'PCGA', 'advertise_ip': address, 'bind': address, 'port': 8446, 'portal_port': portal_port,
        'allowed_lan_cidrs': sorted(networks), 'state_dir': '/var/lib/pcga-pairing',
        'certificate': str(ETC / 'server.crt'), 'private_key': str(ETC / 'server.key'),
        'portal_token_file': str(ETC / 'portal.token'), 'netbird_token_file': str(ETC / 'netbird.token')}
    legacy = Path('/etc/pcga-pairing')
    if not (ETC / 'config.json').exists() and any((legacy / name).exists() for name in ('config.json', 'server.key', 'portal.token')):
        raise ValueError('Standalone pairing identity exists. Preserve/migrate it before the integrated update; no files changed')
    for network in networks:
        if not any(ipaddress.ip_network(network).subnet_of(ipaddress.ip_network(block)) for block in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
            raise ValueError('LAN subnet must be an explicit private IPv4 subnet')
    if (ETC / 'config.json').is_file():
        existing = json.loads((ETC / 'config.json').read_text())
        for key in ('state_dir', 'certificate', 'private_key', 'portal_token_file', 'netbird_token_file'):
            if existing.get(key) != config[key]: raise ValueError('Custom pairing paths need review; no files changed')
    runtime.settings(config)  # Reject malformed existing enrollment policy before installation.
    updates = {portal: (candidate.encode(), portal.stat().st_mode & 0o777),
        control: (control_candidate.encode(), control.stat().st_mode & 0o777),
        helper: (peer.encode(), helper.stat().st_mode & 0o777), compose_file: (compose.encode(), compose_file.stat().st_mode & 0o777 if compose_file.exists() else 0o644),
        UNIT: ((HERE / 'components/pcga-pairing.service').read_bytes(), 0o644),
        Path('/etc/systemd/system/pcga-netbird-server.service'): ((HERE / 'components/pcga-netbird-server.service').read_bytes(), 0o644),
        Path('/usr/local/sbin/pcga_netbird_server.py'): ((HERE / 'components/pcga_netbird_server.py').read_bytes(), 0o755),
        HOST_HELPER: ((HERE / 'components/pcga-device-pairing').read_bytes(), 0o755)}
    if DNS_HELPER.is_file():
        updates[DNS_HELPER] = (patch_dns(DNS_HELPER.read_text()).encode(), DNS_HELPER.stat().st_mode & 0o777)
    if PEER_ENTRYPOINT.is_file():
        updates[PEER_ENTRYPOINT] = (patch_peer_entrypoint(PEER_ENTRYPOINT.read_text()).encode(), PEER_ENTRYPOINT.stat().st_mode & 0o777)
    return common, runtime, config, updates


def ensure_runtime_venv(common, runtime, unit):
    python = runtime / 'venv/bin/python'
    if python.is_file() and common.run([str(python), '-m', 'pip', '--version'], check=False).returncode == 0:
        return
    if unit.is_file() and str(runtime / 'venv') in unit.read_text():
        raise RuntimeError('Installed runtime is incomplete; refusing to modify a referenced environment')
    # Debian may leave bin/python behind even when ensurepip failed. A retry
    # must check pip and rerun venv rather than treating that file as success.
    interpreter = sys.executable
    probe = common.run([interpreter, '-c', 'import venv, ensurepip'], check=False)
    if probe.returncode:
        package = f'python{sys.version_info.major}.{sys.version_info.minor}-venv'
        if not shutil.which('apt-get'):
            raise RuntimeError('Install venv/ensurepip support for this Python and rerun; active files unchanged')
        common.run(['apt-get', 'install', '--yes', '--no-install-recommends', package], timeout=300)
    common.run([interpreter, '-m', 'venv', str(runtime / 'venv')], timeout=90)
    common.run([str(python), '-m', 'pip', '--version'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=STACK / 'status/server.py')
    parser.add_argument('--output', type=Path, help='Write only a patched candidate for review')
    parser.add_argument('--check', action='store_true', help='Read-only installed compatibility check')
    parser.add_argument('--lan-ip', help='Explicit live private server LAN IPv4 address')
    args = parser.parse_args()
    if args.output:
        args.output.write_text(patched(args.source.read_text(encoding='utf-8')), encoding='utf-8', newline='\n')
        print('Candidate written; no installed files changed.'); return
    if args.source != STACK / 'status/server.py': raise ValueError('Use --output for alternate source files')
    common, runtime, config, updates = host_plan(args.lan_ip)
    check_compose = common.compose()
    if (STACK / 'compose.soulbeet.yml').is_file(): check_compose += ['-f', str(STACK / 'compose.soulbeet.yml')]
    common.run(check_compose + ['config', '--quiet'], timeout=45)
    if args.check:
        print('0.20.0 compatibility check passed; no files changed.'); return
    if not hasattr(os, 'geteuid') or os.geteuid() != 0: raise RuntimeError('Run sudo bash upgrade.sh')
    os.umask(0o022)  # Runtime code/venv are readable by the unprivileged daemon.
    for command in ('openssl', 'systemctl', 'curl'):
        if not shutil.which(command): raise RuntimeError(command + ' is required; active files unchanged')
    # Build a versioned runtime before touching the active unit or portal.
    RUNTIME.mkdir(parents=True, exist_ok=True)
    for directory in (RUNTIME, RUNTIME.parent, RUNTIME.parent.parent): directory.chmod(0o755)
    for name in ('pcga_pairing.py', 'pcga_pairing_runtime.py', 'requirements.txt'):
        updates[RUNTIME / name] = ((HERE / 'components' / name).read_bytes(), 0o644)
    ensure_runtime_venv(common, RUNTIME, UNIT)
    requirement_hash = hashlib.sha256((HERE / 'components/requirements.txt').read_bytes()).hexdigest()
    dependency_stamp = RUNTIME / 'venv/.pcga-requirements.sha256'
    if not dependency_stamp.is_file() or dependency_stamp.read_text().strip() != requirement_hash:
        if UNIT.is_file() and str(RUNTIME / 'venv') in UNIT.read_text():
            raise ValueError('Active versioned runtime dependencies differ; use a new release version')
        common.run([str(RUNTIME / 'venv/bin/python'), '-m', 'pip', 'install', '--disable-pip-version-check', '-r', str(HERE / 'components/requirements.txt')], timeout=300)
        atomic(dependency_stamp, (requirement_hash + '\n').encode(), 0o600)
    import pwd
    try: account = pwd.getpwnam('pcga-pairing')
    except KeyError:
        common.run(['useradd', '--system', '--user-group', '--home-dir', '/var/lib/pcga-pairing', '--shell', '/usr/sbin/nologin', 'pcga-pairing'])
        account = pwd.getpwnam('pcga-pairing')
    ETC.mkdir(parents=True, exist_ok=True, mode=0o750)
    ETC.chmod(0o750); os.chown(ETC, 0, account.pw_gid)
    # Identity material is stable across upgrades, failures and retries.
    if (ETC / 'server.key').exists() != (ETC / 'server.crt').exists(): raise ValueError('Incomplete pairing TLS identity; restore it before upgrading')
    if not (ETC / 'server.key').exists():
        common.run(['openssl', 'req', '-x509', '-newkey', 'rsa:3072', '-sha256', '-days', '365', '-nodes', '-subj', '/CN=PCGA device pairing',
            '-addext', 'subjectAltName=IP:' + config['advertise_ip'], '-keyout', str(ETC / 'server.key'), '-out', str(ETC / 'server.crt')], timeout=45)
    if not (ETC / 'portal.token').exists(): atomic(ETC / 'portal.token', (secrets.token_urlsafe(48) + '\n').encode(), 0o600)
    for name in ('server.key', 'portal.token'):
        path = ETC / name
        if path.is_symlink(): raise ValueError('Refusing a symlinked pairing identity')
        path.chmod(0o640 if name == 'portal.token' else 0o600)
        os.chown(path, 0 if name == 'portal.token' else account.pw_uid, account.pw_gid)
    (ETC / 'server.crt').chmod(0o644)
    prior_active = common.run(['systemctl', 'is-active', 'pcga-pairing.service'], check=False).stdout.strip() == 'active'
    prior_enabled = common.run(['systemctl', 'is-enabled', 'pcga-pairing.service'], check=False).stdout.strip() == 'enabled'
    server_active = common.run(['systemctl', 'is-active', 'pcga-netbird-server.service'], check=False).stdout.strip() == 'active'
    server_enabled = common.run(['systemctl', 'is-enabled', 'pcga-netbird-server.service'], check=False).stdout.strip() == 'enabled'
    dns_active = common.run(['systemctl', 'is-active', 'pcga-lan-dns.service'], check=False).stdout.strip() == 'active'
    import pcga_netbird_server as owned_server
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('v0.20.0-' + stamp)
    def compose():
        command = common.compose()
        if (STACK / 'compose.soulbeet.yml').is_file(): command += ['-f', str(STACK / 'compose.soulbeet.yml')]
        return command
    restart = lambda: common.run(compose() + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], timeout=90)
    def prepare():
        owned_server.prepare(config['advertise_ip'])
        PEER_CA.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic(PEER_CA, (owned_server.TLS / 'pcga-ca.crt').read_bytes(), 0o644, (0, 0))
        atomic(ETC / 'config.json', (json.dumps(config, indent=2) + '\n').encode(), 0o640, (0, account.pw_gid))
        runtime.configure(restart=False)
        common.run(compose() + ['config', '--quiet'], timeout=45)
    def activate():
        common.run(['systemctl', 'daemon-reload'])
        common.run(['systemctl', 'restart', 'pcga-control.service'])
        common.run(['systemctl', 'enable', 'pcga-netbird-server.service'])
        common.run(['systemctl', 'restart', 'pcga-netbird-server.service'], timeout=1260)
        common.run(['systemctl', 'enable', 'pcga-pairing.service'])
        common.run(['systemctl', 'restart', 'pcga-pairing.service'])
        if dns_active: common.run(['systemctl', 'restart', 'pcga-lan-dns.service'])
        restart()
    def validate():
        # This release does not restart or change the thin-client bootstrap.
        import urllib.request, ssl
        context = ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
        for attempt in range(30):
            try:
                with urllib.request.urlopen('https://127.0.0.1:8443/api/status', context=context, timeout=3) as response:
                    if json.load(response).get('version') != VERSION: raise ValueError('Portal did not refresh')
                with urllib.request.urlopen('https://127.0.0.1:8443/api/control/health', context=context, timeout=3) as response:
                    if json.load(response).get('version') != VERSION: raise ValueError('Patch installer did not refresh')
                runtime.health(); owned_server.status(); return
            except Exception:
                if attempt == 29: raise
                time.sleep(1)
    def stop_new():
        common.run(['systemctl', 'stop', 'pcga-pairing.service'], check=False)
        common.run(['systemctl', 'disable', 'pcga-pairing.service'], check=False)
        common.run(['systemctl', 'stop', 'pcga-netbird-server.service'], check=False, timeout=120)
        common.run(['systemctl', 'disable', 'pcga-netbird-server.service'], check=False)
    def restore_services():
        common.run(['systemctl', 'daemon-reload'])
        common.run(['systemctl', 'restart', 'pcga-control.service'])
        if prior_enabled: common.run(['systemctl', 'enable', 'pcga-pairing.service'])
        if prior_active: common.run(['systemctl', 'start', 'pcga-pairing.service'])
        if server_enabled: common.run(['systemctl', 'enable', 'pcga-netbird-server.service'])
        if server_active: common.run(['systemctl', 'start', 'pcga-netbird-server.service'], timeout=1260)
        if dns_active: common.run(['systemctl', 'restart', 'pcga-lan-dns.service'])
        restart()
    owned_configs = [owned_server.CONFIG / name for name in ('config.json', 'gateway.conf', 'endpoint.json')]
    owned_configs.append(owned_server.STACK / 'compose.json')
    transaction(updates, [ETC / 'config.json', ETC / 'netbird.token', ETC / 'management-ca.crt', PEER_CA, *owned_configs], backup, prepare, activate, validate, stop_new, restore_services)
    print('PCGA 0.20.0 installed. Backup:', backup)
    print('Self-hosted NetBird is healthy at https://' + config['advertise_ip'] + ':9443 (LAN-only).')
    print('Sign in as admin@pcga.local using sudo cat /etc/pc-game-archive/netbird-server/admin-password.')
    print('Complete its local API/group setup before QR pairing. Android 0.6 or later is required for the private CA.')


if __name__ == '__main__':
    main()
