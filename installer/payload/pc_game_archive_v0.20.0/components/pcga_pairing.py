#!/usr/bin/env python3
"""Authenticated HTTPS LAN pairing. Never extend the unauthenticated HTTP bootstrap."""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import hmac
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = '0.20.0'

try:
    import fcntl
except ImportError:
    fcntl = None  # Windows unit tests; production service runs on Linux.


class PairingError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def safe_portal_permissions(mode, owner, group, daemon_uid, daemon_gid):
    # Root owns the portal's bind-mounted copy; only its dedicated daemon group
    # may also read it. The portal container deliberately drops DAC capabilities.
    return not mode & 0o037 and owner in (0, daemon_uid) and (not mode & 0o040 or group == daemon_gid)


def pairing_qr(link):
    import qrcode
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(link)
    qr.make(fit=True)
    return qr


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.directory / "pairing.json"
        self.lock = threading.RLock()
        self.pending = {}  # Setup-key plaintext is kept only in this process's memory.
        with self.transaction():
            pass

    @contextlib.contextmanager
    def transaction(self):
        with self.lock, (self.directory / "pairing.lock").open("a+") as lock_file:
            if fcntl:
                fcntl.flock(lock_file, fcntl.LOCK_EX)
            try:
                state = json.loads(self.path.read_text()) if self.path.exists() else {
                    "server_id": str(uuid.uuid4()), "bootstrap": {}, "devices": {}}
                yield state
                temporary = self.path.with_suffix(".tmp")
                with os.fdopen(os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "w") as output:
                    json.dump(state, output)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, self.path)
            finally:
                if fcntl:
                    fcntl.flock(lock_file, fcntl.LOCK_UN)

    def server_id(self):
        with self.transaction() as state:
            return state["server_id"]

    def new_bootstrap(self):
        token = secrets.token_urlsafe(32)
        with self.transaction() as state:
            state["bootstrap"] = {k: v for k, v in state["bootstrap"].items() if v > time.time()}
            state["bootstrap"][digest(token)] = time.time() + 300
        return token

    def pair(self, token, device_id, name):
        try:
            if str(uuid.UUID(device_id)) != device_id.lower():
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise PairingError(400, "invalid-device-id")
        credential = secrets.token_urlsafe(32)
        with self.transaction() as state:
            expiry = state["bootstrap"].get(digest(token), 0)
            if expiry <= time.time():
                raise PairingError(403, "pairing-code-invalid-or-expired")
            del state["bootstrap"][digest(token)]  # Atomic one-use redemption.
            invite = state.get("invites", {}).get(digest(token))
            if invite:
                invite["status"] = "paired"
            # Re-pairing explicitly rotates that device's prior credential.
            state["devices"] = {k: v for k, v in state["devices"].items() if v["id"] != device_id}
            state["devices"][digest(credential)] = {"id": device_id, "name": re.sub(r"[^\w .-]", "", name)[:64] or "PCGA Android", "enrolled": False, "last_issue": 0, "pending_key_id": ""}
        return credential

    @contextlib.contextmanager
    def device(self, credential):
        with self.transaction() as state:
            device = state["devices"].get(digest(credential))
            if device is None:
                raise PairingError(401, "device-not-paired")
            yield device

    def invite(self, issuer, action, token=""):
        """Each authenticated display owns one invitation; only hashes reach disk."""
        now = time.time()
        with self.transaction() as state:
            invites = state.setdefault("invites", {})
            if action == "create":
                for key, value in list(invites.items()):
                    if value["issuer"] == issuer or value["expires"] < now - 300:
                        state["bootstrap"].pop(key, None)
                        del invites[key]
                token = secrets.token_urlsafe(32)
                invites[digest(token)] = {"issuer": issuer, "expires": now + 300, "status": "pending"}
                state["bootstrap"][digest(token)] = now + 300
                return token, "pending", 300
            invite = invites.get(digest(token))
            if not invite or invite["issuer"] != issuer:
                raise PairingError(404, "pairing-code-not-found")
            if action == "cancel" and invite["status"] == "pending":
                state["bootstrap"].pop(digest(token), None)
                invite["status"] = "cancelled"
            status = "expired" if invite["status"] == "pending" and invite["expires"] <= now else invite["status"]
            return token, status, max(0, int(invite["expires"] - now))


class PairingCodes:
    def __init__(self, store, address, port, pin, portal_token_file=None):
        self.store, self.address, self.port, self.pin = store, address, port, pin
        self.portal_token_file = Path(portal_token_file) if portal_token_file else None

    def link(self, token):
        return "pcga://pair?" + urllib.parse.urlencode({"v": "1", "host": self.address, "port": self.port,
            "id": self.store.server_id(), "pin": self.pin, "token": token})

    def authorize(self, credential):
        if self.portal_token_file:
            if os.name != 'nt':
                state = self.portal_token_file.stat()
                if not safe_portal_permissions(state.st_mode, state.st_uid, state.st_gid, os.getuid(), os.getgid()):
                    raise PairingError(503, 'portal-token-permissions')
            expected = self.portal_token_file.read_text().strip()
            if len(expected) >= 43 and hmac.compare_digest(credential, expected):
                return "portal"  # The browser never receives this server-to-server credential.
        with self.store.device(credential):
            return digest(credential)

    def request(self, credential, body):
        issuer = self.authorize(credential)
        action = body.get("action")
        if action not in ("create", "status", "cancel"):
            raise PairingError(400, "invalid-pairing-action")
        token, status, remaining = self.store.invite(issuer, action, str(body.get("code_id", "")))
        reply = {"code_id": token, "status": status, "expires_in": remaining}
        if action == "create":
            from qrcode.image.svg import SvgPathImage
            link = self.link(token)
            output = io.BytesIO()
            pairing_qr(link).make_image(image_factory=SvgPathImage).save(output)
            reply.update({"pairing_link": link, "qr_svg": base64.b64encode(output.getvalue()).decode("ascii")})
        return reply


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class NetBirdKeys:
    def __init__(self, management, token_file, groups, ca_file=None):
        uri = urllib.parse.urlsplit(management)
        if uri.scheme != "https" or not uri.hostname or uri.username or uri.password or uri.query or uri.fragment or uri.path not in ("", "/"):
            raise ValueError("NetBird management must be an HTTPS origin")
        if not groups:
            raise ValueError("Configure an explicit PCGA mobile access group")
        self.management = management.rstrip("/")
        self.token_file = Path(token_file)
        if os.name != "nt" and self.token_file.stat().st_mode & 0o077:
            raise ValueError("NetBird token file must have mode 0600")
        self.groups = groups
        context = ssl.create_default_context()
        if ca_file: context.load_verify_locations(cafile=str(ca_file))
        self.opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))

    def request(self, path, body=None, method="POST"):
        token = self.token_file.read_text().strip()
        request = urllib.request.Request(self.management + path, data=json.dumps(body).encode() if body is not None else None,
            method=method, headers={"Authorization": "Token " + token, "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=12) as response:
                raw = response.read(65537)
                if len(raw) > 65536:
                    raise ValueError()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            if method == "DELETE" and error.code == 404:
                return {}  # Already deleted; enrollment acknowledgement is idempotent.
            raise PairingError(502, "netbird-management-unavailable") from None
        except Exception:
            raise PairingError(502, "netbird-management-unavailable") from None

    def create(self, name):
        # Current public API documents a 24-hour minimum. The key is one-off,
        # usage-limited, delivered only over paired HTTPS, and never stored in plaintext.
        result = self.request("/api/setup-keys", {"name": "PCGA " + name[:48], "type": "one-off",
            "expires_in": 86400, "usage_limit": 1, "auto_groups": self.groups, "ephemeral": False})
        if not isinstance(result.get("key"), str) or not result["key"] or not result.get("id"):
            raise PairingError(502, "invalid-netbird-response")
        return result

    def revoke(self, key_id):
        if key_id:
            self.request("/api/setup-keys/" + urllib.parse.quote(key_id, safe=""), method="DELETE")


class Broker:
    def __init__(self, store, keys):
        self.store, self.keys = store, keys

    def enrollment(self, credential):
        with self.store.device(credential) as device:
            if device["enrolled"]:
                raise PairingError(409, "already-enrolled-use-saved-identity")
            cached = self.store.pending.get(device["id"])
            if cached and cached[0] > time.time():
                return cached[1]
            if device["last_issue"] + 30 > time.time():
                raise PairingError(429, "enrollment-retry-later")
            self.keys.revoke(device["pending_key_id"])
            result = self.keys.create(device["name"])
            device["last_issue"] = time.time()
            device["pending_key_id"] = result["id"]
            reply = {"management_url": self.keys.management, "setup_key": result["key"], "setup_key_expires_in": 86400, "device_name": device["name"]}
            self.store.pending[device["id"]] = (time.time() + 120, reply)
            return reply

    def complete(self, credential):
        with self.store.device(credential) as device:
            # Delete/revoke the one-off setup key without deleting the enrolled peer.
            self.keys.revoke(device["pending_key_id"])
            device["pending_key_id"] = ""
            device["enrolled"] = True
            self.store.pending.pop(device["id"], None)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)
        if isinstance(self.connection, ssl.SSLSocket):
            self.connection.do_handshake()

    def log_message(self, *_):
        pass  # Never log headers, pairing links, request bodies or setup keys.

    def reply(self, status, value):
        raw = json.dumps({"server_id": self.server.store.server_id(), **value}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self.server.allowed(self.client_address[0]):
            return self.reply(403, {"error": "lan-only"})
        if self.path != "/v1/info":
            return self.reply(404, {"error": "not-found"})
        self.reply(200, {"name": self.server.server_name, "protocol": 1, "secure_pairing": True,
            "version": VERSION, "configured": getattr(self.server, 'configured', True)})

    def do_POST(self):
        try:
            if not self.server.allowed(self.client_address[0]):
                raise PairingError(403, "lan-only")
            if self.headers.get("X-PCGA-Server-ID") != self.server.store.server_id():
                raise PairingError(409, "server-identity-mismatch")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise PairingError(400, "invalid-body-size")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise PairingError(400, "invalid-body")
            if not getattr(self.server, 'configured', True) and (self.path in ('/v1/pair', '/v1/netbird/enroll') or (self.path == '/v1/pairing-code' and body.get('action') == 'create')):
                raise PairingError(503, 'pairing-not-configured')
            if self.path == "/v1/pair":
                credential = self.server.store.pair(str(body.get("pairing_token", "")), str(body.get("device_id", "")), str(body.get("device_name", "")))
                return self.reply(200, {"credential": credential, "management_url": self.server.broker.keys.management,
                    "management_ca": getattr(self.server, 'management_ca', '')})
            authorization = self.headers.get("Authorization", "")
            if not authorization.startswith("Bearer "):
                raise PairingError(401, "device-not-paired")
            credential = authorization[7:]
            if self.path == "/v1/pairing-code":
                return self.reply(200, self.server.codes.request(credential, body))
            if self.path == "/v1/netbird/enroll":
                return self.reply(200, self.server.broker.enrollment(credential))
            if self.path == "/v1/netbird/complete":
                self.server.broker.complete(credential)
                return self.reply(200, {"ok": True})
            raise PairingError(404, "not-found")
        except PairingError as error:
            self.reply(error.status, {"error": error.code})
        except (ValueError, TypeError):
            self.reply(400, {"error": "invalid-body"})
        except Exception:
            self.reply(500, {"error": "pairing-service-error"})


def certificate_pin(path):
    first = re.search(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", Path(path).read_text(), re.S).group()
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(first)).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, help="JSON config containing paths, origins and LAN CIDRs; never put the API token itself here")
    parser.add_argument("--pairing-link", action="store_true", help="Issue one five-minute pairing link, print it and exit")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    store = Store(config["state_dir"])
    address = str(ipaddress.IPv4Address(config["advertise_ip"]))
    networks = [ipaddress.ip_network(value) for value in config["allowed_lan_cidrs"]]
    private_ranges = [ipaddress.ip_network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")]
    if not networks or any(not any(network.subnet_of(private) for private in private_ranges) for network in networks):
        raise ValueError("Allow only explicit private IPv4 LAN subnets")
    if not any(ipaddress.ip_address(address) in network for network in networks):
        raise ValueError("Advertised address must be in the explicit LAN allowlist")
    if args.pairing_link:
        codes = PairingCodes(store, address, config.get("port", 8446), certificate_pin(config["certificate"]))
        print(codes.link(store.new_bootstrap()))
        return
    configured = bool(config.get('enrollment_enabled', True) and config.get('auto_groups') and
        Path(config['netbird_token_file']).is_file() and Path(config['netbird_token_file']).read_text().strip())
    if configured:
        keys = NetBirdKeys(config['management_url'], config['netbird_token_file'], config['auto_groups'], config.get('management_ca_file'))
    else:
        class UnconfiguredKeys:
            management = config.get('management_url', '')
            def create(self, _): raise PairingError(503, 'pairing-not-configured')
            def revoke(self, _): raise PairingError(503, 'pairing-not-configured')
        keys = UnconfiguredKeys()
    server = ThreadingHTTPServer((config.get("bind", address), config.get("port", 8446)), Handler)
    server.daemon_threads = True
    server.store, server.broker, server.server_name = store, Broker(store, keys), config.get("name", "PCGA")
    server.configured = configured
    server.management_ca = ''
    if config.get('management_ca_file'):
        if urllib.parse.urlsplit(config['management_url']).hostname != address:
            raise ValueError('A private management CA must belong to the paired LAN host')
        server.management_ca = Path(config['management_ca_file']).read_text()
        if len(server.management_ca) > 16384: raise ValueError('Management CA is too large')
    server.codes = PairingCodes(store, address, config.get("port", 8446), certificate_pin(config["certificate"]), config.get("portal_token_file"))
    server.allowed = lambda value: any(ipaddress.ip_address(value) in network for network in networks)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(config["certificate"], config["private_key"])
    server.socket = tls.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    from zeroconf import Zeroconf, ServiceInfo, IPVersion
    discovery = Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
    records = []
    for service_type, port in (("_pcga._tcp.local.", config.get("portal_port", 8098)), ("_pcga-pair._tcp.local.", config.get("port", 8446))):
        record = ServiceInfo(service_type, "PCGA Pair " + store.server_id()[:8] + "." + service_type,
            addresses=[socket.inet_aton(address)], port=port, properties={"server_id": store.server_id(), "pairing_tls_port": str(config.get("port", 8446)), "protocol": "1"},
            server="pcga-" + store.server_id()[:8] + ".local.")
        discovery.register_service(record, allow_name_change=True)
        records.append(record)
    try:
        server.serve_forever()
    finally:
        discovery.unregister_all_services()
        discovery.close()
        server.server_close()


if __name__ == "__main__":
    main()
