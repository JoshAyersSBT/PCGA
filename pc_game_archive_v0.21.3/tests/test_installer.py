import ast,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import install
class InstallerTests(unittest.TestCase):
    def test_exact_version_and_theme_preserved(self):
        source=(ROOT/'references/portal-0.21.2.py').read_text(encoding='utf-8')
        updated=install.patch_portal(source)
        self.assertEqual(install.patch_portal(updated),updated)
        self.assertEqual(ast.literal_eval(install.assignment(updated,'VERSION').value),'0.21.3')
        html=ast.literal_eval(install.assignment(updated,'INDEX_HTML').value)
        self.assertIn('data-compression="workers"',html)
        self.assertIn('Apply &amp; start encoding',html)
        self.assertIn('function applyPortalSettings',html)
        with self.assertRaises(ValueError):install.patch_portal(source.replace("VERSION = '0.21.2'","VERSION = '0.20.0'"))
