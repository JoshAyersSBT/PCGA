import ast,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import upgrade_ui,upgrade_audio
class UpgradeTests(unittest.TestCase):
 def test_from_49_and_61_and_idempotence(self):
  for version in ('49','71'):
   with self.subTest(version=version):
    old=(ROOT / ('tools/server-v0.19.'+version+'-test.py')).read_text(encoding='utf-8')
    result=upgrade_ui.patched(old)
    self.assertEqual(ast.literal_eval(upgrade_audio.literal(result,'VERSION')),'0.19.74')
    self.assertEqual(ast.literal_eval(upgrade_audio.literal(result,'INDEX_HTML')),ast.literal_eval(upgrade_audio.literal((ROOT/'components/pcga-status-server.py').read_text(encoding='utf-8'),'INDEX_HTML')))
    self.assertIn('wii-menu',result)
    self.assertIn('wave-selection',result)
    self.assertIn('data-music-expand',result)
    self.assertIn('Audio library: common readability',result)
    self.assertIn('wave-audio-selection',result)
    self.assertIn('.review-title-controls{{display:grid;',result)
    self.assertEqual(upgrade_ui.patched(result),result)
 def test_refuses_modified_portal(self):
  old=(ROOT/'tools/server-v0.19.49-test.py').read_text(encoding='utf-8').replace('PCGA Control Center','Custom Control Center',1)
  with self.assertRaises(ValueError): upgrade_ui.patched(old)
 def test_preserves_non_ui_custom_code(self):
  old=(ROOT/'tools/server-v0.19.49-test.py').read_text(encoding='utf-8')+'\n# local custom code sentinel\n'
  self.assertTrue(upgrade_ui.patched(old).endswith('# local custom code sentinel\n'))
if __name__=='__main__': unittest.main()
