#!/usr/bin/env python3
"""Repair version reporting on an existing PCGA 0.20.0 installation."""
import argparse
import ast
import datetime
import json
import os
from pathlib import Path
import ssl
import time
import urllib.request

import upgrade_pairing as upgrade


def plan():
    portal = upgrade.STACK / 'status/server.py'
    source = portal.read_text(encoding='utf-8')
    if ast.literal_eval(upgrade.literal(source, 'VERSION')) != upgrade.VERSION:
        raise ValueError('This repair requires installed PCGA 0.20.0')
    return {portal: (upgrade.patched(source).encode(), portal.stat().st_mode & 0o777),
        upgrade.CONTROL: (upgrade.patch_control_version(upgrade.CONTROL.read_text(encoding='utf-8')).encode(), upgrade.CONTROL.stat().st_mode & 0o777)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check compatibility without changing files')
    args = parser.parse_args()
    updates = plan()
    if args.check:
        print('Version repair compatible: UI, portal and patch installer will report 0.20.0. No files changed.')
        return
    if os.geteuid() != 0:
        raise RuntimeError('Run sudo python3 repair_versions.py')
    if all(path.read_bytes() == payload for path, (payload, _) in updates.items()):
        print('UI, portal and patch installer already use 0.20.0.')
        return
    import upgrade_catalog as common
    common.STACK = upgrade.STACK
    compose = common.compose()
    if (upgrade.STACK / 'compose.soulbeet.yml').is_file():
        compose += ['-f', str(upgrade.STACK / 'compose.soulbeet.yml')]
    common.run(compose + ['config', '--quiet'])
    def restart():
        common.run(['systemctl', 'restart', 'pcga-control.service'])
        common.run(compose + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status'], timeout=90)
    def validate():
        context = ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
        for attempt in range(30):
            try:
                for endpoint in ('/api/status', '/api/control/health'):
                    with urllib.request.urlopen('https://127.0.0.1:8443' + endpoint, context=context, timeout=5) as response:
                        if json.load(response).get('version') != upgrade.VERSION:
                            raise ValueError('Version mismatch at ' + endpoint)
                return
            except Exception:
                if attempt == 29: raise
                time.sleep(1)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = Path('/var/backups/pc-game-archive') / ('version-repair-0.20.0-' + stamp)
    upgrade.transaction(updates, [], backup, lambda: None, restart, validate, lambda: None, restart)
    print('Verified UI, portal and patch installer: 0.20.0. Backup:', backup)


if __name__ == '__main__':
    main()
