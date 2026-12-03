import io
import json
import ssl
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from pcga_portal_pairing import PairingPortalMixin, request_pairing_code


class PortalTests(unittest.TestCase):
    def request(self, *, tls=True, method="POST", origin="https://pcga.portal", body=None, content_type="application/json"):
        host = PairingPortalMixin()
        host.command = method
        host.connection = Mock(spec=ssl.SSLSocket) if tls else object()
        raw = json.dumps(body or {"action": "create"}).encode()
        host.headers = {"Origin": origin, "Host": "pcga.portal", "Content-Length": str(len(raw)), "Content-Type": content_type}
        host.rfile, host.wfile = io.BytesIO(raw), io.BytesIO()
        host.send_response, host.send_header, host.end_headers = Mock(), Mock(), Mock()
        with patch("pcga_portal_pairing.request_pairing_code", return_value=(200, {"status": "pending"})) as upstream:
            host.mobile_pairing()
        return host, upstream

    def test_only_https_same_origin_json_post_can_request_code(self):
        for arguments, status in (({"tls": False}, 426), ({"method": "GET"}, 405),
                ({"origin": "https://attacker.test"}, 403), ({"origin": ""}, 403),
                ({"content_type": "text/plain"}, 415), ({"body": {"action": "create", "host": "attacker.test"}}, 400)):
            host, upstream = self.request(**arguments)
            host.send_response.assert_called_once_with(status)
            upstream.assert_not_called()
        host, upstream = self.request()
        host.send_response.assert_called_once_with(200)
        upstream.assert_called_once_with({"action": "create"})
        self.assertIn(unittest.mock.call("Cache-Control", "no-store"), host.send_header.call_args_list)

    def test_proxy_checks_exact_certificate_before_sending_credential(self):
        certificate = Path(__file__).resolve().parents[1] / 'tests/fixtures/pairing-test.crt'
        der = ssl.PEM_cert_to_DER_cert(certificate.read_text())
        with tempfile.TemporaryDirectory() as directory:
            token_file = Path(directory) / 'portal.token'
            token_file.write_text('x' * 64)
            environment = {'PCGA_PAIRING_ORIGIN': 'https://192.168.1.50:8446',
                'PCGA_PAIRING_CERT_FILE': str(certificate), 'PCGA_PAIRING_TOKEN_FILE': str(token_file)}
            with patch.dict('os.environ', environment), patch('pcga_portal_pairing.http.client.HTTPSConnection') as constructor:
                connection = constructor.return_value
                connection.sock.getpeercert.return_value = b'wrong certificate'
                with self.assertRaises(ValueError):
                    request_pairing_code({'action': 'create'})
                connection.request.assert_not_called()
                connection.sock.getpeercert.return_value = der
                info = Mock(status=200)
                info.read.return_value = b'{"server_id":"test-server"}'
                result = Mock(status=200)
                result.read.return_value = b'{"server_id":"test-server","status":"pending"}'
                connection.getresponse.side_effect = [info, result]
                self.assertEqual(request_pairing_code({'action': 'create'})[0], 200)
                headers = connection.request.call_args.args[3]
                self.assertEqual(headers['X-PCGA-Server-ID'], 'test-server')
                self.assertEqual(headers['Authorization'], 'Bearer ' + 'x' * 64)
                connection.reset_mock()
                with patch.dict('os.environ', {'PCGA_PAIRING_ORIGIN': 'https://8.8.8.8'}):
                    with self.assertRaises(ValueError):
                        request_pairing_code({'action': 'create'})
                connection.connect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
