import ast
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import install


class PatchTests(unittest.TestCase):
    def test_guard_idempotence_and_preserve_all_portal_backend_functions(self):
        source=(ROOT/'references/portal-0.22.3.py').read_text(encoding='utf-8');updated=install.patch_portal(source)
        self.assertEqual(install.patch_portal(updated),updated)
        original,current=ast.parse(source),ast.parse(updated)
        for tree in (original,current):
            tree.body=[n for n in tree.body if not isinstance(n,ast.Assign) or not any(isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_HTML') for t in n.targets)]
        self.assertEqual(ast.dump(original),ast.dump(current))
        self.assertIn('Recheck routing rules',updated)
        with self.assertRaises(ValueError):install.patch_portal(source.replace("VERSION = '0.22.3'","VERSION = '0.21.6'"))

    def test_worker_embeds_exact_reviewed_rules_and_linux_shebang(self):
        worker=(ROOT/'components/pcga-archive-import').read_bytes()
        self.assertNotIn(b'\r',worker);self.assertTrue(worker.startswith(b'#!/usr/bin/env python3\n'))
        self.assertIn((ROOT/'components/rom-classifier.py').read_text(encoding='utf-8'),worker.decode())


if __name__=='__main__':unittest.main()
