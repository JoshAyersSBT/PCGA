"""Add Wii WAD routing to the PCGA 0.22.4 archive worker."""
import argparse
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile


WORKER = Path('/usr/local/sbin/pcga-archive-import')
SERVICE = 'pcga-archive-import.service'
MARKER = '# PCGA Wii WAD routing'

WAD_RULES = '''# PCGA Wii WAD routing
def wii_wad_signature(head, size):
    # Installable Wii WAD sections start on 64-byte boundaries. Other games
    # also use .wad, so the suffix alone cannot identify the platform.
    if len(head) >= 32 and head[:8] == bytes.fromhex('0000002049730000'):
        cert, crl, ticket, tmd, content, footer = struct.unpack_from('>6I', head, 8)
        if ticket and tmd and content:
            offset = 64
            for length in (cert, crl, ticket, tmd, content, footer):
                if length and offset + length > size:
                    break
                offset += (length + 63) & ~63
            else:
                return 'wii', 'Installable Wii WAD header and section bounds verified'
    return '', 'Wii WAD header is missing or its sections are incomplete'


def previously_rejected_wii_wad(unit):
    return (unit.get('state') == 'review' and unit.get('reviewed')
            and unit.get('category') == 'rom' and unit.get('platform') == 'wii'
            and Path(unit['path']).suffix.lower() == '.wad'
            and unit.get('error') == 'This unit contains non-ROM files; retain the mixed set for review or preserve as software/support')


'''


def patch_worker(source):
    if MARKER in source:
        return source
    edits = (
        ('CLASSIFIER_REVISION = 1', 'CLASSIFIER_REVISION = 2'),
        ("'wii': ({'.iso', '.wbfs', '.rvz'},", "'wii': ({'.iso', '.wbfs', '.rvz', '.wad'},"),
        ('def rom_signature(path):', WAD_RULES + 'def rom_signature(path):'),
        ("    if head.startswith(b'NES", "    if path.suffix.lower() == '.wad':\n"
         "        return wii_wad_signature(head, size)\n    if head.startswith(b'NES"),
        ('    if detected:\n        if detected not in candidates:',
         "    if suffix == '.wad' and not detected:\n        return 'review', '', evidence\n"
         '    if detected:\n        if detected not in candidates:'),
        ("    for slug in ('psx','ps2','saturn'", "    module.ROM_PLATFORMS['wii']['exts'].update(ROM_RULES['wii'][0])\n"
         "    for slug in ('psx','ps2','saturn'"),
        ('            detected,_=rom_signature(path)\n            if detected and detected!=platform:',
         "            detected,reason=rom_signature(path)\n"
         "            if path.suffix.lower() == '.wad' and not detected:\n"
         "                raise ValueError(reason)\n            if detected and detected!=platform:"),
        ("        if unit['state'] != 'review' or unit.get('reviewed')",
         "        if previously_rejected_wii_wad(unit):\n"
         "            update_row(identifier, 'units', unit['id'], state='ready', error='', classifier_revision=CLASSIFIER_REVISION)\n"
         "            continue\n        if unit['state'] != 'review' or unit.get('reviewed')"),
    )
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError('Unexpected archive worker source near ' + before[:65])
        source = source.replace(before, after)
    compile(source, str(WORKER), 'exec')
    return source


def requeue_wad_jobs(worker):
    def eligible(job):
        if job.get('state') != 'review' or not job.get('approved') or job.get('cancel_requested'):
            return False
        return any(worker['previously_rejected_wii_wad'](u) or
                   (u.get('state') == 'review' and not u.get('reviewed') and not u.get('error')
                    and Path(u['path']).suffix.lower() == '.wad'
                    and u.get('classifier_revision') != worker['CLASSIFIER_REVISION'])
                   for u in job.get('units', []))

    queued = []
    for path in (worker['STATE'] / 'jobs').glob('*.json'):
        if eligible(worker['read'](path)):
            with worker['edit'](path.stem) as job:
                if eligible(job):
                    job.update(state='queued', phase='routing')
                    queued.append(path.stem)
    return queued


def replace_worker(content, metadata):
    with tempfile.NamedTemporaryFile(dir=WORKER.parent, delete=False) as temp:
        pending = Path(temp.name)
        try:
            temp.write(content)
            temp.flush()
            os.fchown(temp.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(temp.fileno(), stat.S_IMODE(metadata.st_mode))
            os.fsync(temp.fileno())
            os.replace(pending, WORKER)
        finally:
            pending.unlink(missing_ok=True)


def service(command):
    subprocess.run(['systemctl', command, SERVICE], check=True, timeout=45)


def install(check):
    metadata = WORKER.lstat()
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError('Expected a regular archive worker file')
    original = WORKER.read_bytes()
    patched = patch_worker(original.decode()).encode()
    worker = {'__name__': 'archive_worker'}
    exec(compile(patched, str(WORKER), 'exec'), worker)
    if '.wad' not in worker['intake_module']().ROM_PLATFORMS['wii']['exts']:
        raise RuntimeError('Installed Wii publisher does not accept WAD files')
    if check:
        print('Wii WAD routing preflight passed.')
        return
    if patched != original:
        if any(worker['read'](p).get('state') in ('queued', 'running')
               for p in (worker['STATE'] / 'summaries').glob('*.json')):
            raise RuntimeError('An archive import is active. Retry when it reaches review or completes.')
        backup = Path('/var/backups/pc-game-archive') / datetime.now(timezone.utc).strftime('wii-wad-%Y%m%dT%H%M%S%fZ')
        backup.mkdir(mode=0o700, parents=True)
        shutil.copy2(WORKER, backup / WORKER.name)
        if WORKER.read_bytes() != original:
            raise RuntimeError('Archive worker changed during preflight')
        replace_worker(patched, metadata)
        try:
            service('restart')
            service('is-active')
        except BaseException:
            replace_worker(original, metadata)
            service('restart')
            raise
        print('Worker backup:', backup)
    service('is-active')
    queued = requeue_wad_jobs(worker)
    print('Wii WAD routing active. Review jobs queued:', ', '.join(queued) or 'none')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    with open('/run/pcga-archive-upgrade.lock', 'a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        install(args.check)
