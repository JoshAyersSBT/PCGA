"""Regression coverage for the UI and patch installer's release identity."""
import ast
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_pairing as upgrade


class VersionTests(unittest.TestCase):
    def test_existing_0200_display_is_repaired_and_local_code_survives(self):
        current = (ROOT / 'components/pcga-status-server.py').read_text(encoding='utf-8')
        old = upgrade.replace_node(current, upgrade.literal(current, 'INDEX_HTML'), "INDEX_HTML = r'''" + upgrade.portal_html(legacy_version_display=True) + "'''")
        self.assertEqual(upgrade.patched(old), current)
        self.assertEqual(upgrade.patched(old + '\n# local code\n'), current + '\n# local code\n')
        self.assertEqual(upgrade.patched(current), current)

    def test_display_uses_live_portal_version_and_build_fallback(self):
        html = upgrade.portal_html()
        self.assertIn('<strong id="cc-system-version">0.20.0</strong>', html)
        if not shutil.which('node'):
            self.skipTest('Node is optional on the appliance; browser assignment is tested during packaging')
        # Execute the actual render function's version assignment in a minimal DOM.
        assignment = html.split('function renderControlCenter(){', 1)[1].split(';', 1)[0]
        script = "const element={};const document={getElementById:()=>element};const PORTAL_BUILD_VERSION='0.20.0';let latestStatus=null;"
        script += assignment + ";if(element.textContent!=='0.20.0')throw Error('fallback');latestStatus={version:'0.20.1'};"
        script += assignment + ";if(element.textContent!=='0.20.1')throw Error('live status');"
        subprocess.run(['node', '-e', script], check=True, capture_output=True)

    def test_patch_installer_rejects_same_and_older_release(self):
        source = (ROOT / 'components/pcga-control').read_text(encoding='utf-8')
        self.assertEqual(ast.literal_eval(upgrade.literal(source, 'VERSION')), upgrade.VERSION)
        # Isolate the real ZIP validation code without importing host services.
        nodes = ast.parse(source).body
        functions = '\n\n'.join(ast.get_source_segment(source, node) for node in nodes if isinstance(node, ast.FunctionDef) and node.name in ('_version_tuple', '_safe_extract_patch'))
        namespace = {'Path': Path, 'zipfile': zipfile, 'VERSION': upgrade.VERSION}
        exec('import re\n' + functions, namespace)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for version in ('0.19.30', '0.19.76', '0.20.0'):
                archive = root / 'patch.zip'
                with zipfile.ZipFile(archive, 'w') as output:
                    output.writestr(f'pc_game_archive_v{version}/upgrade_to_v{version}.sh', '#!/bin/sh\n')
                with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'not newer than installed 0.20.0'):
                    namespace['_safe_extract_patch'](archive, root / 'extract')
            self.assertGreater(namespace['_version_tuple']('0.20.1'), namespace['_version_tuple'](upgrade.VERSION))

    def test_control_patch_preserves_local_code_and_refuses_unknown_release(self):
        for version in ('0.19.49', '0.19.76', '0.20.0'):
            result = upgrade.patch_control_version(f'VERSION = "{version}"\nLOCAL = 42\n')
            self.assertIn('LOCAL = 42', result)
            self.assertEqual(ast.literal_eval(upgrade.literal(result, 'VERSION')), upgrade.VERSION)
            self.assertEqual(upgrade.patch_control_version(result), result)
        with self.assertRaises(ValueError):
            upgrade.patch_control_version('VERSION = "0.21.0"\n')


if __name__ == '__main__':
    unittest.main()
