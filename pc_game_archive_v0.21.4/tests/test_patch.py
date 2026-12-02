import ast,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import install
class ProfilePatchTests(unittest.TestCase):
 def test_guarded_idempotent_patch_preserves_backend_and_compression(self):
  original=(ROOT/'references/portal-0.21.3.py').read_text(encoding='utf-8');updated=install.patch_portal(original)
  self.assertEqual(install.patch_portal(updated),updated)
  a,b=ast.parse(original),ast.parse(updated)
  for tree in (a,b):
   tree.body=[node for node in tree.body if not isinstance(node,ast.Assign) or not any(isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_HTML') for t in node.targets)]
  self.assertEqual(ast.dump(a),ast.dump(b))
  before=ast.literal_eval(install.assignment(original,'INDEX_HTML').value);after=ast.literal_eval(install.assignment(updated,'INDEX_HTML').value)
  self.assertIn('object-fit:contain',after);self.assertIn('Technical details &amp; tools',after)
  start=before.index("(function () {\n  const form=document.getElementById('compression-form')")
  end=before.index('</script>',start)
  self.assertIn(before[start:end],after)
  with self.assertRaises(ValueError):install.patch_portal(original.replace("VERSION = '0.21.3'","VERSION = '0.20.0'"))
 def test_control_version_only(self):
  original="VERSION = '0.21.3'\n# compression-\n"
  self.assertEqual(install.patch_control(original),"VERSION = '0.21.4'\n# compression-\n")
