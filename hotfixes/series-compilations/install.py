"""Install series compilation policy on a PCGA appliance."""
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
WORKER = Path('/usr/local/sbin/pcga-manual-review')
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
            os.fchmod(handle.fileno(), 0o644 if path.name=="pcga_compilation.py" else stat.S_IMODE(metadata.st_mode))
            os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def compose(*arguments):
    files = [flag for name in COMPOSE if (STACK / name).is_file() for flag in ('-f', str(STACK / name))]
    subprocess.run(['docker', 'compose', *files, *arguments], cwd=STACK, check=True, timeout=120)




def restart():
    subprocess.run(['systemctl', 'restart', 'pcga-manual-review.service'], check=True, timeout=45)
    compose('up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    changes = {}
    module=WORKER.with_name('pcga_compilation.py')
    for path,transform in ((module.with_name('smart_split.py'),lambda _: (HERE/'smart_split.py').read_text('utf8')),
                           (module.with_name('reference_boundaries.py'),lambda _: (HERE/'reference_boundaries.py').read_text('utf8')),
                           (module.with_name('scene_boundaries.py'),lambda _: (HERE/'scene_boundaries.py').read_text('utf8')),
                           (module.with_name('dialogue_worker.py'),lambda _: (HERE/'dialogue_worker.py').read_text('utf8')),
                           (module.with_name('dialogue_boundaries.py'),lambda _: (HERE/'dialogue_boundaries.py').read_text('utf8')),
                           (module.with_name('episode_title_aliases.json'),lambda _: (HERE/'episode_title_aliases.json').read_text('utf8')),
                           (module.with_name('title_cards.py'),lambda _: (HERE/'title_cards.py').read_text('utf8')),
                           (module.with_name('sequence_boundaries.py'),lambda _: (HERE/'sequence_boundaries.py').read_text('utf8')),
                           (module,lambda _: (HERE/module.name).read_text('utf8')),
                           (WORKER,patch.service),(WORKER.with_name('pcga-classify'),patch.classifier),
                           (WORKER.with_name('pcga_discdb_publish.py'),patch.publisher),
                           (PORTAL,patch.portal)):
        old=path.read_bytes() if path.exists() else None
        new=transform((old or b'').decode('utf8')).encode('utf8')
        if path.suffix=='.json':
            json.loads(new)
        else:
            compile(new,str(path),'exec')
        if new!=old:
            changes[path]=old,new,path.stat() if old is not None else (HERE/module.name).stat()
    print('Validated. Files to update:', len(changes))
    if not args.apply or not changes:
        return
    backup = Path('/var/backups/pc-game-archive/series-compilations') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(mode=0o700, parents=True)
    print('Original files saved in', backup)
    for path, (old, _, _) in changes.items():
        if old is not None: (backup / path.name).write_bytes(old)
    try:
        for path, (_, new, metadata) in changes.items():
            atomic_write(path, new, metadata)
        restart()
    except Exception:
        for path, (old, _, metadata) in changes.items():
            if old is not None: atomic_write(path, old, metadata)
        restart()
        raise


if __name__ == '__main__':
    main()
