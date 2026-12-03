import concurrent.futures
import json
import tempfile
import time
import unittest
import uuid
import threading
import http.client
import base64
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from pcga_pairing import Broker, Handler, NetBirdKeys, PairingCodes, PairingError, Store


class FakeKeys:
    management = "https://management.example.test"
    def __init__(self):
        self.created = 0
        self.revoked = []
    def create(self, name):
        self.created += 1
        return {"id": "key-" + str(self.created), "key": "test-only-secret"}
    def revoke(self, key_id):
        if key_id:
            self.revoked.append(key_id)


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.keys = FakeKeys()
        self.broker = Broker(self.store, self.keys)
        self.device = str(uuid.uuid4())

    def pair(self):
        return self.store.pair(self.store.new_bootstrap(), self.device, "Test phone")

    def test_one_time_code_is_atomic_and_only_hashes_are_saved(self):
        token = self.store.new_bootstrap()
        def redeem(_):
            try:
                return self.store.pair(token, str(uuid.uuid4()), "Phone")
            except PairingError:
                return None
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            results = [value for value in pool.map(redeem, range(8)) if value]
        self.assertEqual(len(results), 1)
        disk = self.store.path.read_text()
        self.assertNotIn(token, disk)
        self.assertNotIn(results[0], disk)

    def test_expired_code_cannot_enroll_or_mint_key(self):
        with patch("pcga_pairing.time.time", return_value=1000):
            token = self.store.new_bootstrap()
        with self.assertRaises(PairingError):
            self.store.pair(token, self.device, "Phone")
        with self.assertRaises(PairingError):
            self.broker.enrollment("unpaired")
        self.assertEqual(self.keys.created, 0)

    def test_retry_reuses_key_and_completion_prevents_new_peer(self):
        credential = self.pair()
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(lambda _: self.broker.enrollment(credential), range(8)))
        self.assertTrue(all(reply == replies[0] for reply in replies))
        self.assertEqual(self.keys.created, 1)
        self.assertNotIn("test-only-secret", self.store.path.read_text())
        self.broker.complete(credential)
        self.broker.complete(credential)
        with self.assertRaises(PairingError) as error:
            self.broker.enrollment(credential)
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.keys.created, 1)
        self.assertEqual(self.keys.revoked, ["key-1"])

    def test_repair_rotates_credential(self):
        old = self.pair()
        new = self.pair()
        with self.assertRaises(PairingError):
            self.broker.enrollment(old)
        self.broker.enrollment(new)

    def test_restart_does_not_persist_plaintext_setup_key(self):
        credential = self.pair()
        self.broker.enrollment(credential)
        restarted = Broker(Store(self.temp.name), self.keys)
        with self.assertRaises(PairingError) as error:
            restarted.enrollment(credential)
        self.assertEqual(error.exception.status, 429)
        with patch("pcga_pairing.time.time", return_value=time.time() + 31):
            restarted.enrollment(credential)
        self.assertEqual(self.keys.revoked, ["key-1"])

    def test_netbird_key_has_single_use_and_explicit_group(self):
        keys = object.__new__(NetBirdKeys)
        keys.groups = ["pcga-mobile-group"]
        with patch.object(keys, "request", return_value={"id": "id", "key": "key"}) as request:
            keys.create("Phone")
        body = request.call_args.args[1]
        self.assertEqual(body["type"], "one-off")
        self.assertEqual(body["usage_limit"], 1)
        self.assertEqual(body["auto_groups"], ["pcga-mobile-group"])
        self.assertFalse(body["ephemeral"])

    def test_http_requires_identity_and_device_auth_before_key_creation(self):
        # Endpoint fixture only; production wraps this handler in pinned TLS.
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.store, server.broker = self.store, self.broker
        server.codes = PairingCodes(self.store, "192.168.1.50", 8446, "ab" * 32)
        server.allowed = lambda _: True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def post(path, body, headers):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            connection.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **headers})
            response = connection.getresponse()
            result = response.status, json.loads(response.read())
            connection.close()
            return result
        status, _ = post("/v1/netbird/enroll", {}, {})
        self.assertEqual(status, 409)
        identity = {"X-PCGA-Server-ID": self.store.server_id()}
        status, _ = post("/v1/netbird/enroll", {}, identity)
        self.assertEqual(status, 401)
        self.assertEqual(self.keys.created, 0)
        status, reply = post("/v1/pair", {"pairing_token": self.store.new_bootstrap(), "device_id": self.device, "device_name": "Phone"}, identity)
        self.assertEqual(status, 200)
        credential = reply["credential"]
        status, _ = post("/v1/pairing-code", {"action": "create"}, identity)
        self.assertEqual(status, 401)
        status, qr = post("/v1/pairing-code", {"action": "create"}, {**identity, "Authorization": "Bearer " + credential})
        self.assertEqual(status, 200)
        self.assertIn("qr_svg", qr)
        status, reply = post("/v1/netbird/enroll", {}, {**identity, "Authorization": "Bearer " + reply["credential"]})
        self.assertEqual(status, 200)
        self.assertEqual(reply["server_id"], self.store.server_id())
        self.assertEqual(self.keys.created, 1)
        server.configured = False
        status, reply = post('/v1/pairing-code', {'action': 'create'}, {**identity, 'Authorization': 'Bearer ' + credential})
        self.assertEqual(status, 503)
        self.assertEqual(reply['error'], 'pairing-not-configured')
        self.assertEqual(self.keys.created, 1)

    def test_qr_invite_is_authenticated_pinned_one_use_and_observable(self):
        credential = self.pair()
        codes = PairingCodes(self.store, "192.168.1.50", 8446, "ab" * 32)
        with self.assertRaises(PairingError):
            codes.request("unpaired", {"action": "create"})
        code = codes.request(credential, {"action": "create"})
        fields = parse_qs(urlsplit(code["pairing_link"]).query)
        self.assertEqual(fields["pin"], ["ab" * 32])
        self.assertEqual(fields["id"], [self.store.server_id()])
        self.assertEqual(fields["token"], [code["code_id"]])
        self.assertIn(b"<svg", base64.b64decode(code["qr_svg"]))
        self.assertNotIn(code["code_id"], self.store.path.read_text())
        self.assertNotIn(credential, json.dumps(code))
        self.store.pair(code["code_id"], str(uuid.uuid4()), "New phone")
        status = codes.request(credential, {"action": "status", "code_id": code["code_id"]})
        self.assertEqual(status["status"], "paired")
        with self.assertRaises(PairingError):
            self.store.pair(code["code_id"], str(uuid.uuid4()), "Replay")
        self.assertEqual(self.keys.created, 0)

    def test_invite_refresh_cancel_expiry_and_issuer_isolation(self):
        codes = PairingCodes(self.store, "192.168.1.50", 8446, "ab" * 32)
        credential = self.pair()
        first = codes.request(credential, {"action": "create"})["code_id"]
        second = codes.request(credential, {"action": "create"})["code_id"]
        with self.assertRaises(PairingError):
            self.store.pair(first, str(uuid.uuid4()), "Old code")
        other = self.store.pair(self.store.new_bootstrap(), str(uuid.uuid4()), "Other client")
        with self.assertRaises(PairingError):
            codes.request(other, {"action": "cancel", "code_id": second})
        codes.request(credential, {"action": "cancel", "code_id": second})
        with self.assertRaises(PairingError):
            self.store.pair(second, str(uuid.uuid4()), "Cancelled")
        third = codes.request(credential, {"action": "create"})["code_id"]
        with patch("pcga_pairing.time.time", return_value=time.time() + 301):
            self.assertEqual(codes.request(credential, {"action": "status", "code_id": third})["status"], "expired")
            with self.assertRaises(PairingError):
                self.store.pair(third, str(uuid.uuid4()), "Expired")

    def test_dedicated_portal_credential_never_becomes_device_or_setup_key(self):
        path = Path(self.temp.name) / "portal.token"
        credential = "test-portal-credential-" + "x" * 43
        path.write_text(credential)
        path.chmod(0o600)
        codes = PairingCodes(self.store, "192.168.1.50", 8446, "ab" * 32, path)
        code = codes.request(credential, {"action": "create"})
        self.assertNotIn(credential, json.dumps(code))
        self.assertNotIn(credential, self.store.path.read_text())
        with self.assertRaises(PairingError):
            self.broker.enrollment(credential)


if __name__ == "__main__":
    unittest.main()
