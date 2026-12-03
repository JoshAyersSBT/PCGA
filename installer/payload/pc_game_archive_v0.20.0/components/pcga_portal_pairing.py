"""HTTPS, same-origin portal adapter. No service credentials reach the browser."""
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import ssl
from urllib.parse import urlsplit


class PairingPortalMixin:
    def mobile_pairing(self):
        def reply(status, value):
            body = json.dumps(value).encode()
            self.send_response(status)
            for key, value in {"Content-Type": "application/json", "Content-Length": str(len(body)),
                    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        if self.command != "POST":
            return reply(405, {"error": "post-required"})
        if not isinstance(self.connection, ssl.SSLSocket):
            return reply(426, {"error": "https-required"})
        origin = urlsplit(self.headers.get("Origin", ""))
        if origin.scheme != "https" or origin.netloc.lower() != self.headers.get("Host", "").lower() or origin.path not in ("", "/") or origin.query or origin.fragment or origin.username:
            return reply(403, {"error": "same-origin-required"})
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            return reply(403, {"error": "same-origin-required"})
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return reply(415, {"error": "json-required"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                raise ValueError()
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict) or body.get("action") not in ("create", "status", "cancel") or set(body) - {"action", "code_id"}:
                raise ValueError()
            if body["action"] != "create" and (not isinstance(body.get("code_id"), str) or len(body["code_id"]) != 43):
                raise ValueError()
        except (ValueError, TypeError):
            return reply(400, {"error": "invalid-request"})
        try:
            status, value = request_pairing_code(body)
        except Exception:
            return reply(503, {"error": "pairing-unavailable"})
        return reply(status, value)


def request_pairing_code(body):
    origin = urlsplit(os.environ["PCGA_PAIRING_ORIGIN"])
    # Fixed configuration only. Never let a browser select a host or TLS identity.
    address = ipaddress.IPv4Address(origin.hostname)
    private = any(address in ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16"))
    if not private or origin.scheme != "https" or origin.username or origin.password or origin.path not in ("", "/") or origin.query or origin.fragment:
        raise ValueError("Invalid pairing origin")
    certificate = Path(os.environ["PCGA_PAIRING_CERT_FILE"])
    token_file = Path(os.environ["PCGA_PAIRING_TOKEN_FILE"])
    token = token_file.read_text().strip()
    if len(token) < 43:
        raise ValueError("Invalid pairing credential")
    context = ssl.create_default_context(cafile=str(certificate))
    context.check_hostname = False  # The exact certificate, not a mutable LAN IP, is trusted.
    connection = http.client.HTTPSConnection(str(address), origin.port or 8446, context=context, timeout=12)
    try:
        connection.connect()
        pem = certificate.read_text()
        first = pem[pem.index("-----BEGIN CERTIFICATE-----"):pem.index("-----END CERTIFICATE-----") + len("-----END CERTIFICATE-----")]
        expected = hashlib.sha256(ssl.PEM_cert_to_DER_cert(first)).digest()
        actual = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).digest()
        if expected != actual:
            raise ValueError("Pairing certificate changed")
        connection.request("GET", "/v1/info")
        response = connection.getresponse()
        raw = response.read(8193)
        if response.status != 200 or len(raw) > 8192:
            raise ValueError("Invalid pairing identity")
        server_id = json.loads(raw)["server_id"]
        # Reconnect only through the same configured TLS context if the server closes.
        # Handler's default HTTP/1.0 closes each response, so use a fresh, pinned socket.
        connection.close()
        connection.connect()
        if hashlib.sha256(connection.sock.getpeercert(binary_form=True)).digest() != expected:
            raise ValueError("Pairing certificate changed")
        connection.request("POST", "/v1/pairing-code", json.dumps(body), {
            "Content-Type": "application/json", "X-PCGA-Server-ID": server_id, "Authorization": "Bearer " + token})
        response = connection.getresponse()
        raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("Pairing response too large")
        value = json.loads(raw)
        if value.get("server_id") != server_id:
            raise ValueError("Pairing identity changed")
        return response.status, value
    finally:
        connection.close()
