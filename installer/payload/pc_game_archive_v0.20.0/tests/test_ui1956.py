import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_ui

class UpgradeTests(unittest.TestCase):
    def test_upgrade_49_and_50_and_retry(self):
        for version in ('49', '50', '51', '52', '53', '54', '55'):
            with self.subTest(version=version):
                old = (ROOT / ('tools/server-v0.19.'+version+'-test.py')).read_text(encoding='utf-8')
                new = upgrade_ui.patched(old)
                self.assertIn('VERSION = "0.19.56"', new)
                self.assertIn('xmb-wave', new)
                self.assertEqual(upgrade_ui.patched(new), new)
    def test_refuses_modified_portal(self):
        old = (ROOT / 'tools/server-v0.19.50-test.py').read_text(encoding='utf-8')
        old = old.replace('PCGA Control Center', 'Custom Control Center', 1)
        with self.assertRaises(ValueError): upgrade_ui.patched(old)

if __name__ == '__main__': unittest.main()
