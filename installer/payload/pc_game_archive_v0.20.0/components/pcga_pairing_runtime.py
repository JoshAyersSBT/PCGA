"""Host-owned configuration bridge for the unprivileged PCGA pairing daemon."""
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
try:
    import pwd
except ImportError:
    pwd = None  # Pure configuration tests also run on Windows.
import re
import ssl
import subprocess
from urllib.parse import urlsplit

VERSION = '0.20.0'
CONFIG = Path('/etc/pc-game-archive/device-pairing')
NETBIRD = Path('/etc/pc-game-archive/netbird')
OWNED_ENDPOINT = Path('/etc/pc-game-archive/netbird-server/endpoint.json')
OWNED_CA = Path('/etc/pc-game-archive/tls/pcga-ca.crt')


def private_ip(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in ipaddress.ip_network(block) for block in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('A private LAN IPv4 address is required')
    return str(address)


def management_origin(value):
    uri = urlsplit(value)
    if uri.scheme != 'https' or not uri.hostname or uri.username or uri.password or uri.path not in ('', '/') or uri.query or uri.fragment:
        raise ValueError('NetBird management must be an HTTPS origin')
    if len(value) > 512 or any(ch in value for ch in '\r\n'):
        raise ValueError('Invalid NetBird management origin')
    return value.rstrip('/')


def read_setting(path):
    return path.read_text().strip() if path.is_file() else ''


def settings(base, netbird=None):
    """Return a sanitized config and optional secret copy, without writing."""
    netbird = netbird or NETBIRD
    result = dict(base)
    token = read_setting(netbird / 'management-api-token')
    group = read_setting(netbird / 'mobile-group-id')
    if token and ('\n' in token or '\r' in token or len(token) > 4096):
        raise ValueError('Invalid server API credential')
    if group and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', group):
        raise ValueError('Invalid mobile group ID')
    saved = read_setting(netbird / 'enrollment-management-url') or read_setting(netbird / 'management-url')
    owned = json.loads(OWNED_ENDPOINT.read_text()).get('management_url', '') if OWNED_ENDPOINT.is_file() else ''
    # Existing credentials remain attached to their explicit provider. Never
    # silently send an existing Cloud token to a newly installed local server.
    result['management_url'] = management_origin(saved or ('https://api.netbird.io' if token else owned) or 'https://api.netbird.io')
    result.pop('management_ca_file', None)
    if owned and result['management_url'] == management_origin(owned):
        if urlsplit(owned).hostname != base.get('advertise_ip'):
            raise ValueError('Owned management must use the paired LAN host')
        if not OWNED_CA.is_file(): raise ValueError('Missing PCGA management CA')
        result['management_ca_file'] = str(CONFIG / 'management-ca.crt')
    result['auto_groups'] = [group] if group else []
    result['enrollment_enabled'] = bool(token and group)
    return result, token


def secret_write(path, payload, uid, gid, mode=0o600):
    temporary = path.with_name(path.name + '.new')
    # Open without following an existing temporary symlink.
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(payload); stream.flush(); os.fsync(stream.fileno())
        os.chown(temporary, uid, gid)
        temporary.chmod(mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def configure(restart=True):
    account = pwd.getpwnam('pcga-pairing')
    base = json.loads((CONFIG / 'config.json').read_text())
    updated, token = settings(base)
    if updated.get('management_ca_file'):
        pem = OWNED_CA.read_bytes()
        if len(pem) > 16384: raise ValueError('Management CA is too large')
        ssl.create_default_context(cadata=pem.decode('ascii'))
        secret_write(CONFIG / 'management-ca.crt', pem, 0, account.pw_gid, 0o640)
    if token:
        secret_write(CONFIG / 'netbird.token', (token + '\n').encode(), account.pw_uid, account.pw_gid)
    secret_write(CONFIG / 'config.json', (json.dumps(updated, indent=2) + '\n').encode(), 0, account.pw_gid, 0o640)
    if restart:
        subprocess.run(['systemctl', 'try-restart', 'pcga-pairing.service'], check=True, capture_output=True, timeout=30)
    return {'ok': True, 'configured': updated['enrollment_enabled'], 'version': VERSION,
            'detail': 'QR pairing is ready.' if updated['enrollment_enabled'] else 'Save the NetBird enrollment API token and mobile access group in Control Center → Remote Access.'}


def health():
    base = json.loads((CONFIG / 'config.json').read_text())
    host = private_ip(base['advertise_ip'])
    certificate = Path(base['certificate'])
    context = ssl.create_default_context(cafile=str(certificate)); context.check_hostname = False
    connection = http.client.HTTPSConnection(host, base['port'], context=context, timeout=5)
    try:
        connection.connect()
        pem = certificate.read_text()
        first = pem[pem.index('-----BEGIN CERTIFICATE-----'):pem.index('-----END CERTIFICATE-----') + len('-----END CERTIFICATE-----')]
        if hashlib.sha256(connection.sock.getpeercert(binary_form=True)).digest() != hashlib.sha256(ssl.PEM_cert_to_DER_cert(first)).digest():
            raise ValueError('Pairing identity changed')
        connection.request('GET', '/v1/info')
        response = connection.getresponse(); raw = response.read(8193)
        if response.status != 200 or len(raw) > 8192:
            raise ValueError('Invalid pairing health response')
        value = json.loads(raw)
        if value.get('version') != VERSION or not value.get('server_id'):
            raise ValueError('Pairing daemon did not refresh')
        return {'ok': True, 'version': VERSION, 'configured': value.get('configured') is True}
    finally:
        connection.close()


def main():
    import sys
    try:
        if os.geteuid() != 0:
            raise ValueError('Host administration requires root')
        command = sys.argv[1] if len(sys.argv) == 2 else ''
        if command not in ('configure', 'health'):
            raise ValueError('Expected configure or health')
        print(json.dumps(configure() if command == 'configure' else health()))
    except Exception:
        print(json.dumps({'ok': False, 'error': 'pairing-host-operation-failed',
            'detail': 'Check the server pairing configuration, permissions and service status.'}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
