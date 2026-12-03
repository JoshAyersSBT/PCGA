"""Offline real source guards across the entire bootstrap-to-current path."""
import ast
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def version(source):
    return next(ast.literal_eval(n.value) for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets))


class SourcePathTests(unittest.TestCase):
    def test_golden_baseline_and_all_current_guarded_portal_transitions(self):
        folder=ROOT/'installer/payload/pc_game_archive_v0.20.0';sys.path.insert(0,str(folder))
        module=load(folder/'upgrade_pairing.py','pcga_path_0200')
        source=module.patched((ROOT/'installer/payload/bootstrap-0.19.76/components/pcga-status-server.py').read_text())
        control=module.patch_control_version((ROOT/'installer/payload/bootstrap-0.19.76/components/pcga-control').read_text())
        self.assertEqual(version(source),'0.20.0');self.assertEqual(version(control),'0.20.0')
        module.patch_netbird((ROOT/'installer/payload/bootstrap-0.19.76/components/pcga-netbird-remote').read_text())
        for folder in sorted([*ROOT.glob('pc_game_archive_v0.21.*'),*ROOT.glob('pc_game_archive_v0.22.*')]):
            target=folder.name.split('_v')[-1]
            sys.path.insert(0,str(folder))
            try:
                module=load(folder/'install.py','pcga_path_'+target.replace('.','_'))
                function=getattr(module,'patch_portal',None) or module.patch_server
                source=function(source);self.assertEqual(version(source),target);compile(source,'candidate','exec')
                if hasattr(module,'patch_control'):control=module.patch_control(control);self.assertEqual(version(control),target)
            except Exception as error:
                self.fail(target+': '+type(error).__name__+': '+str(error)[:200])
        self.assertTrue('Resume latest state' in source,'Saved-state UI survived the full upgrade chain')
        self.assertTrue('Recheck routing rules' in source,'Classifier UI survived the full upgrade chain')


if __name__=='__main__':unittest.main()
