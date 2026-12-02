import importlib.util
from pathlib import Path
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer
import unittest
from unittest.mock import patch
import install

REFERENCE = Path(__file__).resolve().parent / 'validation/portal-v0.20.0-reference.py'


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'server.py'
        path.write_text(install.patch_server(REFERENCE.read_text(encoding='utf-8')), encoding='utf-8')
        spec = importlib.util.spec_from_file_location('playjs_test_portal', path)
        cls.portal = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.portal)
        cls.portal.PLAYJS_ROOT = install.HERE / 'assets'

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def rom(self, **fields):
        return self.portal.normalize_romm_rom(dict(id=42, platform_slug='ps2',fs_name='Test Game.iso',**fields))

    def test_ps2_uses_romm_content(self):
        row = self.rom()
        self.assertTrue(row['playable']); self.assertEqual(row['engine'],'playjs')
        self.assertEqual(row['player_url'],'/games/ps2/42')
        self.assertEqual(row['content_url'],'/api/games/rom/42/content/Test%20Game.iso')
        self.assertEqual(row['native_emulator'],'pcsx2'); self.assertFalse(row['bios_required'])

    def test_folders_archives_and_multifile_rejected(self):
        for fields in ({'fs_is_folder':True}, {'files':[{},{}]}, {'is_multi_file':True}):
            self.assertFalse(self.rom(**fields)['playable'])
        for filename in ('game.zip','game.7z','game.cue','game.m3u','game.ISO','game.chd','homebrew.elf'):
            row=self.portal.normalize_romm_rom({'id':42,'platform_slug':'ps2','fs_name':filename})
            self.assertEqual(row['playable'],Path(filename).suffix.lower() in self.portal.PLAYJS_EXTENSIONS)

    def test_missing_runtime_not_advertised(self):
        with patch.object(self.portal,'PLAYJS_ROOT',Path(self.temp.name)/'missing'):
            self.assertFalse(self.rom()['playable'])
            self.assertFalse(self.portal.normalize_romm_platform({'id':1,'slug':'ps2'})['playable'])

    def test_existing_emulators_unchanged(self):
        for slug in ('snes','psx','psp','wii','ngc','ps3'):
            row={'id':1,'platform_slug':slug,'fs_name':'game.iso'}
            self.assertEqual(self.portal.normalize_romm_rom(row),self.portal._playjs_original_rom(row))

    def test_library_and_platform_visibility(self):
        with patch.object(self.portal,'romm_json',return_value={'items':[{'id':42,'platform_slug':'ps2','fs_name':'test.iso'}],'total':1}):
            self.assertEqual(len(self.portal.romm_library()['items']),1)
        self.assertTrue(self.portal.normalize_romm_platform({'id':1,'slug':'ps2'})['playable'])

    def test_patch_idempotence_and_guard(self):
        source=REFERENCE.read_text(encoding='utf-8'); result=install.patch_server(source)
        self.assertEqual(install.patch_server(result),result)
        self.assertIn("location.replace(d.player_url)",result)
        with self.assertRaises(ValueError): install.patch_server(source.replace("VERSION = '0.20.0'","VERSION = '0.19.76'",1))

    def test_compose_mount_scoped(self):
        source='services:\n  other:\n    volumes:\n      - /other:/other\n  pcga-status:\n    volumes:\n      - /status:/app/server.py:ro\n  final:\n    image: test\n'
        path=Path('/opt/pc-game-archive/status/playjs-0.21.0'); result=install.patch_compose(source,path)
        self.assertEqual(result.count('/app/playjs:ro'),1)
        self.assertEqual(install.patch_compose(result,path),result)
        self.assertLess(result.index('  pcga-status:'),result.index('/app/playjs:ro'))
        self.assertLess(result.index('/app/playjs:ro'),result.index('  final:'))

    def test_release_version_consistent(self):
        self.assertEqual(install.VERSION,'0.21.0')
        self.assertEqual(self.portal.VERSION,'0.21.0')
        self.assertIn("PORTAL_BUILD_VERSION='0.21.0'",self.portal.INDEX_HTML)
        self.assertIn('id="cc-system-version">0.21.0<',self.portal.INDEX_HTML)

    def test_live_legacy_control_center_label(self):
        source=REFERENCE.read_text(encoding='utf-8').replace('id="cc-system-version">0.20.0<','id="cc-system-version">0.19.30<')
        result=install.patch_server(source)
        self.assertIn('id="cc-system-version">0.21.0<',result)
        self.assertIn("VERSION = '0.21.0'",result)
        self.assertEqual(install.patch_server(result),result)
        with self.assertRaises(ValueError):
            install.patch_server(source.replace("VERSION = '0.20.0'","VERSION = '0.19.76'",1))
        with self.assertRaisesRegex(ValueError,'version display'):
            install.patch_server(source.replace('id="cc-system-version">0.19.30<','id="cc-system-version">0.18.0<'))

    def test_assets_allowlist(self):
        class Handler:
            def send_bytes(self,*args): self.status=args[0]
            def send_local_file(self,*args,**kwargs): self.file=args[0]; self.head=kwargs['head_only']
        handler=Handler()
        for suffix in ('../server.py','%2e%2e/server.py','Play.js/extra','/Play.js'):
            self.assertTrue(self.portal.serve_playjs(handler,'/api/games/playjs/'+suffix))
            self.assertEqual(handler.status,404)
        self.portal.serve_playjs(handler,'/api/games/playjs/Play.wasm',True)
        self.assertEqual(handler.file.name,'Play.wasm');self.assertTrue(handler.head)

    def test_real_http_routes_and_range_proxy(self):
        class RomMHandler(self.portal.BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                if self.headers.get('Authorization') != 'Bearer server-only-token':
                    self.send_error(401); return
                self.send_response(206); self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Range','bytes 3-6/10');self.send_header('Content-Length','4')
                self.send_header('Accept-Ranges','bytes');self.end_headers();self.wfile.write(b'defg')
        upstream=ThreadingHTTPServer(('127.0.0.1',0),RomMHandler)
        server=ThreadingHTTPServer(('127.0.0.1',0),self.portal.Handler)
        for s in (upstream,server): threading.Thread(target=s.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            with urllib.request.urlopen(base+'/games/ps2/42') as r:
                self.assertEqual(r.headers['Cross-Origin-Opener-Policy'],'same-origin')
                self.assertEqual(r.headers['Cross-Origin-Embedder-Policy'],'require-corp')
                self.assertIn(b'outputCanvas',r.read())
            with urllib.request.urlopen(urllib.request.Request(base+'/api/games/playjs/Play.wasm',method='HEAD')) as r:
                self.assertEqual(r.headers['Content-Type'],'application/wasm');self.assertEqual(r.read(),b'')
            with patch.object(self.portal,'TOOL_HOST','127.0.0.1'),patch.object(self.portal,'ROMM_PORT',upstream.server_port),patch.object(self.portal,'romm_headers',return_value={'Authorization':'Bearer server-only-token'}):
                request=urllib.request.Request(base+'/api/games/rom/42/content/Test.iso',headers={'Range':'bytes=3-6'})
                with urllib.request.urlopen(request) as r:
                    self.assertEqual(r.status,206);self.assertEqual(r.headers['Content-Range'],'bytes 3-6/10')
                    self.assertEqual(r.read(),b'defg');self.assertNotIn('Authorization',r.headers)
        finally:
            for s in (server,upstream): s.shutdown();s.server_close()


if __name__ == '__main__': unittest.main()
