import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'components'))
import pcga_netbird_server as server
import pcga_pairing_runtime as runtime
sys.path.insert(0, str(ROOT))
import upgrade_pairing as upgrade


class SelfHostedTests(unittest.TestCase):
    def test_private_ca_follows_owned_endpoint_without_migrating_cloud_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); endpoint = root / 'endpoint.json'; ca = root / 'ca.crt'
            endpoint.write_text(json.dumps({'management_url': 'https://192.168.1.50:9443'})); ca.write_text('public test fixture')
            with patch.object(runtime, 'OWNED_ENDPOINT', endpoint), patch.object(runtime, 'OWNED_CA', ca):
                base = {'advertise_ip': '192.168.1.50'}
                result, _ = runtime.settings(base, root)
                self.assertEqual(result['management_url'], 'https://192.168.1.50:9443')
                self.assertIn('management_ca_file', result)
                (root / 'management-api-token').write_text('inert-cloud-token')
                result, _ = runtime.settings(base, root)
                self.assertEqual(result['management_url'], 'https://api.netbird.io')
                self.assertNotIn('management_ca_file', result)
                (root / 'management-url').write_text('https://192.168.1.50:9443')
                result, _ = runtime.settings(base, root)
                self.assertIn('management_ca_file', result)
                (root / 'enrollment-management-url').write_text('https://192.168.1.50:9443')
                (root / 'management-url').unlink()
                result, _ = runtime.settings(base, root)
                self.assertEqual(result['management_url'], 'https://192.168.1.50:9443')
                self.assertIn('management_ca_file', result)
                with self.assertRaises(ValueError): runtime.settings({'advertise_ip': '192.168.1.51'}, root)

    def test_dns_patch_preserves_only_the_recognized_helper(self):
        current = (ROOT / 'components/pcga-lan-dns').read_text()
        baseline = current.replace('host-record=netbird.pcga.${ip},${ip}\n', '')
        self.assertEqual(upgrade.patch_dns(baseline), current)
        self.assertEqual(upgrade.patch_dns(current), current)
        with self.assertRaises(ValueError): upgrade.patch_dns(baseline + '# local custom change\n')

    def test_peer_trust_patch_preserves_existing_enrollment(self):
        baseline = (ROOT / 'tools/netbird-peer-entrypoint-v0.19.76-reference.sh').read_text()
        current = (ROOT / 'components/pcga-netbird-container-entrypoint').read_text()
        self.assertEqual(upgrade.patch_peer_entrypoint(baseline), current)
        self.assertEqual(upgrade.patch_peer_entrypoint(current), current)
        self.assertIn('SSL_CERT_FILE=/run/pcga-netbird/pcga-ca.crt', current)
        with self.assertRaises(ValueError): upgrade.patch_peer_entrypoint(baseline + '# custom\n')

    def test_lan_only_control_plane_and_pinned_images(self):
        material=dict(relay='relay',store='store',cookie='cookie',admin='secret',admin_hash='$2b$12$' + 'a'*53)
        config,compose,nginx,endpoint=server.generate('192.168.1.50',material)
        self.assertEqual(endpoint['local_alias'],'netbird.pcga.192.168.1.50')
        self.assertEqual(endpoint['management_url'],'https://192.168.1.50:9443')
        self.assertFalse(endpoint['public_reachability'])
        self.assertEqual(len(compose['services']),3)
        for service in compose['services'].values():
            self.assertIn('@sha256:',service['image'])
            self.assertEqual(service['restart'],'unless-stopped')
            for port in service.get('ports',[]):self.assertTrue(port.startswith('192.168.1.50:'))
        self.assertEqual(config['server']['store']['encryptionKey'],'store')
        self.assertNotIn('secret',json.dumps(endpoint))
        self.assertNotIn('secret',json.dumps(config))
        self.assertTrue(config['server']['auth']['owner']['password'].startswith('$2b$'))
        self.assertIn('grpc_pass grpc://netbird_server',nginx)
        self.assertIn('ssl_certificate ',nginx)
        self.assertNotIn('letsencrypt',json.dumps(config))

    def test_reject_public_loopback_and_ambiguous_addresses(self):
        for value in ['8.8.8.8','127.0.0.1','100.64.0.1','192.168.001.1']:
            with self.assertRaises(ValueError):server.address(value)

    def test_repeated_prepare_preserves_secrets_and_certificate(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); config=root/'config';config.mkdir(); tls=root/'tls';tls.mkdir()
            (config/'server.key').write_text('inert fixture key')
            (config/'server.crt').write_text('inert fixture cert')
            with patch.object(server,'CONFIG',config),patch.object(server,'STACK',root/'stack'),patch.object(server,'STATE',root/'state'),patch.object(server,'TLS',tls),patch.object(server,'run'),patch.object(server,'password_hash',return_value='$2b$12$' + 'a'*53):
                server.prepare('192.168.1.50')
                secrets=(config/'secrets.json').read_bytes()
                server.prepare('192.168.1.50')
                self.assertEqual(secrets,(config/'secrets.json').read_bytes())
                self.assertEqual((config/'server.key').read_text(),'inert fixture key')
                with self.assertRaises(ValueError):server.prepare('192.168.1.51')

    def test_existing_identity_store_is_never_reseeded(self):
        material=dict(relay='relay',store='store',cookie='cookie',admin='secret')
        config, _, _, _ = server.generate('192.168.1.50',material,seed_owner=False)
        self.assertNotIn('owner',config['server']['auth'])

    def test_plaintext_is_refused_for_initial_seed(self):
        material=dict(relay='relay',store='store',cookie='cookie',admin='secret',admin_hash='secret')
        with self.assertRaises(ValueError):server.generate('192.168.1.50',material)

    def test_failed_readiness_is_never_reported_as_ready(self):
        with patch.object(server,'prepare'),patch.object(server,'run'),patch.object(server,'status',side_effect=ValueError('not healthy')),patch.object(server.time,'sleep'):
            with self.assertRaisesRegex(RuntimeError,'did not become healthy'):server.start('192.168.1.50')


if __name__=='__main__':unittest.main()
