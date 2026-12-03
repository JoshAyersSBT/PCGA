import base64
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('pcga_playlist_test_server',ROOT/'components/pcga-status-server.py')
mod=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
UID='11223344556677889900aabbccddeeff'
PID='0123456789abcdef0123456789abcdef'
TID='fedcba9876543210fedcba9876543210'
EID='1234567890abcdef1234567890abcdef'

class PlaylistBackendTests(unittest.TestCase):
 def test_create_playlist_request(self):
  calls=[]
  def fake_http(path,method='GET',payload=None,mime=None):
   calls.append((path,method,payload,mime));return {'Id':PID}
  with patch.object(mod,'jellyfin_playback_user',return_value=(UID,'Tester')), patch.object(mod,'_pcga_playlist_http',side_effect=fake_http):
   d=mod.pcga_playlist_action('POST','/api/jellyfin/music/playlists',{'name':'My songs'})
  self.assertEqual(d['id'],PID)
  self.assertEqual(calls[0][0],'/Playlists')
  self.assertIn(b'"MediaType": "Audio"',calls[0][2])
 def test_rejects_non_audio_track(self):
  with patch.object(mod,'jellyfin_playback_user',return_value=(UID,'Tester')),patch.object(mod,'_pcga_playlist_http',side_effect=[{'Type':'Playlist','MediaType':'Audio'},{'Type':'Movie'}]):
   with self.assertRaisesRegex(ValueError,'Only music tracks'):
    mod.pcga_playlist_action('POST',f'/api/jellyfin/music/playlists/{PID}/items',{'track_id':TID})
 def test_custom_artwork_is_base64_on_jellyfin_wire(self):
  calls=[]
  def fake_http(path,method='GET',payload=None,mime=None):
   calls.append((path,method,payload,mime))
   if path.endswith('/Images/Primary'):return {}
   return {'Type':'Playlist','MediaType':'Audio'}
  pic=b'\xff\xd8\xff\xe0'+bytes(range(16))
  with patch.object(mod,'jellyfin_playback_user',return_value=(UID,'Tester')), patch.object(mod,'_pcga_playlist_http',side_effect=fake_http):
   d=mod.pcga_playlist_action('POST',f'/api/jellyfin/music/playlists/{PID}/art',{'mime':'image/jpeg','data':base64.b64encode(pic).decode()})
  self.assertTrue(d['ok']);self.assertEqual(calls[-1][0],f'/Items/{PID}/Images/Primary')
  self.assertEqual(calls[-1][2],base64.b64encode(pic));self.assertEqual(calls[-1][3],'image/jpeg')
 def test_artwork_invalid_and_large_rejected(self):
  with patch.object(mod,'jellyfin_playback_user',return_value=(UID,'Tester')),patch.object(mod,'_pcga_playlist_http',return_value={'Type':'Playlist','MediaType':'Audio'}):
   for data in ('@@@',base64.b64encode(b'NOT AN IMAGE').decode()):
    with self.assertRaises(ValueError):mod.pcga_playlist_action('POST',f'/api/jellyfin/music/playlists/{PID}/art',{'mime':'image/png','data':data})
 def test_listing(self):
  with patch.object(mod,'jellyfin_playback_user',return_value=(UID,'Tester')),patch.object(mod,'_pcga_playlist_http',return_value={'Items':[{'Id':PID,'Type':'Playlist','MediaType':'Audio','Name':'Shared','ImageTags':{'Primary':'aa'}},{'Id':TID,'Type':'Audio','Name':'Track'}]}):
   data=mod.pcga_playlist_action('GET','/api/jellyfin/music/playlists')
  self.assertEqual(len(data['items']),1);self.assertEqual(data['items'][0]['art_url'],f'/api/jellyfin/art/{PID}')

if __name__=='__main__':unittest.main()
