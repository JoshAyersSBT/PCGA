"""Install Archive.org video intake on a PCGA appliance."""
import argparse
import ast
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import patch
import json

HERE = Path(__file__).resolve().parent
STACK = Path('/opt/pc-game-archive')
WORKER = Path('/usr/local/sbin/pcga-archive-import')
PORTAL = STACK / 'status/server.py'


COMPOSE = (
    'compose.yml', 'compose.jellyfin-gpu.yml', 'compose.immich.yml', 'compose.romm.yml',
    'compose.arm.yml', 'compose.status.yml', 'compose.wolf.yml', 'compose.moonlight-web.yml',
    'compose.game-lan.yml', 'compose.nas.yml', 'compose.netbird.yml', 'compose.soulbeet.yml',
)


def atomic_write(path, content, metadata):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fchown(handle.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(handle.fileno(), stat.S_IMODE(metadata.st_mode))
            os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def compose(*arguments):
    files = [flag for name in COMPOSE if (STACK / name).is_file() for flag in ('-f', str(STACK / name))]
    subprocess.run(['docker', 'compose', *files, *arguments], cwd=STACK, check=True, timeout=120)




def restart():
    subprocess.run(['systemctl', 'restart', 'pcga-archive-import.service'], check=True, timeout=45)
    compose('up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    changes = {}
    jobs = Path('/var/lib/pc-game-archive/archive-imports/jobs')
    if any(json.loads(p.read_text()).get('state') in ('queued','running') for p in jobs.glob('*.json')):
        raise ValueError('An archive job is active. Retry after it finishes.')
    for path, transform in ((WORKER, patch.worker), (PORTAL, patch.portal)):
        old = path.read_bytes()
        new = transform(old.decode('utf8')).encode('utf8')
        compile(new, str(path), 'exec')
        if new != old:
            changes[path] = old, new, path.stat()
    print('Validated. Files to update:', len(changes))
    if not args.apply or not changes:
        return
    backup = Path('/var/backups/pc-game-archive/archive-video') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(mode=0o700, parents=True)
    print('Original files saved in', backup)
    for path, (old, _, _) in changes.items():
        (backup / path.name).write_bytes(old)
    try:
        for path, (_, new, metadata) in changes.items():
            atomic_write(path, new, metadata)
        restart()
    except Exception:
        for path, (old, _, metadata) in changes.items():
            atomic_write(path, old, metadata)
        restart()
        raise


if __name__ == '__main__':
    main()
