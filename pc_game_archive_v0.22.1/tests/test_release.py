import ast,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import install
class ReleaseTests(unittest.TestCase):
 def test_portal_upgrade_is_guarded_and_preserves_backend(self):
  original=(ROOT/'references/portal-0.22.0.py').read_text(encoding='utf-8');updated=install.patch_portal(original)
  self.assertEqual(install.patch_portal(updated),updated)
  a,b=ast.parse(original),ast.parse(updated)
  for tree in (a,b):tree.body=[n for n in tree.body if not isinstance(n,ast.Assign) or not any(isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_HTML') for t in n.targets)]
  self.assertEqual(ast.dump(a),ast.dump(b))
  html=ast.literal_eval(install.assignment(updated,'INDEX_HTML').value)
  self.assertEqual(html.count('id="archive-import-browser"'),1);self.assertIn("const ids=['archive-import-browser'",html)
  for marker in ('consoleProfileGeneration','pcProfileGeneration','compression-form'):self.assertIn(marker,html)
  with self.assertRaises(ValueError):install.patch_portal(original.replace("VERSION = '0.22.0'","VERSION = '0.20.0'"))
 def test_control_keeps_existing_actions(self):
  original=(ROOT/'references/control-0.22.0.py').read_text(encoding='utf-8');updated=install.patch_control(original)
  self.assertEqual(install.patch_control(updated),updated)
  self.assertIn("if name.startswith('archive-')",updated);self.assertIn("if name.startswith('compression-')",updated)
  self.assertIn("'/usr/local/sbin/pcga-archive-import','rpc'",updated)
