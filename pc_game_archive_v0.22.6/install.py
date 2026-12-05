#!/usr/bin/env python3
"""Upgrade 0.22.5 to 0.22.6 without restarting active NAS transfers or encoders."""
import argparse
import ast
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
import time
import urllib.request
import patch

HERE=Path(__file__).resolve().parent
VERSION='0.22.6'

def run(cmd,timeout=120):
    result=subprocess.run(cmd,text=True,capture_output=True,timeout=timeout)
    if result.returncode:raise RuntimeError(' '.join(map(str,cmd[:4]))+': '+(result.stderr or result.stdout)[-1200:])
    return result

def atomic(path,data,mode,owner):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:out.write(data);out.flush();os.fsync(out.fileno())
        os.chmod(tmp,mode);os.chown(tmp,*owner);os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--check',action='store_true');ap.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=ap.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve()
    targets={stack/'status/server.py':patch.portal,Path('/usr/local/sbin/pcga-control'):patch.control,Path('/usr/local/sbin/pcga-nas-storage'):patch.nas,Path('/usr/local/sbin/pcga-low-loss-tier'):patch.tier}
    updates={path:fn(path.read_text(encoding='utf-8')).encode() for path,fn in targets.items()}
    updates[Path('/usr/local/lib/pcga/storage_activity.py')]=(HERE/'components/storage_activity.py').read_bytes()
    updates[Path('/usr/local/sbin/pcga-storage-activity')]=(HERE/'components/pcga-storage-activity').read_bytes()
    compose=['docker','compose']+[v for name in ('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml','compose.arm.yml','compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml','compose.game-lan.yml','compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml') if (stack/name).is_file() for v in ('-f',str(stack/name))]
    run(compose+['config','--quiet'])
    print('Plan: add live NAS/original backup and offload notifications. Existing NAS, compression, archive and retention jobs keep running. Existing safety checks and preferences are preserved.',flush=True)
    if args.check:return
    if os.geteuid()!=0:raise SystemExit('Run using sudo on the appliance')
    def pids():
        result={}
        for unit in ('pcga-compression.service','pcga-archive-import.service','pcga-compression-retention.service','pcga-nas-manual-sync.service','pcga-nas-manual-offload.service','pcga-nas-manual-archive.service','pcga-nas-sync.service'):
            value=subprocess.run(['systemctl','show',unit,'--property=MainPID','--value'],text=True,capture_output=True,timeout=10).stdout.strip()
            result[unit]=value if value.isdigit() else '0'
        return result
    with open('/run/pcga-storage-activity-upgrade.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=pids()
        backup=Path('/var/backups/pc-game-archive')/('v0.22.6-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
        originals={}
        for index,path in enumerate(updates):
            if path.is_symlink():raise ValueError('Refusing symlinked target '+str(path))
            if path in targets and targets[path](path.read_text(encoding='utf-8')).encode()!=updates[path]:raise ValueError('Code changed during preflight: '+str(path))
            old=(path.read_bytes(),path.stat().st_mode&0o777,(path.stat().st_uid,path.stat().st_gid)) if path.exists() else None
            originals[path]=old
            if old:(backup/str(index)).write_bytes(old[0])
        (backup/'manifest.json').write_text(json.dumps([{'path':str(p),'backup':str(i) if originals[p] else None} for i,p in enumerate(updates)],indent=2))
        restart=compose+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
        try:
            # Install the shared module before any entry point can import it.
            order=sorted(updates,key=lambda p:0 if p.name=='storage_activity.py' else 1)
            for path in order:
                old=originals[path];atomic(path,updates[path],old[1] if old else (0o644 if path.suffix=='.py' else 0o755),old[2] if old else (0,0))
            run(['/usr/local/sbin/pcga-storage-activity'])
            run(['systemctl','restart','pcga-control.service']);run(restart)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')))
            for attempt in range(30):
                try:
                    origin='https://127.0.0.1:8443'
                    with opener.open(origin+'/api/status',timeout=10) as response:
                        if json.load(response).get('version')!=VERSION:raise ValueError('Portal version not active')
                    request=urllib.request.Request(origin+'/api/control/action',data=b'{"action":"storage-activity"}',headers={'Content-Type':'application/json','Origin':origin})
                    with opener.open(request,timeout=15) as response:
                        if json.load(response).get('version')!=VERSION:raise ValueError('Storage activity API not active')
                    break
                except Exception:
                    if attempt==29:raise
                    time.sleep(2)
            after=pids()
            # A transfer may finish naturally; a nonzero replacement PID is unexpected.
            changed={k:(before[k],after[k]) for k in before if before[k]!='0' and after[k] not in {before[k],'0'}}
            if changed:raise RuntimeError('Protected workers changed unexpectedly: '+json.dumps(changed))
        except BaseException:
            for path,old in originals.items():
                if old:atomic(path,*old)
                else:path.unlink(missing_ok=True)
            run(['systemctl','restart','pcga-control.service']);run(restart)
            print('Previous code restored. Backup:',backup,flush=True);raise
        print('PCGA 0.22.6 verified. Protected jobs were not restarted. Backup:',backup,flush=True)

if __name__=='__main__':main()
