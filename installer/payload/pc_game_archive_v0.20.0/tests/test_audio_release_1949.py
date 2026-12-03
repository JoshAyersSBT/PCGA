import ast
import contextlib
import importlib.util
import os
import subprocess
import shutil
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_audio as upgrade
from test_wolf_catalog_1939 import test_directory


class AudioRelease1949(unittest.TestCase):
    def setUp(self):
        self.control = (ROOT / 'tools/control-v0.19.43.txt').read_text(encoding='utf-8')
        self.portal = (ROOT / 'tools/server-v0.19.43.txt').read_text(encoding='utf-8')

    def test_control_preserves_local_changes_and_retries(self):
        source = self.control + '\nLOCAL_CUSTOMIZATION = "preserved"\n'
        result = upgrade.patch_control(source)
        self.assertIn('LOCAL_CUSTOMIZATION = "preserved"', result)
        self.assertEqual(ast.literal_eval(upgrade.literal(result, 'VERSION')), '0.19.49')
        services = ast.literal_eval(upgrade.literal(result, 'DOCKER_SERVICES'))
        self.assertEqual(services['soulbeet'], 'pcga-soulbeet')
        self.assertEqual(services['netbird'], 'pcga-netbird')
        self.assertEqual(upgrade.patch_control(result), result)
        compile(result, 'installed-control', 'exec')

    def test_real_1942_control_migrates_radio_and_netbird(self):
        source = (ROOT / 'tools/pcga-control-v0.19.42.txt').read_text(encoding='utf-8')
        result = upgrade.patch_control(source + '\nLOCAL_FIX = True\n')
        names = {n.name for n in ast.parse(result).body if isinstance(n, ast.FunctionDef)}
        self.assertTrue({'radio_search', 'radio_favorites', 'radio_favorite', 'radio_count_click'} <= names)
        self.assertIn('"netbird-configure-api"', result)
        self.assertIn('"/audio/radio/search"', result)
        self.assertIn('LOCAL_FIX = True', result)
        self.assertEqual(upgrade.patch_control(result), result)

    def test_confirmed_1942_portal_is_accepted(self):
        source = (ROOT / 'tools/pcga-status-server.py-v0.19.42.txt').read_text(encoding='utf-8')
        html = ast.literal_eval(upgrade.literal(source, 'INDEX_HTML'))
        import hashlib
        self.assertEqual(hashlib.sha256(html.encode()).hexdigest(), '8525b7bef2be0843b5f94786c17afa879bf2853f77d9aaf55ccd0eb56e1597d2')
        result = upgrade.patch_portal(source)
        self.assertIn("const PORTAL_BUILD_VERSION='0.19.49'", result)
        self.assertIn('data-audio-hub="soulbeet"', result)
        self.assertIn('data-audio-hub="radio"', result)

    def test_portal_preserves_backend_and_retries(self):
        source = self.portal + '\nLOCAL_BACKEND_FIX = True\n'
        result = upgrade.patch_portal(source)
        self.assertIn('LOCAL_BACKEND_FIX = True', result)
        self.assertIn("const PORTAL_BUILD_VERSION='0.19.49'", result)
        self.assertIn('pcga-polish-1945', result)
        self.assertIn('data-audio-hub="soulbeet"', result)
        self.assertEqual(upgrade.patch_portal(result), result)
        original = ast.parse(self.portal)
        updated = ast.parse(result)
        # A real backend function outside the changed startup path is unchanged.
        old = next(n for n in original.body if isinstance(n, ast.FunctionDef) and n.name == 'build_status')
        new = next(n for n in updated.body if isinstance(n, ast.FunctionDef) and n.name == 'build_status')
        self.assertEqual(ast.dump(old), ast.dump(new))

    def test_previously_installed_ui_candidate_is_supported(self):
        node = upgrade.literal(self.portal, 'INDEX_HTML')
        html = (ROOT / 'tools/portal-ui1945.html').read_text(encoding='utf-8')
        source = upgrade.replace_node(self.portal, node, "r'''" + html + "'''")
        self.assertIn("const PORTAL_BUILD_VERSION='0.19.49'", upgrade.patch_portal(source))

    def test_unknown_portal_modification_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'differs'):
            upgrade.patch_portal(self.portal.replace('<title>Media Hub</title>', '<title>Custom</title>'))

    def test_unknown_handler_modification_is_rejected(self):
        source = self.portal.replace('def proxy_control(self) -> None:', 'def proxy_control(self) -> None:\n        local_fix = True', 1)
        with self.assertRaisesRegex(ValueError, 'Locally modified'):
            upgrade.patch_portal(source)

    def test_older_or_newer_versions_are_not_silently_overwritten(self):
        for version in ('0.19.40', '0.19.50'):
            with self.subTest(version=version), self.assertRaises(ValueError):
                upgrade.patch_control(self.control.replace('VERSION = "0.19.43"', 'VERSION = "' + version + '"', 1))

    def test_standard_release_entrypoint_and_checksums(self):
        wrapper = (ROOT / 'upgrade.sh').read_text()
        script = (ROOT / 'upgrade_to_v0.19.49.sh').read_text()
        self.assertIn('upgrade_to_v0.19.49.sh', wrapper)
        self.assertIn('sha256sum --check --quiet MANIFEST.sha256', script)
        self.assertIn('python3 "$HERE/upgrade_audio.py"', script)

    def test_backend_version_and_ui_build_agree(self):
        html = ast.literal_eval(upgrade.literal((ROOT / 'components/pcga-status-server.py').read_text(encoding='utf-8'), 'INDEX_HTML'))
        self.assertIn("const PORTAL_BUILD_VERSION='0.19.49'", html)
        self.assertIn("const PORTAL_SETTINGS_KEY='pcga-portal-customization-v1'", html)

    def test_account_configuration_requires_https(self):
        source = (ROOT / 'components/pcga-status-server.py').read_text(encoding='utf-8')
        method = upgrade.function_node(source, 'proxy_control', 'Handler')
        text = ast.get_source_segment(source, method)
        self.assertIn("source_action == 'soulbeet-configure' and not isinstance(self.connection, ssl.SSLSocket)", text)

    def test_raw_source_admin_ports_are_loopback_only(self):
        compose = (ROOT / 'components/compose.soulbeet.yml').read_text()
        for port in (9765, 4533, 5030):
            self.assertIn(f'127.0.0.1:{port}:{port}/tcp', compose)
        self.assertIn('@PCGA_MUSIC_ROOT@:/music:ro', compose)

    def test_proxy_module_is_mounted_and_importable_from_app(self):
        compose = (ROOT / 'components/compose.soulbeet.yml').read_text()
        self.assertIn('./status/pcga_soulbeet_proxy.py:/app/pcga_soulbeet_proxy.py:ro', compose)
        with test_directory() as directory:
            app = Path(directory) / 'app'
            app.mkdir()
            script = app / 'server.py'
            script.write_text('from pcga_soulbeet_proxy import start_soulbeet_proxy\n', encoding='utf-8')
            missing = subprocess.run([sys.executable, '-S', str(script)], capture_output=True, text=True, timeout=15)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn('pcga_soulbeet_proxy', missing.stderr)
            shutil.copyfile(ROOT / 'components/pcga_soulbeet_proxy.py', app / 'pcga_soulbeet_proxy.py')
            present = subprocess.run([sys.executable, '-S', str(script)], capture_output=True, text=True, timeout=15)
            self.assertEqual(present.returncode, 0, present.stderr)

    def test_failed_image_pull_restores_installed_files(self):
        with test_directory() as directory:
            root = Path(directory)
            stack = root / 'stack'
            (stack / 'status').mkdir(parents=True)
            sbin = root / 'sbin'
            sbin.mkdir()
            archive = root / 'archive'
            archive.mkdir()
            etc = root / 'etc'
            etc.mkdir()
            (etc / 'archive-root').write_text(str(archive))
            state = root / 'state'
            state.mkdir()
            control = sbin / 'pcga-control'
            portal = stack / 'status/server.py'
            control.write_text(self.control, encoding='utf-8')
            portal.write_text(self.portal, encoding='utf-8')
            for name in ('pcga-netbird-remote', 'pcga-thin-client-bootstrap'):
                (sbin / name).write_bytes((ROOT / 'tools' / (name + '-v0.19.42.txt')).read_bytes())
            (stack / '.env').write_text('LOCAL_SETTING=preserve\n')
            original = {p: p.read_bytes() for p in (control, portal, stack / '.env')}

            def mapped_path(value):
                text = str(value)
                if text == '/etc/pc-game-archive/archive-root':
                    return etc / 'archive-root'
                if text == '/var/lib/pc-game-archive/audio-sources':
                    return state
                prefix = '/var/backups/pc-game-archive'
                if text == prefix or text.startswith(prefix + '/'):
                    return root / 'backups' / text[len(prefix):].lstrip('/')
                return Path(value)

            commands = []
            def run(args, **kwargs):
                commands.append(args)
                if args[:2] == ['docker', 'inspect']:
                    return SimpleNamespace(returncode=1, stdout='', stderr='missing')
                if 'pull' in args:
                    raise RuntimeError('simulated image pull failure')
                return SimpleNamespace(returncode=0, stdout='', stderr='')

            class FakeLoader:
                def __init__(self, name, filename): self.name = name
                def create_module(self, spec): return None
                def exec_module(self, module):
                    module.bootstrap = lambda: None

            class Probe:
                def bind(self, address): pass
                def close(self): pass

            native_mkdir = Path.mkdir
            def mkdir(path, mode=0o777, parents=False, exist_ok=False):
                return native_mkdir(path, mode=0o755 if os.name == 'nt' and mode == 0o700 else mode,
                                    parents=parents, exist_ok=exist_ok)

            with contextlib.ExitStack() as contexts:
                for obj, name, value in [(upgrade, 'STACK', stack), (upgrade, 'SBIN', sbin),
                                         (upgrade, 'Path', mapped_path), (upgrade.common, 'STACK', stack),
                                         (upgrade.common, 'run', run), (upgrade.common, 'log', lambda *a: None),
                                         (Path, 'mkdir', mkdir), (upgrade.socket, 'socket', Probe)]:
                    contexts.enter_context(patch.object(obj, name, value))
                contexts.enter_context(patch.object(upgrade.os, 'geteuid', return_value=0, create=True))
                contexts.enter_context(patch('importlib.machinery.SourceFileLoader', FakeLoader))
                with self.assertRaisesRegex(RuntimeError, 'simulated image pull failure'):
                    upgrade.main()
            for path, data in original.items():
                self.assertEqual(path.read_bytes(), data)
            self.assertFalse((sbin / 'pcga-soulbeet').exists())
            self.assertFalse((stack / 'compose.soulbeet.yml').exists())
            self.assertTrue(list((root / 'backups').glob('*/restore.json')))
            self.assertFalse(any('wolf' in command for command in commands))


if __name__ == '__main__':
    unittest.main()
