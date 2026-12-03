#!/usr/bin/env python3
"""Lock the source files consumed by the guided installer; no host setup is run."""
import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    files = [root/'install.sh', root/'pc_game_archive_v0.19.13/pc_game_archive_setup_v0.17.53-base.sh',
             *list((root/'installer').glob('*.py')), *list((root/'installer/web').glob('*'))]
    directories = [root/'installer/payload', *root.glob('pc_game_archive_v0.21.*'), *root.glob('pc_game_archive_v0.22.*')]
    for directory in directories:
        if directory == root/'installer/payload':
            files.extend(p for p in directory.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
        else:
            manifest = json.loads((directory/'manifest.json').read_text())
            files += [directory/name for name in manifest['files']]
            files += [directory/'manifest.json']
            if (directory/'MANIFEST.sha256').exists():
                files.append(directory/'MANIFEST.sha256')
    hashes = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}
    path = root/'installer/manifest.json'
    path.write_text(json.dumps({'installer':'0.1-preview', 'target':'0.22.4', 'files':hashes}, indent=2)+'\n', encoding='utf-8', newline='\n')
    print('Locked', len(hashes), 'installer source files.')


if __name__ == '__main__':
    main()
