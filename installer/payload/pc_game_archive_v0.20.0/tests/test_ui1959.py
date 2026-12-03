import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_ui

class UpgradeTests(unittest.TestCase):
    def test_upgrade_reviewed_releases_and_retry(self):
        for version in ('49', '58'):
            with self.subTest(version=version):
                old = (ROOT / ('tools/server-v0.19.'+version+'-test.py')).read_text(encoding='utf-8')
                new = upgrade_ui.patched(old)
                self.assertIn('VERSION = "0.19.59"', new)
                self.assertIn('id="pcga-three-vendor"', new)
                self.assertIn('fractal-ring', new)
                self.assertIn('fractal-flight', new)
                self.assertIn('function regenerate(mesh,index,generation)', new)
        self.assertEqual(upgrade_ui.patched(new), new)
    def test_refuses_modified_portal(self):
        old = (ROOT / 'tools/server-v0.19.56-test.py').read_text(encoding='utf-8')
        old = old.replace('PCGA Control Center', 'Custom Control Center', 1)
        with self.assertRaises(ValueError): upgrade_ui.patched(old)

if __name__ == '__main__': unittest.main()
