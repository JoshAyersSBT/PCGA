#!/usr/bin/env python3
"""Build a self-contained setup preview from locked sources; never deploy it."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile


def main():
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=root/'artifacts');args=parser.parse_args()
    manifest=json.loads((root/'installer/manifest.json').read_text())
    names=list(manifest['files'])
    for name,expected in manifest['files'].items():
        path=root/name
        if path.is_symlink() or not path.resolve().is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('Unverified source: '+name)
    names+=['installer/manifest.json','installer/README.md',
            *[p.relative_to(root).as_posix() for p in (root/'docs').glob('*.md')],
            'qa/setup-0.1-preview-local-validation.json']
    args.output.mkdir(parents=True,exist_ok=True)
    archive=args.output/'pcga-setup-0.1-preview.tar.gz'
    with tarfile.open(archive,'w:gz') as bundle:
        for name in sorted(set(names)):
            path=root/name
            info=bundle.gettarinfo(str(path),'pcga-setup-0.1-preview/'+name)
            info.uid=info.gid=0;info.uname=info.gname='root';info.mode=0o755 if name=='install.sh' else 0o644
            with path.open('rb') as stream:bundle.addfile(info,stream)
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name+'.sha256').write_text(digest+'  '+archive.name+'\n',newline='\n')
    print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,'sha256':digest,'target':manifest['target'],'preview':True},indent=2))


if __name__=='__main__':main()
