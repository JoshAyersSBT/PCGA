#!/usr/bin/env python3
"""Guarded PCGA 0.22.5 NAS launcher repair; never deletes library files."""
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

CONTROL = Path('/usr/local/sbin/pcga-control')
REPORT = Path('/var/lib/pc-game-archive/nas/mirror-startup-repair.json')
WORKERS = ('pcga-compression.service', 'pcga-archive-import.service',
           'pcga-compression-retention.service')


def patch(source):
    tree = ast.parse(source)
    versions = [ast.literal_eval(n.value) for n in tree.body
                if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name)
                and t.id == 'VERSION' for t in n.targets)]
    if versions != ['0.22.5']:
        raise ValueError('This hotfix requires control version 0.22.5')
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name == 'start_nas_job']
    if len(funcs) != 1:
        raise ValueError('Unsupported NAS launcher')
    lines = source.splitlines(keepends=True)
    node = funcs[0]
    block = ''.join(lines[node.lineno - 1:node.end_lineno])
    old, new = '"--property=TimeoutStartSec=0"', '"--property=TimeoutStartSec=infinity"'
    if block.count(new) == 1 and old not in block:
        return source
    if block.count(old) != 1 or new in block:
        raise ValueError('Unsupported NAS startup timeout')
    lines[node.lineno - 1:node.end_lineno] = [block.replace(old, new, 1)]
    result = ''.join(lines)
    compile(result, str(CONTROL), 'exec')
    return result


def run(args, timeout=30, check=True):
    result = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(' '.join(args[:3]) + ': ' + (result.stderr or result.stdout)[-1500:])
    return result


def worker_pids():
    return {unit: run(['systemctl', 'show', unit, '--property=MainPID', '--value']).stdout.strip()
            for unit in WORKERS}


def atomic_write(path, data, mode, uid=0, gid=0):
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, mode)
        os.chown(tmp, uid, gid)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--expected-host', required=True)
    ap.add_argument('--expected-share', required=True)
    args = ap.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run this repair using sudo.')
    report = {'ok': False, 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    original = None
    replaced = False
    try:
        cfg_path = Path('/etc/pc-game-archive/appliance.json')
        cfg_bytes = cfg_path.read_bytes()
        nas = json.loads(cfg_bytes).get('nas', {})
        if not (nas.get('enabled') and nas.get('mode') == 'mirror'
                and nas.get('protocol') == 'smb' and nas.get('host') == args.expected_host
                and nas.get('share') == args.expected_share):
            raise ValueError('NAS configuration changed; expected the connected SMB mirror target')
        original = CONTROL.read_bytes()
        candidate = patch(original.decode('utf-8')).encode('utf-8')
        report['change_needed'] = original != candidate
        report['workers_before'] = worker_pids()
        if not args.apply:
            report['ok'] = True
            print(json.dumps(report, indent=2))
            return

        # Exercise the actual transient-unit parser, without touching any media.
        proofs = {}
        for value in ('0', 'infinity'):
            unit = 'pcga-nas-timeout-proof-' + str(os.getpid()) + '-' + value
            result = run(['systemd-run', '--unit', unit, '--collect', '--wait',
                          '--property=Type=exec', '--property=TimeoutStartSec=' + value,
                          '/usr/bin/sleep', '0.2'], check=False)
            proofs[value] = {'exit_code': result.returncode,
                             'detail': (result.stderr + result.stdout)[-1500:]}
        report['timeout_proof'] = proofs
        if proofs['0']['exit_code'] == 0 or proofs['infinity']['exit_code'] != 0:
            raise RuntimeError('Timeout diagnosis was not reproduced; no code changed')

        if original != candidate:
            backup_dir = Path('/var/backups/pc-game-archive/nas-mirror-startup')
            backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            digest = hashlib.sha256(original).hexdigest()
            backup = backup_dir / ('pcga-control-' + digest + '.py')
            if not backup.exists():
                atomic_write(backup, original, 0o600)
            report['backup'] = str(backup)
            stat = CONTROL.stat()
            if CONTROL.read_bytes() != original or cfg_path.read_bytes() != cfg_bytes:
                raise RuntimeError('Control code or NAS settings changed during preflight')
            atomic_write(CONTROL, candidate, stat.st_mode & 0o777, stat.st_uid, stat.st_gid)
            replaced = True
            run(['systemctl', 'restart', 'pcga-control.service'])
        run(['systemctl', 'is-active', '--quiet', 'pcga-control.service'])
        report['workers_after'] = worker_pids()
        if report['workers_before'] != report['workers_after']:
            raise RuntimeError('A protected worker PID changed; inspect worker health')
        if cfg_path.read_bytes() != cfg_bytes:
            raise RuntimeError('NAS configuration changed during repair')
        report['control_sha256'] = hashlib.sha256(CONTROL.read_bytes()).hexdigest()
        report['ok'] = True
        report['detail'] = 'NAS launcher repaired; use the normal nas-sync action to start the mirror.'
    except Exception as exc:
        report['error'] = str(exc)
        if replaced:
            atomic_write(CONTROL, original, stat.st_mode & 0o777, stat.st_uid, stat.st_gid)
            rollback = run(['systemctl', 'restart', 'pcga-control.service'], check=False)
            report['rolled_back'] = rollback.returncode == 0
    finally:
        if args.apply:
            REPORT.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(REPORT, (json.dumps(report, indent=2) + '\n').encode(), 0o644)
    print(json.dumps(report, indent=2))
    if not report['ok']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
