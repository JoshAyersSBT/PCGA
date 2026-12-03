import ast
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_audio as upgrade


class SoulbeetUpgradeTests(unittest.TestCase):
    def test_upgrade_1948_preserves_customizations_and_retries(self):
        source = (ROOT / 'tools/control-v0.19.48.txt').read_text(encoding='utf-8') + '\nLOCAL_CUSTOM = True\n'
        installed = upgrade.patch_control(source)
        self.assertIn('LOCAL_CUSTOM = True', installed)
        self.assertEqual(ast.literal_eval(upgrade.literal(installed, 'VERSION')), '0.19.49')
        self.assertIn('/audio/soulbeet/album-search', installed)
        self.assertEqual(installed, upgrade.patch_control(installed))

    def test_portal_upgrade_1948_preserves_theme_and_retry(self):
        source = (ROOT / 'tools/server-v0.19.48.txt').read_text(encoding='utf-8')
        installed = upgrade.patch_portal(source)
        html = ast.literal_eval(upgrade.literal(installed, 'INDEX_HTML'))
        self.assertIn('pcga-album-search', html)
        self.assertIn("const PORTAL_SETTINGS_KEY='pcga-portal-customization-v1'", html)
        self.assertEqual(installed, upgrade.patch_portal(installed))

    def test_album_actions_require_https_and_same_origin(self):
        source = (ROOT / 'components/pcga-status-server.py').read_text(encoding='utf-8')
        node = upgrade.function_node(source, 'proxy_control', 'Handler')
        function = ast.get_source_segment(source, node)
        self.assertIn("same-origin-required", function)
        self.assertIn("https-required", function)


if __name__ == '__main__':
    unittest.main()
