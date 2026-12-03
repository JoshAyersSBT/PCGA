import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_ui

class UpgradeTests(unittest.TestCase):
    def test_upgrade_and_retry(self):
        old = (ROOT / 'tools/server-v0.19.49-test.py').read_text(encoding='utf-8')
        new = upgrade_ui.patched(old)
        self.assertIn('VERSION = "0.19.50"', new)
        self.assertIn('pcga-settings-search', new)
        self.assertEqual(upgrade_ui.patched(new), new)

    def test_refuses_modified_portal(self):
        old = (ROOT / 'tools/server-v0.19.49-test.py').read_text(encoding='utf-8')
        old = old.replace('PCGA Control Center', 'Custom Control Center', 1)
        with self.assertRaises(ValueError):
            upgrade_ui.patched(old)

if __name__ == '__main__': unittest.main()
