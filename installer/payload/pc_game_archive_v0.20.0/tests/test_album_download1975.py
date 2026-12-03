"""Album ZIP regression suite: API boundaries, streaming and upgrade safety."""
import ast
import io
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_album
import upgrade_tv
import upgrade_audio

spec = importlib.util.spec_from_file_location('pcga_status_1975', ROOT / 'components/pcga-status-server.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
AID = 'a' * 32
UID = 'b' * 32
T1 = 'c' * 32
T2 = 'd' * 32


class UnseekableStream:
    """Like an HTTP response: writable but has no seek or tell."""
    def __init__(self):
        self.value = io.BytesIO()
    def write(self, block):
        return self.value.write(block)
    def flush(self):
        return None
    def getvalue(self):
        return self.value.getvalue()


class AlbumDownloadTests(unittest.TestCase):
    def test_upgrade_preserves_host_changes_and_can_repeat(self):
        prior = (ROOT / 'tools/server-v0.19.74-reference.py').read_text() + '\n# CUSTOM HOST CODE\n'
        target = upgrade_album.patched(prior)
        self.assertTrue(target.endswith('# CUSTOM HOST CODE\n'))
        self.assertEqual(ast.literal_eval(upgrade_audio.literal(target, 'VERSION')), '0.19.75')
        self.assertIn('def pcga_album_download_manifest(', target)
        self.assertEqual(target, upgrade_album.patched(target))

    def test_upgrade_from_legacy_72(self):
        source = (ROOT / 'tools/server-v0.19.71-test.py').read_text()
        target = upgrade_album.patched(source)
        self.assertEqual(ast.literal_eval(upgrade_audio.literal(target, 'VERSION')), '0.19.75')
        self.assertIn('pcgaPlaylistOverview', target)
        self.assertIn('Download album ZIP', target)

    def test_refuses_modified_music_ui(self):
        source = (ROOT / 'tools/server-v0.19.74-reference.py').read_text().replace('Download music', 'Altered UI', 1)
        # Stronger test: edit a known embedded phrase.
        source = source.replace('data-playlist-add-track', 'data-custom-add-track', 1)
        with self.assertRaisesRegex(ValueError, 'Installed portal differs|Installed music UI differs'):
            upgrade_album.patched(source)

    def test_current_release_matches_upgrader(self):
        current = (ROOT / 'components/pcga-status-server.py').read_text()
        self.assertEqual(current, upgrade_tv.patched(current))
        html = (ROOT / 'tools/portal-v0.19.76.html').read_text()
        self.assertIn('Download album ZIP', html)
        self.assertIn('data-playlist-add-track', html)
        self.assertIn('pcga-playlist-cover', html)
        self.assertIn('data-ui-theme="classic"', html)
        self.assertIn('href="/api/jellyfin/music/albums/${encodeURIComponent(musicParentId)}/download"', html)

    def test_only_music_album_is_allowed(self):
        with patch.object(mod, 'jellyfin_playback_user', return_value=(UID, 'User')), patch.object(mod, '_pcga_album_json', return_value={'Type': 'Movie', 'Id': AID}):
            with self.assertRaisesRegex(ValueError, 'Only music albums'):
                mod.pcga_album_download_manifest(AID)
        with self.assertRaises(ValueError):
            mod.pcga_album_download_manifest('../../etc/passwd')

    def test_album_pagination_safe_names_original_formats(self):
        calls = []
        tracks = [
            {'Type': 'Audio', 'Id': T1, 'AlbumId': AID, 'Name': '../Intro: Track', 'IndexNumber': 1, 'ParentIndexNumber': 1, 'MediaSources': [{'Path': '/srv/library/music/a/01 - Intro.flac'}]},
            {'Type': 'Audio', 'Id': T2, 'AlbumId': AID, 'Name': '../Intro: Track', 'IndexNumber': 1, 'ParentIndexNumber': 2, 'MediaSources': [{'Path': 'C:\\library\\music\\Disc 2\\02 - Intro.mp3'}]},
        ]
        def fake_load(path):
            calls.append(path)
            if '/Items/' + AID in path:
                return {'Type': 'MusicAlbum', 'Id': AID, 'Name': '../Test/Album', 'AlbumArtist': 'Great\\Artist'}
            return {'Items': tracks, 'TotalRecordCount': 2}
        with patch.object(mod, 'jellyfin_playback_user', return_value=(UID, 'User')), patch.object(mod, '_pcga_album_json', side_effect=fake_load):
            manifest = mod.pcga_album_download_manifest(AID)
        self.assertEqual(len(manifest['tracks']), 2)
        filenames = [t['filename'] for t in manifest['tracks']]
        self.assertTrue(filenames[0].endswith('.flac'))
        self.assertTrue(filenames[1].endswith('.mp3'))
        for path in filenames:
            self.assertNotIn('..', path)
            self.assertFalse(path.startswith('/'))
            self.assertNotIn('\\', path)
        self.assertIn('Disc 01', filenames[0])
        self.assertIn('Disc 02', filenames[1])
        self.assertIn('ParentId=' + AID, calls[1])

    def test_cannot_mix_items_from_other_album(self):
        with patch.object(mod, 'jellyfin_playback_user', return_value=(UID, 'User')), patch.object(mod, '_pcga_album_json', side_effect=[
            {'Type': 'MusicAlbum', 'Id': AID, 'Name': 'One'},
            {'Items': [{'Type': 'Audio', 'Id': T1, 'AlbumId': 'e'*32}]},
        ]):
            with self.assertRaisesRegex(RuntimeError, 'another album'):
                mod.pcga_album_download_manifest(AID)

    def test_stream_uncompressed_no_disk_or_transcoding(self):
        tracks = [{'id': T1, 'filename': 'Example/01 - First.flac'}, {'id': T2, 'filename': 'Example/02 - Second.mp3'}]
        manifest = {'folder': 'Example', 'filename': 'Example.zip', 'tracks': tracks}
        source = {T1: b'fLaC' + b'a' * 10000, T2: b'ID3' + b'b' * 12000}
        opened = []
        class FakeConn:
            def __init__(self, id):
                self.id = id
            def close(self):
                pass
        def fake_open(id):
            opened.append(id)
            return FakeConn(id), io.BytesIO(source[id])
        handler = object.__new__(mod.Handler)
        handler.wfile = UnseekableStream()
        status = []
        headers = {}
        handler.send_response = lambda code: status.append(code)
        handler.send_header = lambda key, val: headers.__setitem__(key, val)
        handler.end_headers = lambda: None
        handler.log_error = lambda *args: None
        with patch.object(mod, 'pcga_album_download_manifest', return_value=manifest), patch.object(mod, '_pcga_album_cover', return_value=('cover.jpg', b'\xff\xd8ART')), patch.object(mod, '_pcga_album_open_track', side_effect=fake_open):
            handler.send_album_download(AID)
        self.assertEqual(status, [200])
        self.assertIn('attachment', headers['Content-Disposition'])
        self.assertEqual(headers['Content-Type'], 'application/zip')
        self.assertEqual(opened, [T1, T2])
        with ZipFile(io.BytesIO(handler.wfile.getvalue())) as archive:
            self.assertEqual(archive.read(tracks[0]['filename']), source[T1])
            self.assertEqual(archive.read(tracks[1]['filename']), source[T2])
            self.assertEqual(archive.read('Example/cover.jpg'), b'\xff\xd8ART')
            self.assertEqual(archive.infolist()[0].compress_type, 0)

    def test_download_semaphore_caps_work(self):
        h = object.__new__(mod.Handler)
        captured = []
        h.send_bytes = lambda status, body, mimetype: captured.append(status)
        sem = mod._PCGA_ALBUM_DOWNLOAD_SLOTS
        sem.acquire(); sem.acquire()
        try:
            h.send_album_download(AID)
        finally:
            sem.release(); sem.release()
        self.assertEqual(captured, [429])

    def test_zip_download_rejects_failed_original(self):
        h = object.__new__(mod.Handler)
        errors = []
        h.send_bytes = lambda status, body, mimetype: errors.append(status)
        manifest = {'folder': 'Album', 'filename': 'Album.zip', 'tracks': [{'id': T1, 'filename': 'Album/01.flac'}]}
        with patch.object(mod, 'pcga_album_download_manifest', return_value=manifest), patch.object(mod, '_pcga_album_cover', return_value=None), patch.object(mod, '_pcga_album_open_track', side_effect=RuntimeError('Jellyfin HTTP 403')):
            h.send_album_download(AID)
        self.assertEqual(errors, [502])


if __name__ == '__main__':
    unittest.main()
