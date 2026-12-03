"""0.20.0 release integration, configuration and rollback acceptance."""
import ast
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'components'))
import upgrade_pairing as upgrade
import pcga_pairing_runtime as runtime
from pcga_pairing import safe_portal_permissions


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = (ROOT / 'tools/server-v0.19.76-reference.py').read_text(encoding='utf-8')
        cls.after = (ROOT / 'components/pcga-status-server.py').read_text(encoding='utf-8')

    def test_exact_release_and_repeat_preserve_host_custom_code(self):
        self.assertEqual(upgrade.patched(self.before), self.after)
        self.assertEqual(upgrade.patched(self.after), self.after)
        custom = '\n# LOCAL HOST CODE\n'
        self.assertTrue(upgrade.patched(self.before + custom).endswith(custom))
        self.assertTrue(upgrade.patched(self.after + custom).endswith(custom))
        self.assertEqual(ast.literal_eval(upgrade.literal(self.after, 'VERSION')), '0.20.0')

    def test_refuse_modified_ui_or_partial_pairing(self):
        for source in (self.before.replace('PCGA Control Center', 'Custom dashboard', 1),
                       self.after.replace('Scan pairing QR code', 'Custom pairing', 1),
                       self.after.replace(upgrade.ADAPTER_END, ''),
                       self.before.replace('def do_POST(self)', 'def custom_POST(self)', 1)):
            with self.subTest(source=source[:40]), self.assertRaises(ValueError): upgrade.patched(source)

    def test_existing_media_backends_are_unchanged(self):
        def functions(source):
            return {node.name: ast.dump(node, include_attributes=False) for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
        old = functions(self.before); new = functions(self.after)
        for name in old:
            self.assertEqual(old[name], new[name], name)
        html = ast.literal_eval(upgrade.literal(self.after, 'INDEX_HTML'))
        for marker in ('pcga-mobile-pairing', 'cc-nb-mobile-group', 'Download album ZIP', 'setting-tv-autoplay', 'data-playlist-add-track'):
            self.assertIn(marker, html)
        self.assertIn("const PORTAL_BUILD_VERSION='0.20.0'", html)

    def test_compose_map_and_list_forms_preserve_other_settings_and_repeat(self):
        for env in ('      EXISTING: keep\n', '      - EXISTING=keep\n'):
            source = 'services:\n  pcga-status:\n    image: python:3.12-slim\n    environment:\n' + env + '    volumes:\n      - /media:/media:ro\n  unrelated:\n    image: keep\n'
            result = upgrade.compose_patch(source, '192.168.1.50')
            self.assertIn(env, result); self.assertIn('/media:/media:ro', result)
            self.assertIn('  unrelated:\n    image: keep', result)
            self.assertEqual(upgrade.compose_patch(result, '192.168.1.50'), result)
            self.assertEqual(result.count('/etc/pc-game-archive/device-pairing/server.crt'), 1)
        fresh = upgrade.compose_patch('', '192.168.1.50')
        self.assertEqual(upgrade.compose_patch(fresh, '192.168.1.50'), fresh)
        self.assertIn('PCGA_PAIRING_ORIGIN', upgrade.compose_patch('{"services":{"pcga-status":{}}}', '192.168.1.50'))

    def test_compose_conflicts_fail_closed(self):
        for source in ('services:\n  pcga-status:\n    environment: {CUSTOM: 1}\n',
                       'services:\n  pcga-status:\n    volumes:\n      - /wrong:/pcga/secrets/pairing-server.crt:ro\n'):
            with self.assertRaises(ValueError): upgrade.compose_patch(source, '192.168.1.50')

    def test_rollback_restores_bytes_modes_and_removes_only_new_managed_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); portal = root / 'server.py'; new = root / 'unit'; config = root / 'config.json'
            portal.write_bytes(b'old portal'); portal.chmod(0o640); config.write_bytes(b'old secret configuration')
            mode = portal.stat().st_mode & 0o777
            def prepare(): config.write_bytes(b'new configuration')
            def fail(): raise RuntimeError('health failed')
            stopped, restored = Mock(), Mock()
            with self.assertRaisesRegex(RuntimeError, 'health failed'):
                upgrade.transaction({portal: (b'new portal', 0o644), new: (b'unit', 0o644)}, [config], root / 'backup', prepare, lambda: None, fail, stopped, restored)
            self.assertEqual(portal.read_bytes(), b'old portal'); self.assertEqual(config.read_bytes(), b'old secret configuration')
            self.assertEqual(portal.stat().st_mode & 0o777, mode); self.assertFalse(new.exists())
            stopped.assert_called_once(); restored.assert_called_once()
            self.assertEqual(json.loads((root / 'backup/restore.json').read_text())[0]['path'], str(portal))

    def test_rollback_still_restores_files_when_service_stop_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); file = root / 'server'; file.write_bytes(b'old')
            def fail(): raise RuntimeError('failure')
            with self.assertRaisesRegex(RuntimeError, 'rollback needs attention'):
                upgrade.transaction({file: (b'new', 0o644)}, [], root / 'backup', lambda: None, fail, lambda: None, fail, lambda: None)
            self.assertEqual(file.read_bytes(), b'old')

    def test_success_and_prepare_failure_are_transactional(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); file = root / 'server'
            callbacks = []
            upgrade.transaction({file: (b'new', 0o644)}, [], root / 'ok', lambda: callbacks.append('prepare'), lambda: callbacks.append('activate'), lambda: callbacks.append('validate'), lambda: None, lambda: None)
            self.assertEqual(file.read_bytes(), b'new'); self.assertEqual(callbacks, ['prepare', 'activate', 'validate'])
            def fail(): raise ValueError('preparation failed')
            with self.assertRaises(ValueError):
                upgrade.transaction({file: (b'other', 0o644)}, [], root / 'failed', fail, lambda: None, lambda: None, lambda: None, lambda: None)
            self.assertEqual(file.read_bytes(), b'new')

    def test_settings_require_an_explicit_group_and_do_not_emit_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            config, token = runtime.settings({}, path)
            self.assertFalse(config['enrollment_enabled']); self.assertEqual(token, '')
            (path / 'management-api-token').write_text('inert-secret')
            config, token = runtime.settings({}, path)
            self.assertFalse(config['enrollment_enabled'])
            (path / 'mobile-group-id').write_text('mobile-group-id')
            config, token = runtime.settings({}, path)
            self.assertTrue(config['enrollment_enabled']); self.assertEqual(config['auto_groups'], ['mobile-group-id'])
            self.assertNotIn('inert-secret', json.dumps(config))
            (path / 'management-url').write_text('https://user:password@example.test')
            with self.assertRaises(ValueError): runtime.settings({}, path)
        for value in ('127.0.0.1', '100.64.0.1', '8.8.8.8'):
            with self.assertRaises(ValueError): runtime.private_ip(value)

    def test_netbird_settings_bridge_reuses_existing_credential_and_validates_first(self):
        baseline = (ROOT / 'tools/netbird-remote-v0.19.76-reference.py').read_text()
        updated = upgrade.patch_netbird(baseline)
        self.assertEqual(updated, (ROOT / 'components/pcga-netbird-remote').read_text())
        self.assertEqual(upgrade.patch_netbird(updated), updated)
        module = types.ModuleType('netbird_pairing_test'); exec(compile(updated, 'helper', 'exec'), module.__dict__)
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory); credential = directory / 'token'; credential.write_text('test-only-secret')
            writes = Mock(); command = Mock(return_value=types.SimpleNamespace(returncode=0, stdout='{"ok":true,"configured":true}'))
            with patch.object(module, 'MANAGEMENT_API_TOKEN', credential), patch.object(module, 'SETUP_DIR', directory), patch.object(module, '_write_secret', writes), patch.object(module, 'run', command), patch.object(module, 'status', return_value={'configured': True}):
                result = module.configure_api({'mobile_group_id': 'mobile-group-id'})
                self.assertTrue(result['pairing_ready']); self.assertNotIn('test-only-secret', json.dumps(result))
                self.assertIn(unittest.mock.call(directory / 'mobile-group-id', 'mobile-group-id'), writes.call_args_list)
                result = module.configure_api({'mobile_group_id': 'mobile-group-id', 'management_url': 'https://192.168.1.50:9443'})
                self.assertTrue(result['pairing_ready'])
                self.assertIn(unittest.mock.call(directory / 'enrollment-management-url', 'https://192.168.1.50:9443'), writes.call_args_list)
                writes.reset_mock()
                self.assertFalse(module.configure_api({'mobile_group_id': 'bad group'})['ok']); writes.assert_not_called()

    def test_api_credential_action_is_refused_over_http_before_proxying(self):
        module = types.ModuleType('server_test'); module.__file__ = str(ROOT / 'components/pcga-status-server.py')
        exec(compile(self.after, module.__file__, 'exec'), module.__dict__)
        handler = object.__new__(module.Handler); body = b'{"action":"netbird-configure-api","api_token":"test-secret"}'
        handler.command = 'POST'; handler.path = '/api/control/action'; handler.connection = object()
        handler.headers = {'Content-Length': str(len(body)), 'Content-Type': 'application/json'}
        handler.rfile = io.BytesIO(body); handler.send_bytes = Mock()
        with patch.object(module, 'CONTROL_TOKEN_FILE') as token, patch.object(module.urllib.request, 'urlopen') as upstream:
            token.read_text.return_value = 'server-control-credential'
            handler.proxy_control()
            self.assertEqual(handler.send_bytes.call_args.args[0], 426); upstream.assert_not_called()

    def test_entrypoints_target_0200_and_preserve_arguments(self):
        self.assertIn('upgrade_to_v0.20.0.sh', (ROOT / 'upgrade.sh').read_text())
        shell = (ROOT / 'upgrade_to_v0.20.0.sh').read_text()
        self.assertIn('MANIFEST.sha256', shell); self.assertIn('upgrade_pairing.py" "$@"', shell)
        self.assertIn('ProtectSystem=strict', (ROOT / 'components/pcga-pairing.service').read_text())
        self.assertIn('User=pcga-pairing', (ROOT / 'components/pcga-pairing.service').read_text())

    def test_shared_credential_permissions_and_control_sandbox_are_compatible(self):
        self.assertTrue(safe_portal_permissions(0o640, 0, 77, 88, 77))
        self.assertTrue(safe_portal_permissions(0o600, 88, 77, 88, 77))
        for mode, owner, group in [(0o644, 0, 77), (0o660, 0, 77), (0o640, 0, 99), (0o600, 123, 77)]:
            self.assertFalse(safe_portal_permissions(mode, owner, group, 88, 77))
        control = (ROOT / 'components/pcga-control.service').read_text()
        writable = next(line.split('=', 1)[1].split() for line in control.splitlines() if line.startswith('ReadWritePaths='))
        self.assertTrue(any(runtime.CONFIG.is_relative_to(Path(item)) for item in writable if item.startswith('/')))
        self.assertEqual(runtime.CONFIG, Path('/etc/pc-game-archive/device-pairing'))

    def test_host_plan_is_read_only_and_uses_only_attached_lan_and_docker_subnets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); stack = root / 'stack'; (stack / 'status').mkdir(parents=True)
            (stack / 'status/server.py').write_text(self.before, encoding='utf-8')
            (stack / '.env').write_text('PCGA_LAN_IP=192.168.1.50\nSTATUS_PORT=9098\n')
            helper = root / 'netbird'; helper.write_bytes((ROOT / 'tools/netbird-remote-v0.19.76-reference.py').read_bytes())
            control = root / 'control'; control.write_bytes((ROOT / 'components/pcga-control').read_bytes())
            baseline = {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()}
            def command(args):
                if args[0] == 'ip': value = [{'ifname': 'eth0', 'addr_info': [{'family': 'inet', 'scope': 'global', 'local': '192.168.1.50', 'prefixlen': 24}]}]
                elif args[:2] == ['docker', 'inspect']: value = [{'NetworkSettings': {'Networks': {'pcga_default': {}}}}]
                else: value = [{'IPAM': {'Config': [{'Subnet': '172.22.0.0/16'}]}}]
                return types.SimpleNamespace(stdout=json.dumps(value))
            common = types.ModuleType('upgrade_catalog'); common.run = command
            with patch.dict(sys.modules, {'upgrade_catalog': common}), patch.object(upgrade, 'STACK', stack), patch.object(upgrade, 'NB_HELPER', helper), patch.object(upgrade, 'CONTROL', control), patch.object(upgrade, 'ETC', root / 'config'), patch.object(runtime, 'NETBIRD', root / 'netbird-settings'):
                _, _, config, updates = upgrade.host_plan()
                self.assertEqual(config['allowed_lan_cidrs'], ['172.22.0.0/16', '192.168.1.0/24'])
                self.assertEqual(config['portal_port'], 9098)
                self.assertIn(stack / 'status/server.py', updates)
                self.assertIn(control, updates)
            self.assertEqual(baseline, {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()})


if __name__ == '__main__': unittest.main()
