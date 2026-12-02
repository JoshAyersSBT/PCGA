#!/usr/bin/env python3
"""Generate the current import-panel browser fixture from its guarded installer."""
import argparse
import ast
from pathlib import Path
import runpy


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, default=root/'pc_game_archive_v0.22.4')
    args = parser.parse_args()
    package = args.package.resolve()
    installer = runpy.run_path(str(package/'install.py'))
    source = installer['patch_portal']((package/'references/portal-0.22.3.py').read_text(encoding='utf-8'))
    node = installer['assignment'](source, 'INDEX_HTML')
    output = package/'validation'
    output.mkdir(exist_ok=True)
    (output/'portal.html').write_text(ast.literal_eval(node.value), encoding='utf-8', newline='\n')
    print('Prepared', output/'portal.html')


if __name__ == '__main__':
    main()
