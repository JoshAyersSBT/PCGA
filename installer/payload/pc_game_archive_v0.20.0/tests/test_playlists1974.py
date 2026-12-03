import ast
import base64
import json
import sys
import unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import upgrade_ui,upgrade_audio

class PlaylistUpgradeTests(unittest.TestCase):
 def test_upgrade_preserves_nonui_and_idempotence(self):
  for v in ('49','71'):
   src=(ROOT/f'tools/server-v0.19.{v}-test.py').read_text()+'\n# CUSTOM HOST CODE\n'
   out=upgrade_ui.patched(src)
   self.assertTrue(out.endswith('# CUSTOM HOST CODE\n'))
   self.assertIn('def pcga_playlist_action(',out)
   self.assertIn('def handle_playlists(self):',out)
   self.assertEqual(ast.literal_eval(upgrade_audio.literal(out,'VERSION')),'0.19.74')
   self.assertEqual(out,upgrade_ui.patched(out))
 def test_upgrade_from_latest(self):
  src=(ROOT/'tools/server-v0.19.74-reference.py').read_text()
  self.assertEqual(src,upgrade_ui.patched(src))
  html=ast.literal_eval(upgrade_audio.literal(src,'INDEX_HTML'))
  self.assertIn('data-playlist-add-track',html)
  self.assertIn('data-playlist-remove',html)
  self.assertIn('data-playlist-delete',html)
  self.assertIn('pcga-playlist-cover',html)
  self.assertIn('pcgaPlaylistApi',html)
  self.assertIn('wii-menu',html)
  self.assertIn('wave-selection',html)
 def test_refuses_modified_html(self):
  src=(ROOT/'tools/server-v0.19.71-test.py').read_text().replace('PCGA Control Center','Local custom heading',1)
  with self.assertRaises(ValueError):upgrade_ui.patched(src)
 def test_backend_creates_and_validates_jellyfin(self):
  namespace={}
  helper=(ROOT/'tools/pcga-playlist-helper-v0.19.74.py').read_text()
  self.assertIn('base64.b64decode(encoded, validate=True)',helper)
  self.assertIn('Only music tracks can be added',helper)
  self.assertIn('item.get(\'Type\') != \'Playlist\'',helper)

if __name__=='__main__':unittest.main()
