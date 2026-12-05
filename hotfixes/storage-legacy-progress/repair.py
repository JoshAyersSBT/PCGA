#!/usr/bin/env python3
"""Refresh observed pre-update jobs without duplicating them or claiming a stall."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

TARGET=Path('/usr/local/lib/pcga/storage_activity.py')

def patch(source):
    old="any(j.get('pid') == pid and j.get('identity') == identity(pid) for j in existing)"
    new="any(not j.get('legacy') and j.get('pid') == pid and j.get('identity') == identity(pid) for j in existing)"
    if new in source and 'if prior is None:existing.append(data)' in source:return source
    for before,after in [(old,new),('        existing.append(data)','        if prior is None:existing.append(data)')]:
        if source.count(before)!=1:raise ValueError('Unsupported storage observer')
        source=source.replace(before,after,1)
    compile(source,str(TARGET),'exec');return source

def atomic(path,data,mode):
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:out.write(data);out.flush();os.fsync(out.fileno())
        os.chmod(tmp,mode);os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    if os.geteuid()!=0:raise SystemExit('Run using sudo')
    if TARGET.is_symlink():raise ValueError('Symlink refused')
    old=TARGET.read_bytes();new=patch(old.decode()).encode();mode=TARGET.stat().st_mode&0o777
    backup=Path('/var/backups/pc-game-archive/storage-legacy-progress');backup.mkdir(parents=True,exist_ok=True,mode=0o700)
    if old!=new:
        atomic(backup/(hashlib.sha256(old).hexdigest()+'.py'),old,0o600)
        atomic(TARGET,new,mode)
    try:
        result=subprocess.run(['/usr/local/sbin/pcga-storage-activity'],capture_output=True,text=True,check=True,timeout=15)
        data=json.loads(result.stdout)
        assert len({j['id'] for j in data['jobs']})==len(data['jobs'])
        assert not any(j.get('legacy') and j.get('state')=='running' and j.get('stalled') for j in data['jobs'])
    except BaseException:
        if old!=new:atomic(TARGET,old,mode)
        raise
    print('Pre-update job status corrected. No services or transfers were restarted.')

if __name__=='__main__':main()
