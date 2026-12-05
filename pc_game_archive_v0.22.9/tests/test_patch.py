import ast
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import patch

class PatchTests(unittest.TestCase):
    def test_patch_is_guarded_idempotent_and_preserves_python_backend(self):
        for filename,fn in [('portal-0.22.8.py',patch.portal),('pcga-control-0.22.8',patch.control)]:
            source=(ROOT/'references'/filename).read_text(encoding='utf-8');fixed=fn(source)
            self.assertEqual(fn(fixed),fixed);compile(fixed,filename,'exec')
            def backend(value):
                return ast.dump(ast.Module(body=[n for n in ast.parse(value).body if not(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {'VERSION','INDEX_HTML'} for t in n.targets))],type_ignores=[]))
            self.assertEqual(backend(source),backend(fixed))
            with self.assertRaises(ValueError):fn(source.replace("VERSION = '0.22.8'","VERSION = '0.22.5'"))
    def test_no_duplicate_home_indicator_or_extra_compression_requests(self):
        source=patch.portal((ROOT/'references/portal-0.22.8.py').read_text(encoding='utf-8'))
        tree=ast.parse(source);html=ast.literal_eval(next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets)).value)
        self.assertNotIn('id="compression-activity"',html)
        self.assertEqual(html.count('id="pipeline-compression-queue"'),0)
        self.assertNotIn('fetch(', (ROOT/'components/pipeline-activity.js').read_text())
        self.assertIn("document.dispatchEvent(new CustomEvent('pcga:compression-state'",html)
        self.assertIn('Cancel NAS changes',html);self.assertIn('id="cc-nas-access-age"',html)

if __name__=='__main__':unittest.main()
