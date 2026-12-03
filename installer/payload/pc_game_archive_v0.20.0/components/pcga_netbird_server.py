#!/usr/bin/env python3
"""PCGA-owned, private-LAN NetBird control plane. Never falls back to Cloud."""
import argparse
import contextlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import time
import warnings
try:
    import fcntl
except ImportError:
    fcntl = None

CONFIG = Path('/etc/pc-game-archive/netbird-server')
STACK = Path('/opt/pc-game-archive/netbird-server')
TLS = Path('/etc/pc-game-archive/tls')
STATE = Path('/var/lib/pc-game-archive/netbird-server')
IMAGES = {
    'server': 'netbirdio/netbird-server@sha256:541ecef7e98a66b17411d44e9d4dcfdb65913415f39b3b944b8e7e748f997f1d',
    'dashboard': 'netbirdio/dashboard@sha256:203b2dc90dc20d3fd45729caac7c922deb399586a68202e0a35be099720bac7d',
    'gateway': 'nginx@sha256:a8b39bd9cf0f83869a2162827a0caf6137ddf759d50a171451b335cecc87d236',
}


def run(args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=kwargs.get('timeout', 60))
    if result.returncode: raise RuntimeError('NetBird server operation failed; inspect its Docker logs on the host')
    return result


def address(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in ipaddress.ip_network(block) for block in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('A private LAN IPv4 address is required')
    return str(ip)


def write(path, payload, mode=0o600):
    temporary = path.with_name(path.name + '.new')
    with temporary.open('x', encoding='utf-8') as stream:
        os.chmod(temporary, mode); stream.write(payload); stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


def compose():
    return ['docker', 'compose', '--project-name', 'pcga-netbird-server', '-f', str(STACK / 'compose.json')]


def password_hash(password):
    """NetBird's static owner field requires bcrypt, never a plain password."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            import crypt
        if crypt.METHOD_BLOWFISH in crypt.methods:
            value = crypt.crypt(password, crypt.mksalt(crypt.METHOD_BLOWFISH, rounds=4096))
            if value and value.startswith(('$2a$', '$2b$', '$2y$')): return value
    except (ImportError, AttributeError): pass
    try:
        result = subprocess.run(['htpasswd', '-niB', '-C', '12', 'pcga'], input=password + '\n', text=True, capture_output=True, timeout=30)
        value = result.stdout.strip().partition(':')[2]
        if result.returncode == 0 and value.startswith(('$2a$', '$2b$', '$2y$')): return value
    except FileNotFoundError: pass
    raise RuntimeError('Bcrypt provisioning needs system crypt support or apache2-utils (htpasswd)')


def generate(ip, material, seed_owner=True):
    ip = address(ip); origin = f'https://{ip}:9443'; alias = 'netbird.pcga.' + ip
    server = {'server': {'listenAddress': ':80', 'exposedAddress': origin, 'stunPorts': [13478],
        'metricsPort': 9090, 'healthcheckAddress': ':9000', 'logLevel': 'info', 'logFile': 'console',
        'dataDir': '/var/lib/netbird', 'authSecret': material['relay'],
        'disableAnonymousMetrics': True, 'disableGeoliteUpdate': True,
        'auth': {'issuer': origin + '/oauth2', 'localAuthDisabled': False, 'signKeyRefreshEnabled': True,
            'sessionCookieEncryptionKey': material['cookie'],
            'dashboardRedirectURIs': [origin + '/nb-auth', origin + '/nb-silent-auth'],
            'cliRedirectURIs': ['http://localhost:53000/'],
            },
        'reverseProxy': {'trustedHTTPProxiesCount': 1},
        'store': {'engine': 'sqlite', 'encryptionKey': material['store']}}}
    if seed_owner:
        value = material['admin_hash']
        if not value.startswith(('$2a$', '$2b$', '$2y$')) or len(value) != 60:
            raise ValueError('Initial administrator credential must be bcrypt')
        server['server']['auth']['owner'] = {'email': 'admin@pcga.local', 'password': value}
    env = {'NETBIRD_MGMT_API_ENDPOINT': origin, 'NETBIRD_MGMT_GRPC_API_ENDPOINT': origin,
        'AUTH_AUDIENCE': 'netbird-dashboard', 'AUTH_CLIENT_ID': 'netbird-dashboard',
        'AUTH_CLIENT_SECRET': '', 'AUTH_AUTHORITY': origin + '/oauth2', 'USE_AUTH0': 'false',
        'AUTH_SUPPORTED_SCOPES': 'openid profile email groups', 'AUTH_REDIRECT_URI': '/nb-auth',
        'AUTH_SILENT_REDIRECT_URI': '/nb-silent-auth', 'LETSENCRYPT_DOMAIN': 'none', 'NGINX_SSL_PORT': '443'}
    common = {'restart': 'unless-stopped', 'logging': {'driver': 'json-file', 'options': {'max-size': '10m', 'max-file': '3'}}}
    services = {
        'server': {**common, 'image': IMAGES['server'], 'container_name': 'pcga-netbird-server',
            'command': ['--config', '/etc/netbird/config.yaml'],
            'environment': {'SSL_CERT_FILE': '/etc/pcga/ca.crt'},
            'ports': [f'{ip}:13478:13478/udp'],
            'volumes': [str(CONFIG / 'config.json') + ':/etc/netbird/config.yaml:ro', str(TLS / 'pcga-ca.crt') + ':/etc/pcga/ca.crt:ro', str(STATE) + ':/var/lib/netbird']},
        'dashboard': {**common, 'image': IMAGES['dashboard'], 'container_name': 'pcga-netbird-dashboard', 'environment': env},
        'gateway': {**common, 'image': IMAGES['gateway'], 'container_name': 'pcga-netbird-gateway',
            'depends_on': ['server', 'dashboard'], 'ports': [f'{ip}:9443:8443/tcp'],
            'volumes': [str(CONFIG / 'gateway.conf') + ':/etc/nginx/conf.d/default.conf:ro',
                str(CONFIG / 'server.crt') + ':/etc/pcga/server.crt:ro', str(CONFIG / 'server.key') + ':/etc/pcga/server.key:ro']}}
    nginx = '''upstream netbird_server { server server:80; }
upstream netbird_dashboard { server dashboard:80; }
server {
 listen 8443 ssl;
 http2 on;
 server_name _;
 ssl_certificate /etc/pcga/server.crt;
 ssl_certificate_key /etc/pcga/server.key;
 ssl_protocols TLSv1.2 TLSv1.3;
 access_log off;
 client_header_timeout 1d;
 client_body_timeout 1d;
 proxy_set_header X-Forwarded-For $remote_addr;
 proxy_set_header X-Forwarded-Proto https;
 proxy_set_header Host $http_host;
 grpc_set_header X-Forwarded-For $remote_addr;
 location ~ ^/(relay|ws-proxy/) {
  proxy_pass http://netbird_server; proxy_http_version 1.1;
  proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "Upgrade";
  proxy_set_header Host $http_host; proxy_read_timeout 1d;
 }
 location ~ ^/(signalexchange\\.SignalExchange|management\\.ManagementService|management\\.ProxyService)/ {
  grpc_pass grpc://netbird_server; grpc_read_timeout 1d; grpc_send_timeout 1d;
 }
 location ~ ^/(api|oauth2)/ { proxy_pass http://netbird_server; }
 location / { proxy_pass http://netbird_dashboard; }
}
'''
    nginx = nginx.replace('server_name _;', f'server_name {alias} {ip};\n if ($host = {alias}) {{ return 302 {origin}$request_uri; }}')
    return server, {'services': services}, nginx, {'mode': 'LAN-only', 'management_url': origin,
        'dashboard_url': origin, 'local_alias': alias, 'public_reachability': False}


@contextlib.contextmanager
def lock():
    CONFIG.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (CONFIG / '.lock').open('a') as stream:
        if fcntl: fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def prepare(ip):
    ip = address(ip)
    for path in (CONFIG, STACK, STATE): path.mkdir(parents=True, exist_ok=True, mode=0o700)
    with lock():
        metadata = CONFIG / 'endpoint.json'
        if metadata.exists() and json.loads(metadata.read_text())['management_url'] != f'https://{ip}:9443':
            raise ValueError('Existing server address differs; preserve its identity and migrate explicitly')
        secrets_file = CONFIG / 'secrets.json'
        if secrets_file.exists(): material = json.loads(secrets_file.read_text())
        else:
            import base64
            material = {key: base64.b64encode(secrets.token_bytes(32)).decode() for key in ('relay', 'store', 'cookie')}
            material['admin'] = 'Pcga!9' + secrets.token_urlsafe(32)
            write(secrets_file, json.dumps(material))
            write(CONFIG / 'admin-password', material['admin'] + '\n')
        key, cert = CONFIG / 'server.key', CONFIG / 'server.crt'
        if key.exists() != cert.exists(): raise ValueError('Incomplete TLS identity; restore it instead of rotating')
        if not key.exists():
            if not (TLS / 'pcga-ca.key').is_file(): raise ValueError('Run PCGA secure-context provisioning first')
            run(['openssl', 'req', '-new', '-newkey', 'rsa:3072', '-nodes', '-subj', '/CN=PCGA local NetBird', '-keyout', str(key), '-out', str(CONFIG / 'server.csr')])
            write(CONFIG / 'certificate.ext', f'subjectAltName=IP:{ip},DNS:netbird.pcga.{ip}\nextendedKeyUsage=serverAuth\n')
            run(['openssl', 'x509', '-req', '-in', str(CONFIG / 'server.csr'), '-CA', str(TLS / 'pcga-ca.crt'), '-CAkey', str(TLS / 'pcga-ca.key'), '-set_serial', str(secrets.randbits(128)), '-days', '365', '-sha256', '-extfile', str(CONFIG / 'certificate.ext'), '-out', str(cert)])
            key.chmod(0o600); cert.chmod(0o644)
        seed_owner = not (STATE / 'idp.db').is_file()
        if seed_owner and not material.get('admin_hash'):
            material['admin_hash'] = password_hash(material['admin'])
            write(secrets_file, json.dumps(material))
        # Once the IdP store exists, do not overwrite the user's current password
        # from a static seed on every service start.
        server, deployment, gateway, endpoint = generate(ip, material, seed_owner=seed_owner)
        write(CONFIG / 'config.json', json.dumps(server, indent=2) + '\n')
        write(CONFIG / 'gateway.conf', gateway, 0o644)
        write(STACK / 'compose.json', json.dumps(deployment, indent=2) + '\n')
        write(metadata, json.dumps(endpoint, indent=2) + '\n')
        run(compose() + ['config', '--quiet'])
        return endpoint


def status():
    value = json.loads((CONFIG / 'endpoint.json').read_text())
    value.update(ready=False, enrollment_ready=False)
    connection = http.client.HTTPSConnection(value['management_url'].split('://')[1], context=ssl.create_default_context(cafile=str(TLS / 'pcga-ca.crt')), timeout=5)
    try:
        connection.request('GET', '/oauth2/.well-known/openid-configuration')
        response = connection.getresponse(); raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536 or json.loads(raw).get('issuer') != value['management_url'] + '/oauth2':
            raise ValueError('OIDC health check failed')
        for name in ('server', 'dashboard', 'gateway'):
            container = {'server': 'pcga-netbird-server', 'dashboard': 'pcga-netbird-dashboard', 'gateway': 'pcga-netbird-gateway'}[name]
            if run(['docker', 'inspect', '-f', '{{.State.Running}}', container]).stdout.strip() != 'true': raise ValueError('Container is not running')
        check = subprocess.run(['curl', '--noproxy', '*', '--silent', '--show-error', '--include', '--http2', '--max-time', '10',
            '--cacert', str(TLS / 'pcga-ca.crt'), '--header', 'Content-Type: application/grpc',
            '--data-binary', '@-', value['management_url'] + '/management.ManagementService/GetServerKey'],
            input=b'\x00' * 5, capture_output=True, timeout=15)
        if check.returncode or b'grpc-status: 0' not in check.stdout.lower():
            raise ValueError('TLS/HTTP2 management RPC did not pass')
        value['ready'] = True
    finally: connection.close()
    return value


def start(ip):
    prepare(ip)
    run(compose() + ['pull'], timeout=600)
    run(compose() + ['up', '-d'], timeout=120)
    for attempt in range(30):
        try: return status()
        except Exception:
            if attempt == 29: raise RuntimeError('Self-hosted NetBird did not become healthy; inspect Docker logs')
            time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['start', 'status', 'stop'])
    parser.add_argument('--lan-ip')
    args = parser.parse_args()
    if not hasattr(os, 'geteuid') or os.geteuid() != 0: raise RuntimeError('Run this host operation with sudo')
    os.umask(0o077)
    if args.action == 'status': result = status()
    elif args.action == 'stop': run(compose() + ['stop']); result = {'ready': False, 'mode': 'LAN-only'}
    else:
        ip = args.lan_ip
        if not ip:
            for line in Path('/opt/pc-game-archive/.env').read_text().splitlines():
                if line.startswith('PCGA_LAN_IP='): ip = line.split('=', 1)[1].strip().strip('"\'')
        result = start(address(ip))
    print(json.dumps(result))


if __name__ == '__main__': main()
