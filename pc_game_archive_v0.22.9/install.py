#!/usr/bin/env python3
"""0.22.8 -> 0.22.9: horizontal shared progress notifications; workers stay running."""
import argparse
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
VERSION='0.22.9'

def run(args,timeout=120):
    result=subprocess.run(args,text=True,capture_output=True,timeout=timeout)
    if result.returncode:raise RuntimeError(' '.join(args[:4])+': '+(result.stderr or result.stdout)[-1200:])
    return result

def atomic(path,data,mode,owner):
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.chmod(tmp,mode);os.chown(tmp,*owner);os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--check',action='store_true');ap.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=ap.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve();targets={stack/'status/server.py':patch.portal,Path('/usr/local/sbin/pcga-control'):patch.control}
    updates={path:fn(path.read_text(encoding='utf-8')).encode() for path,fn in targets.items()}
    compose=['docker','compose']+[v for name in ('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml','compose.arm.yml','compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml','compose.game-lan.yml','compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml') if (stack/name).is_file() for v in ('-f',str(stack/name))]
    run(compose+['config','--quiet'])
    print('Plan: share short horizontal disc/compression/NAS notifications without internal scrolling; replace only portal and control version. Encoding, NAS, archive and retention processes, preferences and queues are preserved.',flush=True)
    if args.check:return
    if os.geteuid()!=0:raise SystemExit('Run using sudo on the appliance')
    def pids():
        result={}
        for unit in ('pcga-compression.service','pcga-archive-import.service','pcga-compression-retention.service','pcga-nas-manual-sync.service','pcga-nas-manual-offload.service','pcga-nas-manual-archive.service','pcga-nas-sync.service'):
            value=subprocess.run(['systemctl','show',unit,'--property=MainPID','--value'],text=True,capture_output=True,timeout=10).stdout.strip();result[unit]=value if value.isdigit() else '0'
        return result
    with open('/run/pcga-ui-upgrade.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);before=pids()
        backup=Path('/var/backups/pc-game-archive')/('v0.22.9-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
        originals={}
        for index,path in enumerate(updates):
            if path.is_symlink():raise ValueError('Refusing symlinked target '+str(path))
            current=path.read_bytes()
            if targets[path](current.decode()).encode()!=updates[path]:raise ValueError('Code changed during preflight')
            originals[path]=(current,path.stat().st_mode&0o777,(path.stat().st_uid,path.stat().st_gid));(backup/str(index)).write_bytes(current)
        (backup/'manifest.json').write_text(json.dumps([{'path':str(p),'backup':str(i)} for i,p in enumerate(updates)],indent=2))
        restart=compose+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
        try:
            for path,payload in updates.items():atomic(path,payload,originals[path][1],originals[path][2])
            run(['systemctl','restart','pcga-control.service']);run(restart)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')))
            for attempt in range(30):
                try:
                    for endpoint in ('/api/status','/api/control/logs/catalog'):
                        with opener.open('https://127.0.0.1:8443'+endpoint,timeout=15) as response:
                            if json.load(response).get('version')!=VERSION:raise ValueError('Updated portal/control not ready')
                    break
                except Exception:
                    if attempt==29:raise
                    time.sleep(2)
            after=pids();changed={key:(before[key],after[key]) for key in before if before[key]!='0' and after[key] not in {before[key],'0'}}
            if changed:raise RuntimeError('Protected workers changed unexpectedly: '+json.dumps(changed))
        except BaseException:
            for path,old in originals.items():atomic(path,*old)
            run(['systemctl','restart','pcga-control.service']);run(restart)
            print('Previous portal restored. Backup:',backup,flush=True);raise
        print('PCGA 0.22.9 verified. Running workers were preserved. Backup:',backup,flush=True)

if __name__=='__main__':main()
