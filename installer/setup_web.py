#!/usr/bin/env python3
"""Unprivileged loopback setup UI/API. Never executes installer commands."""
from __future__ import annotations
import argparse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
from pathlib import Path
import secrets
import socket
from urllib.parse import parse_qs, urlparse

ASSETS = Path(__file__).parent/'web'
MAX_BODY = 65536


def rpc(path, request):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(60);connection.connect(path)
        connection.sendall(json.dumps(request).encode()+b'\n')
        raw = b''
        while b'\n' not in raw:
            chunk = connection.recv(8192)
            if not chunk or len(raw)+len(chunk) > MAX_BODY:
                raise ValueError('Setup worker returned an incomplete response.')
            raw += chunk
    return json.loads(raw.split(b'\n', 1)[0])


class Handler(BaseHTTPRequestHandler):
    server_version = 'PCGASetup/0.1'

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, *args):
        pass  # Do not log bootstrap capabilities or browser requests.

    def send(self, status, body=b'', mime='application/json; charset=utf-8', extra=None):
        self.send_response(status)
        for name, value in {'Content-Type':mime, 'Content-Length':str(len(body)), 'Cache-Control':'no-store',
                            'Referrer-Policy':'no-referrer', 'X-Content-Type-Options':'nosniff',
                            'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", **(extra or {})}.items():
            self.send_header(name, value)
        self.end_headers();self.wfile.write(body)

    def json(self, status, value):
        self.send(status, json.dumps(value).encode())

    def valid_host(self):
        return self.headers.get('Host') in {'127.0.0.1:'+str(self.server.server_port), 'localhost:'+str(self.server.server_port)}

    def authenticated(self):
        try:
            cookies = SimpleCookie(self.headers.get('Cookie', ''));cookie = cookies.get('pcga_setup')
            return bool(cookie and hmac.compare_digest(cookie.value, self.server.session))
        except Exception:
            return False

    def do_GET(self):
        if not self.valid_host():
            return self.json(403, {'detail':'Use the local setup URL printed on the server.'})
        parsed = urlparse(self.path)
        bootstrap = (parse_qs(parsed.query).get('token') or [''])[0]
        if parsed.path == '/' and bootstrap:
            with self.server.token_lock:
                if self.server.bootstrap and hmac.compare_digest(bootstrap, self.server.bootstrap):
                    self.server.bootstrap = ''
                    return self.send(303, extra={'Location':'/', 'Set-Cookie':'pcga_setup='+self.server.session+'; HttpOnly; SameSite=Strict; Path=/'})
            return self.json(403, {'detail':'The setup link was already used. Use the authenticated browser or restart the setup session.'})
        if not self.authenticated():
            return self.json(401, {'detail':'Open the one-time setup link printed in the server terminal.'})
        if parsed.path == '/api/state':
            try:
                value = self.server.backend({'operation':'state'});value['csrf'] = self.server.csrf
                return self.json(200, value)
            except Exception:
                return self.json(503, {'detail':'The installation worker is unavailable. Check the server terminal and retry.'})
        names = {'/':('index.html', 'text/html; charset=utf-8'), '/setup.css':('setup.css', 'text/css'), '/setup.js':('setup.js', 'application/javascript')}
        if parsed.path not in names:
            return self.json(404, {'detail':'Setup resource not found.'})
        name, mime = names[parsed.path]
        return self.send(200, (ASSETS/name).read_bytes(), mime)

    def do_POST(self):
        if not self.valid_host() or not self.authenticated():
            return self.json(403, {'detail':'Setup authentication is required.'})
        origin = self.headers.get('Origin', '')
        if origin not in {'http://localhost:'+str(self.server.server_port), 'http://127.0.0.1:'+str(self.server.server_port)} or not hmac.compare_digest(self.headers.get('X-PCGA-CSRF', ''), self.server.csrf):
            return self.json(403, {'detail':'The setup request did not pass the browser-session check.'})
        operation = {'/api/plan':'plan', '/api/install':'install', '/api/resume':'resume'}.get(urlparse(self.path).path)
        if not operation:
            return self.json(404, {'detail':'Setup operation not found.'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BODY or self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self.json(400, {'detail':'Send a bounded JSON setup request.'})
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or set(data)-{'preferences', 'plan_id'}:
                return self.json(400, {'detail':'Unknown setup fields.'})
            result = self.server.backend(dict(data, operation=operation))
            return self.json(200 if result.get('ok') else 409, result)
        except (ValueError, OSError, TimeoutError):
            return self.json(503, {'detail':'The worker could not complete the request. Your preferences remain here for retry.'})


def create_server(port, token, backend):
    import threading
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.bootstrap = token;server.session = secrets.token_urlsafe(32);server.csrf = secrets.token_urlsafe(32)
    server.token_lock = threading.Lock();server.backend = backend
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__);parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args();data = json.loads(args.config.read_text())
    server = create_server(data['port'], data['token'], lambda request:rpc(data['socket'], request))
    try:server.serve_forever()
    finally:server.server_close()


if __name__ == '__main__':
    main()
