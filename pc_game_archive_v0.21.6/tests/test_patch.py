import ast,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import install
class PatchTests(unittest.TestCase):
 def test_guarded_idempotent_and_backend_unchanged(self):
  source=(ROOT/'references/portal-0.21.5.py').read_text(encoding='utf-8');updated=install.patch_portal(source)
  self.assertEqual(install.patch_portal(updated),updated)
  a,b=ast.parse(source),ast.parse(updated)
  for tree in (a,b):tree.body=[n for n in tree.body if not isinstance(n,ast.Assign) or not any(isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_HTML') for t in n.targets)]
  self.assertEqual(ast.dump(a),ast.dump(b))
