import ast
import importlib.util
from pathlib import Path
import re
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('theme_installer',ROOT/'install.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class ThemePatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original=(ROOT/'references/portal-0.21.1.py').read_text(encoding='utf-8')
        cls.candidate=m.patch_portal(cls.original)
        cls.html=ast.literal_eval(m.assignment(cls.candidate,'INDEX_HTML').value)

    def test_patch_idempotent_and_version_guarded(self):
        compile(self.candidate,'portal','exec');self.assertEqual(m.patch_portal(self.candidate),self.candidate)
        self.assertEqual(ast.literal_eval(m.assignment(self.candidate,'VERSION').value),'0.21.2')
        with self.assertRaises(ValueError):m.patch_portal(self.original.replace("VERSION = '0.21.1'","VERSION = '0.21.0'",1))

    def test_only_index_and_version_change(self):
        before=ast.parse(self.original);after=ast.parse(self.candidate)
        def rest(tree):
            return [ast.dump(n) for n in tree.body if not (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('INDEX_HTML','VERSION') for t in n.targets))]
        self.assertEqual(rest(before),rest(after))

    def test_shared_theme_control_wrappers(self):
        panel=(ROOT/'components/compression-panel.html').read_text(encoding='utf-8')
        self.assertEqual(panel.count('data-compression='),panel.count('<span class="settings-control'))
        self.assertNotIn('type="search"',panel)
        css=(ROOT/'components/compression-panel.css').read_text(encoding='utf-8')
        self.assertNotRegex(css,r'#[0-9a-fA-F]{3,8}\b|rgba?\(')
        self.assertNotIn('var(--panel,',css);self.assertNotIn('var(--border,',css)
        self.assertNotRegex(css,r'font-size:\s*\d+px')
        self.assertIn('accent-color:var(--accent)',css)
        self.assertIn('id="compression-activity" class="settings-card"',self.html)

    def test_apply_button_is_outside_hidden_preview(self):
        panel=(ROOT/'components/compression-panel.html').read_text(encoding='utf-8')
        self.assertEqual(panel.count('id="compression-queue"'),1)
        self.assertLess(panel.index('id="compression-queue"'),panel.index('id="compression-review"'))
        self.assertIn('Apply &amp; start encoding',panel)
        self.assertIn('Preview &amp; estimate',panel)

    def test_control_only_changes_version(self):
        original="VERSION = '0.21.1'\n# compression- dispatcher\ndef worker(): return 'unchanged'\n"
        result=m.patch_control(original)
        self.assertEqual(result,original.replace("'0.21.1'","'0.21.2'",1))
        self.assertEqual(m.patch_control(result),result)


if __name__=='__main__':unittest.main()
