#!/usr/bin/env python3
"""PCGA 0.21.2 -> 0.21.3: per-stage progress and partitioned workers."""
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import shutil
import subprocess
import time
import urllib.request

HERE=Path(__file__).resolve().parent
VERSION='0.21.3'
MARKER='# PCGA partitioned compression pool 0.21.3'


def assignment(source,name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name+' declaration')
    return nodes[0]


def replace_assignment(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)


def patch_portal(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.21.2':raise ValueError('This patch requires PCGA 0.21.2.')
    node=assignment(source,'INDEX_HTML');html=ast.literal_eval(node.value)
    panels=list(re.finditer(r'<section\b[^>]*id="cc-compression"[^>]*>.*?</section>',html,re.S))
    styles=[m for m in re.finditer(r'<style\b[^>]*>.*?</style>',html,re.S) if '.compression-panel fieldset' in m.group() and '#compression-activity' in m.group()]
    scripts=[m for m in re.finditer(r'<script\b[^>]*>.*?</script>',html,re.S) if "const form=document.getElementById('compression-form')" in m.group()]
    if len(panels)!=1 or len(styles)!=1 or len(scripts)!=1:raise ValueError('Unsupported compression component structure; no changes made.')
    replacements=[(panels[0],(HERE/'components/compression-panel.html').read_text(encoding='utf-8')),
                  (styles[0],'<style>'+ (HERE/'components/compression-panel.css').read_text(encoding='utf-8')+'</style>'),
                  (scripts[0],'<script>\n'+'\n'.join((HERE/'components'/name).read_text(encoding='utf-8') for name in ('settings-behavior.js','compression-panel.js'))+'\n</script>')]
    for match,value in sorted(replacements,key=lambda x:x[0].start(),reverse=True):html=html[:match.start()]+value+html[match.end():]
    old='<section id="compression-activity" class="settings-card" hidden aria-label="Ingest compression activity">'
    if html.count(old)!=1:raise ValueError('Unsupported compression activity indicator')
    # The indicator already uses the shared theme card class.
    for old,new in [("PORTAL_BUILD_VERSION='0.21.2'","PORTAL_BUILD_VERSION='0.21.3'"),('id="cc-system-version">0.21.2<','id="cc-system-version">0.21.3<')]:
        if html.count(old)!=1:raise ValueError('Unsupported portal build display')
        html=html.replace(old,new,1)
    source=replace_assignment(source,node,'INDEX_HTML = '+repr(html))
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.21.3'")
    source+='\n'+MARKER+'\n';compile(source,'portal.py','exec');return source


def patch_control(source):
    node=assignment(source,'VERSION');version=ast.literal_eval(node.value)
    if version==VERSION:return source
    if version!='0.21.2':raise ValueError('Expected PCGA 0.21.2 control plane')
    if 'compression-' not in source:raise ValueError('Compression API is unavailable')
    source=replace_assignment(source,node,"VERSION = '0.21.3'");compile(source,'control','exec');return source


def compose(stack):
    names=('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml','compose.arm.yml','compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml','compose.game-lan.yml','compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml')
    return ['docker','compose']+[v for n in names if (stack/n).is_file() for v in ('-f',str(stack/n))]


def run(command,stack):
    result=subprocess.run(command,cwd=stack,text=True,capture_output=True,timeout=150)
    if result.returncode:raise RuntimeError('Command failed: '+' '.join(command[:4])+'\n'+(result.stderr or result.stdout)[-900:])
    return result


def atomic(path,data,mode,owner):
    temp=path.with_name(path.name+'.ui-new');temp.write_bytes(data);temp.chmod(mode);os.chown(temp,*owner);temp.replace(path)


def main():
    import importlib.machinery
    import importlib.util
    import fcntl
    import patch_engine
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');parser.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=parser.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve();portal=stack/'status/server.py';control=Path('/usr/local/sbin/pcga-control')
    encoder=Path('/usr/local/sbin/pcga-low-loss-encode');worker=Path('/usr/local/sbin/pcga-compression');unit=Path('/etc/systemd/system/pcga-compression.service')
    updates={portal:patch_portal(portal.read_text(encoding='utf-8')).encode(),control:patch_control(control.read_text(encoding='utf-8')).encode(),
             encoder:patch_engine.patch(encoder.read_text(encoding='utf-8')).encode(),worker:(HERE/'components/pcga-compression').read_bytes(),unit:(HERE/'components/pcga-compression.service').read_bytes()}
    if not shutil.which('taskset'):raise ValueError('taskset is required for worker CPU partitions')
    command=compose(stack);run(command+['config','--quiet'],stack)
    print('Plan: stage progress and a partitioned compression pool. Restart and safely requeue in-progress jobs, as authorized; settings and queued selections are retained.')
    if args.check:print('Preflight passed; no stack changes.');return
    if os.name!='posix' or os.geteuid()!=0:raise SystemExit('Run on the Linux appliance with sudo.')
    upgrade_lock=open('/run/pcga-compression-upgrade.lock','a+')
    fcntl.flock(upgrade_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    state=Path('/var/lib/pc-game-archive/compression');state.mkdir(parents=True,exist_ok=True,mode=0o700)
    pause=state/'.deployment-pause'
    if pause.exists():raise ValueError('Another compression activation is pending; no files changed')
    backup=Path('/var/backups/pc-game-archive')/('v0.21.3-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
    original={p:(p.read_bytes(),p.stat().st_mode&0o777,(p.stat().st_uid,p.stat().st_gid)) for p in updates}
    for n,p in enumerate(updates):
        if p.is_symlink():raise ValueError('Symlinked target refused')
        (backup/str(n)).write_bytes(original[p][0])
    (backup/'manifest.json').write_text(json.dumps([{'path':str(p),'backup':str(n),'mode':original[p][1],'owner':original[p][2]} for n,p in enumerate(updates)],indent=2))
    restart=command+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
    print('Backup:',backup)
    pause.write_text(VERSION);pause.chmod(0o600)
    try:
        run(['systemctl','stop','pcga-compression.service'],stack)
        for p,payload in updates.items():atomic(p,payload,original[p][1],original[p][2])
        spec=importlib.util.spec_from_loader('activation_queue',importlib.machinery.SourceFileLoader('activation_queue',str(worker)))
        queue=importlib.util.module_from_spec(spec);spec.loader.exec_module(queue)
        with queue.transaction(read_only=True) as data:requeue=[j['id'] for j in data['jobs'].values() if j['state'] in queue.RUNNING]
        queue.atomic(state/'requeue-on-upgrade.json',{'ids':requeue,'version':VERSION})
        print('Safely requeueing interrupted file(s):',len(requeue))
        run(['systemctl','daemon-reload'],stack);run(['systemctl','restart','pcga-control.service'],stack)
        run(['systemctl','start','pcga-compression.service'],stack);run(restart,stack)
        ctx=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt');opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
        for attempt in range(20):
            try:
                with opener.open('https://127.0.0.1:8443/api/status',timeout=15) as r:
                    if json.load(r).get('version')!=VERSION:raise ValueError('Portal version not active')
                request=urllib.request.Request('https://127.0.0.1:8443/api/control/action',data=b'{"action":"compression-state"}',headers={'Content-Type':'application/json'})
                with opener.open(request,timeout=15) as r:
                    status=json.load(r)
                    if not status.get('ok') or status.get('worker',{}).get('version')!=VERSION or status.get('worker',{}).get('stale',True):raise ValueError('New worker pool not ready')
                break
            except Exception:
                if attempt==19:raise
                time.sleep(2)
        pause.unlink()
    except BaseException:
        run(['systemctl','stop','pcga-compression.service'],stack)
        for p,old in original.items():atomic(p,*old)
        # The previous worker understands queued jobs, including interrupted new stages.
        recovery_spec=importlib.util.spec_from_loader('rollback_queue',importlib.machinery.SourceFileLoader('rollback_queue',str(HERE/'components/pcga-compression')))
        recovery=importlib.util.module_from_spec(recovery_spec);recovery_spec.loader.exec_module(recovery)
        with recovery.transaction() as data:
            for job in data['jobs'].values():
                if job['state'] in recovery.RUNNING:
                    job.update(state='queued',phase='queued',percent=None,retry_after=0,detail='Safely requeued after upgrade rollback.')
                job.pop('reserved_bytes',None);job.pop('reserved_memory',None)
        pause.unlink(missing_ok=True);(state/'requeue-on-upgrade.json').unlink(missing_ok=True)
        run(['systemctl','daemon-reload'],stack);run(['systemctl','restart','pcga-control.service'],stack)
        run(['systemctl','start','pcga-compression.service'],stack);run(restart,stack)
        print('Original stack restored; queue and source media retained. Backup:',backup);raise
    print('PCGA 0.21.3 verified. Worker pool released; current file safely requeued and verified stages resume when valid.')


if __name__=='__main__':main()
