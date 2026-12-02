import ast,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import install
class PatchTests(unittest.TestCase):
 def test_patch_preserves_backend_and_is_guarded(self):
  source=(ROOT/'references/portal-0.22.1.py').read_text(encoding='utf-8');updated=install.patch_portal(source);self.assertEqual(install.patch_portal(updated),updated)
  a,b=ast.parse(source),ast.parse(updated)
  for tree in (a,b):tree.body=[n for n in tree.body if not isinstance(n,ast.Assign) or not any(isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_HTML') for t in n.targets)]
  self.assertEqual(ast.dump(a),ast.dump(b))
  self.assertIn('game-catalog-layout',updated)
  with self.assertRaises(ValueError):install.patch_portal(source.replace("VERSION = '0.22.1'","VERSION = '0.21.6'"))
