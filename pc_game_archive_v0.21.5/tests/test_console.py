import ast,sys,unittest
from pathlib import Path
from urllib.parse import urlparse,unquote,quote
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import install
ORIGINAL=(ROOT/'references/portal-0.21.4.py').read_text(encoding='utf-8')
UPDATED=install.patch_portal(ORIGINAL)
NAMES={'_pick','_platform_parts','_romm_provider_blocks','_romm_meta_value','_romm_text_list','_romm_image_url','_romm_screenshots','_romm_cover_url','normalize_romm_rom','console_asset_path','console_screenshot_urls','romm_screenshot_target','console_file_available','romm_cover_target','console_player_theme','emulator_player_html','serve_playjs'}
env={'Path':Path,'urlparse':urlparse,'unquote':unquote,'quote':quote,'EJS_CORES':{'snes':['snes9x'],'n64':['mupen64plus_next']},'PCGA_NATIVE_EMULATORS':{},'EJS_THREAD_CORES':set(),'EJS_CONTROL_SCHEMES':{},'playjs_ready':lambda:True,'PLAYJS_EXTENSIONS':{'.iso','.chd','.elf'}}
for node in ast.parse(UPDATED).body:
 if isinstance(node,ast.FunctionDef) and node.name in NAMES:exec(compile(ast.Module(body=[node],type_ignores=[]),'portal','exec'),env)
 elif isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('_playjs_original_rom','CONSOLE_NON_GAME_EXTENSIONS','CONSOLE_PLAYER_THEME') for t in node.targets):exec(compile(ast.Module(body=[node],type_ignores=[]),'portal','exec'),env)
class ConsoleTests(unittest.TestCase):
 def rom(self,**kw):return dict(id=42,fs_name='game.z64',platform_id=1,platform_slug='n64',platform_display_name='Nintendo 64',**kw)
 def test_resolved_metadata_and_manual_clear(self):
  data=self.rom(metadatum={'companies':['Nintendo'],'genres':['Adventure'],'first_release_date':911606400,'average_rating':92.4,'player_count':'1','age_ratings':['ESRB E']},igdb_metadata={'companies':['Wrong fallback']})
  result=env['normalize_romm_rom'](data)
  self.assertEqual(result['companies'],['Nintendo']);self.assertEqual(result['rating'],92.4);self.assertEqual(result['platform'],'Nintendo 64');self.assertEqual(result['player_count'],'1');self.assertEqual(result['age_ratings'],['ESRB E'])
  data.update(manual_metadata={'genres':[]},metadatum={'genres':[]});self.assertEqual(env['normalize_romm_rom'](data)['genres'],[])
 def test_provider_fallback_and_nested_names(self):
  result=env['normalize_romm_rom'](self.rom(igdb_metadata={'involved_companies':[{'company':{'name':'Nintendo'}}],'genres':[{'name':'Adventure'}],'age_ratings':[{'category':'ESRB','rating':'E'}]}))
  self.assertEqual(result['companies'],['Nintendo']);self.assertEqual(result['genres'],['Adventure']);self.assertEqual(result['age_ratings'],['ESRB E'])
 def test_gallery_mapping_dedup_and_proxy_boundary(self):
  data=self.rom(merged_screenshots=['/assets/romm/resources/42/one.jpg','//images.example/two.jpg'],screenshots=['/assets/romm/resources/42/one.jpg','javascript:bad','/assets/../secret'])
  self.assertEqual(env['normalize_romm_rom'](data)['screenshots'],['/api/games/media/42/0','https://images.example/two.jpg'])
  env['romm_json']=lambda path:data
  self.assertEqual(env['romm_screenshot_target'](42,0),'/assets/romm/resources/42/one.jpg')
  self.assertIsNone(env['romm_screenshot_target'](42,1));self.assertIsNone(env['romm_screenshot_target'](42,99))
  for path in ('/assets/%2e%2e/secret','/assets/a%5cb','file:///etc/passwd','//','/assets/a%00b'):
   self.assertIsNone(env['_romm_image_url'](path))
 def test_cached_artwork_timestamp_is_encoded(self):
  self.assertEqual(env['console_asset_path']('/assets/romm/cover.jpg?ts=2026-12-02 10:00:00'),'/assets/romm/cover.jpg?ts=2026-12-02%2010:00:00')
  self.assertIsNone(env['console_asset_path']('https://example.test/image.jpg'))
 def test_no_false_launch_for_artwork_or_missing_files(self):
  for name in ('photo.JPG','readme.txt','manual.pdf'):
   data=self.rom();data['fs_name']=name;result=env['normalize_romm_rom'](data);self.assertFalse(result['playable']);self.assertIsNone(result['player_url']);self.assertTrue(result['play_reason'])
  self.assertFalse(env['normalize_romm_rom'](self.rom(missing_from_fs=True))['playable'])
  self.assertEqual(env['normalize_romm_rom'](self.rom())['player_url'],'/games/play/42')
 def test_ps2_routing_and_unsupported_multifile_unchanged(self):
  data=self.rom();data.update(platform_slug='ps2',fs_name='game.iso');result=env['normalize_romm_rom'](data)
  self.assertEqual(result['engine'],'playjs');self.assertEqual(result['player_url'],'/games/ps2/42');self.assertTrue(result['experimental'])
  data['files']=[{},{}];self.assertFalse(env['normalize_romm_rom'](data)['playable'])
 def test_theme_applies_to_player_shell(self):
  page=env['emulator_player_html'](42).decode();self.assertIn('pcga-console-theme',page);self.assertIn('window.EJS_gameUrl=info.content_url',page)
  themed=env['console_player_theme'](b'<head></head><body>canvas</body>');self.assertIn(b'console-player-theme',themed);self.assertTrue(themed.endswith(b'<body>canvas</body>'))
 def test_version_guard_idempotent_and_pc_ui_preserved(self):
  self.assertEqual(install.patch_portal(UPDATED),UPDATED)
  before=ast.literal_eval(install.assignment(ORIGINAL,'INDEX_HTML').value);after=ast.literal_eval(install.assignment(UPDATED,'INDEX_HTML').value)
  start=before.index('let pcProfileGeneration=0;');end=before.index('\nasync function reviewRequest',start)
  self.assertIn(before[start:end],after)
  with self.assertRaises(ValueError):install.patch_portal(ORIGINAL.replace("VERSION = '0.21.4'","VERSION = '0.20.0'"))
if __name__=='__main__':unittest.main()
