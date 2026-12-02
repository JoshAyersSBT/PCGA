import ast
import datetime as dt
import io
import json
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import Mock, patch
import urllib.request
from urllib.parse import parse_qs, quote, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install


def module():
    mod = types.ModuleType('states')
    mod.__dict__.update(dt=dt, re=re, json=json, urllib=urllib, quote=quote,
                        parse_qs=parse_qs, urlparse=urlparse, TOOL_HOST='romm', ROMM_PORT=8080)
    exec((ROOT/'components/romm-states.py').read_text(encoding='utf-8'), mod.__dict__)
    mod.romm_rom = Mock(return_value={'id': 42, 'engine': 'emulatorjs', 'playable': True, 'cores': ['fceumm', 'nestopia']})
    mod.romm_headers = Mock(return_value={'Authorization': 'Bearer test-only-token'})
    mod.romm_json = Mock()
    return mod


def raw(**kwargs):
    return dict(id=7, rom_id=42, file_name='progress.state', file_size_bytes=4,
                emulator='fceumm', updated_at='2026-12-02T12:00:00Z') | kwargs


class States(unittest.TestCase):
    def setUp(self):
        self.m = module()
        self.rom = self.m.romm_rom(42)

    def test_exact_core_and_fixed_routes(self):
        state = self.m.normalize_romm_state(raw(download_path='https://attacker.invalid/secret'), self.rom)
        self.assertTrue(state['can_resume'])
        self.assertEqual(state['core'], 'fceumm')
        self.assertEqual(state['content_url'], '/api/games/rom/42/states/7/content?core=fceumm')
        self.assertNotIn('download_path', state)

    def test_unidentified_or_native_cores_not_guessed(self):
        for core in [None, '', 'EmulatorJS', 'Project64', 'FCEUmm', 'mgba']:
            with self.subTest(core=core):
                s = self.m.normalize_romm_state(raw(emulator=core), self.rom)
                self.assertFalse(s['can_resume'])
                self.assertIsNone(s['resume_url'])

    def test_empty_large_or_missing_files_disabled(self):
        for values in [{'file_size_bytes': 0}, {'file_size_bytes': -2}, {'file_size_bytes': 134217729}, {'missing_from_fs': True}]:
            with self.subTest(values=values):
                self.assertFalse(self.m.normalize_romm_state(raw(**values), self.rom)['can_resume'])

    def test_ps2_and_unplayable_games_do_not_offer_resume(self):
        for values in [{'engine': 'playjs', 'cores': ['fceumm']}, {'playable': False}]:
            self.assertFalse(self.m.normalize_romm_state(raw(), self.rom | values)['can_resume'])

    def test_wrong_rom_and_invalid_ids_are_filtered(self):
        for values in [{'rom_id': 43}, {'id': 0}, {'id': 'oops'}, {'file_size_bytes': 'oops'}]:
            self.assertIsNone(self.m.normalize_romm_state(raw(**values), self.rom))

    def test_utc_order_and_legacy_naive_dates(self):
        self.m.romm_json.return_value = [raw(id=1, updated_at='2026-12-02T13:00:00+01:00'), raw(id=2, updated_at='2026-12-02T12:30:00'), raw(id=3, updated_at='2026-12-02T12:15:00Z'), raw(id=4, rom_id=100)]
        result = self.m.romm_saved_states(42)
        self.assertEqual([x['id'] for x in result['items']], [2, 3, 1])
        self.assertTrue(result['read_only'])
        self.m.romm_json.assert_called_once_with('/api/states?rom_id=42')

    def test_wrong_core_and_wrong_game_rejected_on_download(self):
        for record, core in [(raw(), 'nestopia'), (raw(), ''), (raw(rom_id=43), 'fceumm'), (raw(missing_from_fs=True), 'fceumm')]:
            self.m.romm_json.return_value = record
            with self.assertRaises(self.m.RommStateError):self.m.romm_saved_state(42, 7, core)

    def test_valid_download_rechecks_metadata(self):
        self.m.romm_json.return_value = raw()
        self.assertEqual(self.m.romm_saved_state(42, 7, 'fceumm')['id'], 7)
        self.m.romm_json.assert_called_once_with('/api/states/7')

    def response(self, data, length=None, kind='application/octet-stream'):
        from email.message import Message
        class Response(io.BytesIO):
            status = 200
        result = Response(data)
        result.headers = Message();result.headers['Content-Type'] = kind
        if length is not None:result.headers['Content-Length'] = str(length)
        return result

    def read(self, data, length=None, kind='application/octet-stream', size=4):
        response = self.response(data, length, kind)
        opener = Mock();opener.open.return_value = response
        with patch.object(urllib.request, 'build_opener', return_value=opener):
            result = self.m.romm_state_bytes({'id': 7, 'size_bytes': size})
        self.assertEqual(opener.open.call_args.args[0].full_url, 'http://romm:8080/api/states/7/content')
        return result

    def test_bounded_file_read_with_and_without_length(self):
        self.assertEqual(self.read(b'abcd', 4), b'abcd')
        self.assertEqual(self.read(b'abcd'), b'abcd')

    def test_truncation_html_json_and_false_lengths_fail(self):
        for data, length, kind in [(b'abc', 4, 'application/octet-stream'), (b'abcd', 9, 'application/octet-stream'), (b'abcd', 134217729, 'application/octet-stream'), (b'abcd', 4, 'text/html'), (b'abcd', 4, 'application/json'), (b'', 0, 'application/octet-stream')]:
            with self.subTest(data=data, length=length, kind=kind):
                with self.assertRaises(self.m.RommStateError):self.read(data, length, kind)

    def test_actual_body_limit_enforced_even_without_length(self):
        self.m.ROMM_STATE_LIMIT = 3
        with self.assertRaises(self.m.RommStateError):self.read(b'abcd', size=2)

    def test_auth_retry_and_no_redirect_credentials(self):
        import urllib.error
        opener = Mock()
        opener.open.side_effect = [urllib.error.HTTPError('http://romm', 401, 'unauthorized', {}, io.BytesIO()), self.response(b'abcd', 4)]
        with patch.object(urllib.request, 'build_opener', return_value=opener) as build:
            self.assertEqual(self.m.romm_state_bytes({'id': 7, 'size_bytes': 4}), b'abcd')
        self.assertEqual(self.m.romm_headers.call_args_list[-1].kwargs, {'force_token': True})
        redirect = build.call_args.args[1]
        self.assertIsNone(redirect.redirect_request(None, None, 302, 'redirect', {}, 'https://attacker.invalid'))

    def test_dispatch_errors_and_read_only_contract(self):
        h=Mock(path='/api/games/rom/42/states')
        self.m.romm_json.return_value = []
        self.assertTrue(self.m.serve_romm_states(h, urlparse(h.path).path))
        self.assertEqual(h.send_bytes.call_args.args[0], 200)
        self.assertFalse(self.m.serve_romm_states(h, '/api/games/rom/42/states/not-a-number/content'))
        self.m.romm_json.side_effect = RuntimeError('/private/secret/path')
        self.m.serve_romm_states(h, urlparse(h.path).path)
        self.assertEqual(h.send_bytes.call_args.args[0], 502)
        self.assertNotIn(b'secret', h.send_bytes.call_args.args[1])


class PatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=(ROOT/'references/portal-0.22.2.py').read_text(encoding='utf-8')
        cls.updated=install.patch_portal(cls.source)

    def test_guard_and_idempotence(self):
        self.assertEqual(install.patch_portal(self.updated), self.updated)
        with self.assertRaises(ValueError):install.patch_portal(self.source.replace("VERSION = '0.22.2'", "VERSION = '0.21.6'"))

    def test_worker_and_theme_implementations_preserved(self):
        original, updated = ast.parse(self.source), ast.parse(self.updated)
        keep = lambda tree: {n.name: ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name != 'emulator_player_html'}
        current = keep(updated)
        for name, definition in keep(original).items():self.assertEqual(current[name], definition, name)
        for field in ['CONSOLE_PLAYER_THEME', 'ROMM_OAUTH_SCOPES']:
            self.assertEqual(ast.dump(install.assignment(self.source, field).value), ast.dump(install.assignment(self.updated, field).value))


if __name__ == '__main__':unittest.main()
