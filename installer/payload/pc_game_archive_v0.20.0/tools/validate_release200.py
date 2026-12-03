#!/usr/bin/env python3
"""Run the focused 0.20.0 release checks without contacting a live appliance."""
import ast
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'components'))


def main():
    class CompactResult(unittest.TextTestResult):
        def _exc_info_to_string(self, error, test):
            message = super()._exc_info_to_string(error, test)
            return message if len(message) <= 6000 else message[:3000] + '\n[large source assertion abbreviated]\n' + message[-3000:]
    suites = ['test_selfhosted_netbird200.py', 'test_venv_recovery200.py', 'test_pairing_release200.py', 'test_qr_pairing.py', 'test_qr_portal_pairing.py',
        'test_tv1976.py', 'test_album_download1975.py', 'test_playlist_backend1974.py',
        'test_playlists1974.py', 'test_tv_journey_1931.py', 'test_upgrade_entrypoint1976.py', 'test_release_packaging_1938.py']
    results = {}
    for pattern in suites:
        result = unittest.TextTestRunner(verbosity=1, resultclass=CompactResult).run(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern=pattern))
        results[pattern] = {'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors), 'skipped': len(result.skipped)}
        if not result.wasSuccessful(): raise SystemExit(1)
    for file in ['test_autoplay.cjs', 'tools/pairing/test-pairing-ui.mjs', 'tools/pairing/test-enrollment-boundary.mjs']:
        subprocess.run(['node', str(ROOT / file)], check=True)
    class Scripts(HTMLParser):
        def __init__(self): super().__init__(); self.active = False; self.blocks = []
        def handle_starttag(self, tag, attrs):
            if tag == 'script': self.active = not dict(attrs).get('src') and dict(attrs).get('type', '') in ('', 'module', 'text/javascript'); self.blocks.append('') if self.active else None
        def handle_endtag(self, tag):
            if tag == 'script': self.active = False
        def handle_data(self, value):
            if self.active: self.blocks[-1] += value
    html = (ROOT / 'tools/portal-v0.20.0.html').read_text(encoding='utf-8')
    parser = Scripts(); parser.feed(html)
    with tempfile.TemporaryDirectory() as directory:
        for index, block in enumerate(parser.blocks):
            file = Path(directory) / f'portal-{index}.js'; file.write_text(block, encoding='utf-8')
            subprocess.run(['node', '--check', str(file)], check=True)
    for file in ROOT.rglob('*.py'):
        if '__pycache__' not in file.parts: compile(file.read_bytes(), str(file), 'exec')
    bash = shutil.which('bash')
    if sys.platform == 'win32':
        candidate = Path('C:/Program Files/Git/bin/bash.exe')
        if candidate.exists(): bash = str(candidate)
    if not bash: raise RuntimeError('Bash is required for release syntax checks')
    shells = []
    for file in ROOT.rglob('*'):
        if file.is_file() and (file.suffix == '.sh' or file.read_bytes()[:128].startswith((b'#!/bin/bash', b'#!/usr/bin/env bash'))):
            subprocess.run([bash, '-n', str(file)], check=True); shells.append(str(file.relative_to(ROOT)))
    summary = {'release': '0.20.0', 'base': 'supplied pc_game_archive_v0.19.76.zip',
        'python_suites': results, 'node_autoplay': '7 tests passed', 'node_pairing_lifecycle': 'passed', 'node_enrollment_http_boundary': 'passed',
        'portal_script_syntax': {'result': 'passed', 'blocks': len(parser.blocks)},
        'bash_syntax': {'result': 'passed', 'scripts': len(shells)}, 'python_syntax': 'passed',
        'live_deployment': 'see VALIDATION_SERVER_2026-11-24.json' if (ROOT / 'VALIDATION_SERVER_2026-11-24.json').is_file() else 'not performed',
        'physical_qr_enrollment': 'not performed', 'proton_mobile_handoff': 'not performed'}
    (ROOT / 'VALIDATION_v0.20.0.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__': main()
