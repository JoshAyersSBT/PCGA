#!/usr/bin/env python3
"""0.22.4 -> 0.22.5: verified NAS originals and truthful NAS connection status."""
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import time
import urllib.request
import patch_tier
import patch_settings

HERE=Path(__file__).resolve().parent
VERSION='0.22.5'
MARKER='# PCGA verified original NAS retention 0.22.5'

def assignment(source,name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name+' declaration')
    return nodes[0]

def replace(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)

def patch_portal(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.22.4':raise ValueError('This update requires PCGA 0.22.4')
    node=assignment(source,'INDEX_HTML');html=ast.literal_eval(node.value)
    html=patch_settings.patch(html)
    anchor='  <h3>Matching file preview</h3>'
    if html.count(anchor)!=1:raise ValueError('Unsupported compression panel')
    html=html.replace(anchor,(HERE/'components/retention-panel.html').read_text(encoding='utf-8')+'\n'+anchor,1)
    old='Originals remain local; a smaller playable copy does not reclaim local space while its original is retained.'
    if html.count(old)!=1:raise ValueError('Unsupported compression preservation description')
    html=html.replace(old,'Originals remain local until the separate NAS backup and cleanup policy verifies their transfer. See Original backups and local space below.',1)
    old='<div id="cc-nas-message" class="settings-note">Configure a NAS share to begin.</div>'
    new=old+'<p id="cc-nas-connection-detail" class="settings-note" role="status" aria-live="polite">Checking the actual NAS connection…</p><button type="button" class="control-button tv-focus" id="cc-nas-refresh-connection">Refresh connection status</button>'
    if html.count(old)!=1:raise ValueError('Unsupported NAS connection panel')
    html=html.replace(old,new,1)
    for old,new in [("PORTAL_BUILD_VERSION='0.22.4'","PORTAL_BUILD_VERSION='0.22.5'"),('id="cc-system-version">0.22.4<','id="cc-system-version">0.22.5<')]:
        if html.count(old)!=1:raise ValueError('Unsupported portal build display')
        html=html.replace(old,new,1)
    if html.count('</body>')!=1:raise ValueError('Unsupported portal script boundary')
    scripts='\n'.join((HERE/'components'/name).read_text(encoding='utf-8') for name in ['retention-panel.js','nas-status.js'])
    html=html.replace('</body>','<script>\n'+scripts+'\n</script></body>',1)
    source=replace(source,node,'INDEX_HTML = '+repr(html))
    source=replace(source,assignment(source,'VERSION'),"VERSION = '0.22.5'")+'\n'+MARKER+'\n'
    compile(source,'portal','exec');return source

def patch_control(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.22.4':raise ValueError('Expected 0.22.4 control plane')
    anchor='def action(name: str, payload: dict) -> dict:\n'
    if source.count(anchor)!=1:raise ValueError('Unsupported action dispatcher')
    code="""    if name.startswith('compression-retention-'):
        operation=name.removeprefix('compression-retention-')
        if operation not in {'state','save'}: raise ValueError('Unknown original-retention action')
        response=subprocess.run(['/usr/local/sbin/pcga-compression-retention','rpc'],input=json.dumps(dict(payload,operation=operation)),text=True,capture_output=True,timeout=45)
        try: result=json.loads(response.stdout)
        except ValueError: raise ValueError('Original retention service unavailable')
        if response.returncode or result.get('ok') is False: raise ValueError(result.get('error') or 'Original retention request failed')
        return result
"""
    source=source.replace(anchor,anchor+code,1)
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='configure_nas')
    lines=source.splitlines(keepends=True);body=''.join(lines[node.lineno-1:node.end_lineno])
    body=body.replace('def configure_nas(payload: dict) -> dict:','def configure_nas_locked(payload: dict) -> dict:',1)
    guard='    old_nas = deepcopy(cfg.get("nas") or {})\n'
    if body.count(guard)!=1:raise ValueError('Unsupported NAS configuration guard')
    body=body.replace(guard,guard+'    if "expected_nas" in payload and payload["expected_nas"] != old_nas:\n        raise ValueError("NAS settings changed elsewhere. Reload saved settings before connecting.")\n',1)
    wrapper='def configure_nas(payload: dict) -> dict:\n    import fcntl\n    with open("/run/pcga-nas-configuration.lock", "a") as lock:\n        fcntl.flock(lock, fcntl.LOCK_EX)\n        return configure_nas_locked(payload)\n\n'
    lines[node.lineno-1:node.end_lineno]=[wrapper+body.rstrip()+'\n'];source=''.join(lines)
    source=replace(source,assignment(source,'VERSION'),"VERSION = '0.22.5'")+'\n'+MARKER+'\n';compile(source,'control','exec');return source

def patch_discovery(source):
    marker='# PCGA bounded actual-LAN discovery 0.22.5'
    if marker in source:return source
    for old,new in [('mask = max(24, int(addr.get(\'prefixlen\', 24)))','mask = max(22, int(addr.get(\'prefixlen\', 24)))'),("targets = list(networks[0]['addresses'])[:254]","targets = list(networks[0]['addresses'])[:1022]")]:
        if source.count(old)!=1:raise ValueError('Unsupported NAS discovery scope')
        source=source.replace(old,new,1)
    source=source.replace('at most its local /24','at most its local /22').replace('limit discovery to a /24','limit discovery to a /22')
    source+='\n'+marker+'\n';compile(source,'nas-discover','exec');return source

def compose(stack):
    names=('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml','compose.arm.yml','compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml','compose.game-lan.yml','compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml')
    return ['docker','compose']+[v for n in names if (stack/n).is_file() for v in ('-f',str(stack/n))]

def run(command,stack):
    p=subprocess.run(command,cwd=stack,text=True,capture_output=True,timeout=150)
    if p.returncode:raise RuntimeError('Command failed: '+' '.join(command[:4])+'\n'+(p.stderr or p.stdout)[-900:])
    return p

def atomic(path,payload,mode,owner):
    temp=path.with_name(path.name+'.retention-new');temp.write_bytes(payload);temp.chmod(mode);os.chown(temp,*owner);temp.replace(path)

def control_request(action):
    origin='https://127.0.0.1:8443'
    return urllib.request.Request(origin+'/api/control/action',data=json.dumps({'action':action}).encode(),headers={'Content-Type':'application/json','Origin':origin})

def main():
    import fcntl
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');parser.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=parser.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text(encoding='utf-8'))['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve();portal=stack/'status/server.py';control=Path('/usr/local/sbin/pcga-control');tier=Path('/usr/local/sbin/pcga-low-loss-tier');discover=Path('/usr/local/sbin/pcga-nas-discover');worker=Path('/usr/local/sbin/pcga-compression-retention');unit=Path('/etc/systemd/system/pcga-compression-retention.service')
    engine=Path('/usr/local/sbin/pcga-low-loss-encode').read_text(encoding='utf-8')
    if not {'source_lock','lock','compare_streams'}<={n.name for n in ast.parse(engine).body if isinstance(n,ast.FunctionDef)}:raise ValueError('Partitioned encoder API is unavailable')
    updates={portal:patch_portal(portal.read_text(encoding='utf-8')).encode(),control:patch_control(control.read_text(encoding='utf-8')).encode(),tier:patch_tier.patch(tier.read_text(encoding='utf-8')).encode(),discover:patch_discovery(discover.read_text(encoding='utf-8')).encode(),worker:(HERE/'components/pcga-compression-retention').read_bytes(),unit:(HERE/'components/pcga-compression-retention.service').read_bytes()}
    command=compose(stack);run(command+['config','--quiet'],stack)
    print('Plan: add a separate verified NAS original-backup worker, initially disabled. Compression and Archive.org workers remain running. NAS status refreshes without overwriting preferences; discovery covers the actual private LAN up to /22.')
    if args.check:print('Preflight passed; no stack changes.');return
    if os.geteuid()!=0:raise SystemExit('Run with sudo on the Linux appliance')
    with open('/run/pcga-retention-upgrade.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        backup=Path('/var/backups/pc-game-archive')/('v0.22.5-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
        originals={}
        for index,path in enumerate(updates):
            if path.is_symlink():raise ValueError('Symlinked target refused')
            old=(path.read_bytes(),path.stat().st_mode&0o777,(path.stat().st_uid,path.stat().st_gid)) if path.exists() else None
            originals[path]=old
            if old:(backup/str(index)).write_bytes(old[0])
        (backup/'manifest.json').write_text(json.dumps([{'path':str(p),'backup':str(i) if originals[p] else None} for i,p in enumerate(updates)],indent=2))
        restart=command+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
        was_active=subprocess.run(['systemctl','is-active','pcga-compression-retention.service'],capture_output=True,text=True,timeout=10).stdout.strip()=='active'
        was_enabled=subprocess.run(['systemctl','is-enabled','pcga-compression-retention.service'],capture_output=True,text=True,timeout=10).stdout.strip()=='enabled'
        try:
            for path,payload in updates.items():
                old=originals[path];atomic(path,payload,old[1] if old else (0o644 if path==unit else 0o755),old[2] if old else (0,0))
            run(['systemctl','daemon-reload'],stack);run(['systemctl','enable','--now','pcga-compression-retention.service'],stack)
            if was_active:run(['systemctl','restart','pcga-compression-retention.service'],stack)
            run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')))
            for attempt in range(30):
                try:
                    with opener.open('https://127.0.0.1:8443/api/status',timeout=10) as r:
                        if json.load(r).get('version')!=VERSION:raise ValueError('Portal version not active')
                    req=control_request('compression-retention-state')
                    with opener.open(req,timeout=15) as r:data=json.load(r)
                    if data.get('version')!=VERSION or time.time()-data.get('worker',{}).get('updated_at',0)>60:raise ValueError('Retention worker not reporting')
                    break
                except Exception:
                    if attempt==29:raise
                    time.sleep(2)
        except BaseException:
            run(['systemctl','stop','pcga-compression-retention.service'],stack)
            if not was_enabled:run(['systemctl','disable','pcga-compression-retention.service'],stack)
            for path,old in originals.items():
                if old:atomic(path,*old)
                else:path.unlink(missing_ok=True)
            run(['systemctl','daemon-reload'],stack);run(['systemctl','restart','pcga-control.service'],stack)
            if was_active:run(['systemctl','start','pcga-compression-retention.service'],stack)
            run(restart,stack);print('Original code restored. Backup:',backup);raise
        print('PCGA 0.22.5 verified. Backup:',backup)
        print('Configure the correct NAS, verify it mounts, then explicitly apply Original backups and local space. Local removal is blocked until a verified NAS copy exists.')

if __name__=='__main__':main()
