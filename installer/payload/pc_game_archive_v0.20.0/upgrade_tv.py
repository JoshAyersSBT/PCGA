#!/usr/bin/env python3
"""Apply a narrowly guarded TV patch without replacing the surrounding portal."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
MARKER = '# PCGA TV episode patch 0.19.76'


def patched(source):
    if MARKER in source:
        return source
    version = re.search(r'^VERSION\s*=\s*[\'"]([^\'"]+)', source, re.M)
    if not version or version[1] not in {'0.19.72', '0.19.73', '0.19.74', '0.19.75'}:
        raise ValueError('Requires v0.19.72–v0.19.75; no files changed')
    rules = json.loads((HERE / 'patch_rules.json').read_text(encoding='utf-8'))
    for rule in rules:
        if source.count(rule['before']) != 1:
            raise ValueError('Unsupported or modified TV code: ' + rule['name'] + '; no files changed')
        source = source.replace(rule['before'], rule['after'], 1)
    source = re.sub(r'^(VERSION\s*=\s*)[\'"][^\'"]+[\'"]', r'\g<1>"0.19.76"', source, count=1, flags=re.M)
    source, count = re.subn(r"const PORTAL_BUILD_VERSION='0\.19\.7[2-5]'", "const PORTAL_BUILD_VERSION='0.19.76'", source, count=1)
    if count != 1:
        raise ValueError('Unsupported portal build version; no files changed')
    source += '\n' + MARKER + '\n'
    compile(source, 'server.py', 'exec')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('/opt/pc-game-archive/status/server.py'))
    parser.add_argument('--output', type=Path, help='Write a candidate file without changing the installed portal')
    parser.add_argument('--check', action='store_true', help='Validate compatibility without writing')
    args = parser.parse_args()
    before = args.source.read_bytes()
    result = patched(before.decode('utf-8')).encode('utf-8')
    if args.check:
        print('TV patch compatibility check passed. No files changed.')
        return
    if args.output:
        args.output.write_bytes(result)
        print('Candidate written:', args.output)
        return
    if result == before:
        print('TV patch is already installed.')
        return
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        raise RuntimeError('Install on the server using sudo, or use --output to create a candidate')
    import upgrade_catalog as common
    common.VERSION = '0.19.76'
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('tv-v0.19.76-' + stamp)
    backup.mkdir(parents=True, mode=0o700)
    shutil.copy2(args.source, backup / 'server.py')
    mode = args.source.stat().st_mode & 0o777
    compose = common.compose()
    if (common.STACK / 'compose.soulbeet.yml').is_file():
        compose += ['-f', str(common.STACK / 'compose.soulbeet.yml')]
    restart = compose + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status']
    try:
        common.atomic_write(args.source, result, mode)
        common.run(restart, timeout=90)
        common.validate_portal()
    except BaseException:
        common.atomic_write(args.source, before, mode)
        common.run(restart, check=False, timeout=90)
        raise
    print('TV patch installed. Backup:', backup)


if __name__ == '__main__':
    main()
