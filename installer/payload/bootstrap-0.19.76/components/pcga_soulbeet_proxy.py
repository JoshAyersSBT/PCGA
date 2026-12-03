"""TLS-only root proxy for Soulbeet; service login remains upstream-owned."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import select
import socket
import threading
from urllib.parse import urlsplit


class SoulbeetProxy(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    upstream_host = 'soulbeet'
    upstream_port = 9765
    # Logs must not contain search terms, tokens or login bodies.
    def log_message(self, *args):
        pass

    def relay(self):
        target = urlsplit(self.path)
        if target.scheme or target.netloc or not self.path.startswith('/') or self.path.startswith('//'):
            self.send_error(400)
            return
        if self.headers.get('Transfer-Encoding'):
            self.send_error(411)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            self.send_error(400)
            return
        if not 0 <= length <= 2 * 1024 * 1024:
            self.send_error(413)
            return
        connection = http.client.HTTPConnection(self.upstream_host, self.upstream_port, timeout=60)
        upgraded = self.headers.get('Upgrade', '').lower() == 'websocket'
        headers = {k: v for k, v in self.headers.items() if k.lower() not in
                   {'host', 'connection', 'proxy-authorization', 'proxy-connection', 'keep-alive', 'te', 'trailer', 'transfer-encoding', 'upgrade', 'x-forwarded-for', 'x-forwarded-host', 'x-forwarded-proto'}}
        headers['Host'] = self.headers.get('Host', '')
        headers['X-Forwarded-Proto'] = 'https'
        headers['X-Forwarded-For'] = self.client_address[0]
        if upgraded:
            headers.update({'Connection': 'Upgrade', 'Upgrade': 'websocket'})
        else:
            headers['Connection'] = 'close'
        sent = False
        try:
            connection.request(self.command, self.path, body=self.rfile.read(length) if length else None, headers=headers)
            upstream_socket = connection.sock
            response = connection.getresponse()
            self.send_response(response.status)
            sent = True
            for key, value in response.getheaders():
                if key.lower() not in {'connection', 'transfer-encoding', 'keep-alive', 'server', 'date'}:
                    if key.lower() == 'location' and value.startswith('http://soulbeet:9765/'):
                        value = value[len('http://soulbeet:9765'):]
                    self.send_header(key, value)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'Upgrade' if response.status == 101 else 'close')
            self.end_headers()
            if response.status == 101:
                self.wfile.flush()
                self.connection.settimeout(60)
                upstream_socket.settimeout(60)
                while True:
                    readable, _, _ = select.select([self.connection, upstream_socket], [], [], 60)
                    if not readable:
                        break
                    for incoming in readable:
                        data = incoming.recv(65536)
                        if not data:
                            return
                        (upstream_socket if incoming is self.connection else self.connection).sendall(data)
            elif self.command != 'HEAD':
                while True:
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except (OSError, http.client.HTTPException):
            if not sent:
                self.send_error(502, 'Soulbeet is starting or unavailable')
        finally:
            self.close_connection = True
            connection.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = relay


def start_soulbeet_proxy(bind, context):
    server = ThreadingHTTPServer((bind, 8445), SoulbeetProxy)
    server.daemon_threads = True
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
