#!/usr/bin/env python3
"""PCGA 0.21.1 -> 0.21.2: global theme inheritance and visible encode Apply."""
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

HERE=Path(__file__).resolve().parent
VERSION='0.21.2'
MARKER='# PCGA compression theme and apply 0.21.2'


def assignment(source,name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name+' declaration')
    return nodes[0]


def replace_assignment(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)


def patch_portal(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.21.1':raise ValueError('This patch requires PCGA 0.21.1.')
    node=assignment(source,'INDEX_HTML');html=ast.literal_eval(node.value)
    panels=list(re.finditer(r'<section\b[^>]*id="cc-compression"[^>]*>.*?</section>',html,re.S))
    styles=[m for m in re.finditer(r'<style\b[^>]*>.*?</style>',html,re.S) if '.compression-panel fieldset' in m.group() and '#compression-activity' in m.group()]
    scripts=[m for m in re.finditer(r'<script\b[^>]*>.*?</script>',html,re.S) if "const form=document.getElementById('compression-form')" in m.group()]
    if len(panels)!=1 or len(styles)!=1 or len(scripts)!=1:raise ValueError('Unsupported compression component structure; no changes made.')
    replacements=[(panels[0],(HERE/'components/compression-panel.html').read_text(encoding='utf-8')),
                  (styles[0],'<style>'+ (HERE/'components/compression-panel.css').read_text(encoding='utf-8')+'</style>'),
                  (scripts[0],'<script>\n'+'\n'.join((HERE/'components'/name).read_text(encoding='utf-8') for name in ('settings-behavior.js','compression-panel.js'))+'\n</script>')]
    for match,value in sorted(replacements,key=lambda x:x[0].start(),reverse=True):html=html[:match.start()]+value+html[match.end():]
    old='<section id="compression-activity" hidden aria-label="Ingest compression activity">'
    if html.count(old)!=1:raise ValueError('Unsupported compression activity indicator')
    html=html.replace(old,'<section id="compression-activity" class="settings-card" hidden aria-label="Ingest compression activity">',1)
    for old,new in [("PORTAL_BUILD_VERSION='0.21.1'","PORTAL_BUILD_VERSION='0.21.2'"),('id="cc-system-version">0.21.1<','id="cc-system-version">0.21.2<')]:
        if html.count(old)!=1:raise ValueError('Unsupported portal build display')
        html=html.replace(old,new,1)
    source=replace_assignment(source,node,'INDEX_HTML = '+repr(html))
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.21.2'")
    source+='\n'+MARKER+'\n';compile(source,'portal.py','exec');return source


def patch_control(source):
    node=assignment(source,'VERSION');version=ast.literal_eval(node.value)
    if version==VERSION:return source
    if version!='0.21.1':raise ValueError('Expected PCGA 0.21.1 control plane')
    if 'compression-' not in source:raise ValueError('Compression API is unavailable')
    source=replace_assignment(source,node,"VERSION = '0.21.2'");compile(source,'control','exec');return source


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
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');parser.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=parser.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve();portal=stack/'status/server.py';control=Path('/usr/local/sbin/pcga-control')
    updates={portal:patch_portal(portal.read_text(encoding='utf-8')).encode(),control:patch_control(control.read_text(encoding='utf-8')).encode()}
    command=compose(stack);run(command+['config','--quiet'],stack)
    print('Plan: inherit global theme controls and show Apply & start encoding. Saved compression settings and queued/running jobs are preserved.')
    if args.check:print('Preflight passed; no stack changes.');return
    if os.name!='posix' or os.geteuid()!=0:raise SystemExit('Run on the Linux appliance with sudo.')
    backup=Path('/var/backups/pc-game-archive')/('v0.21.2-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
    original={p:(p.read_bytes(),p.stat().st_mode&0o777,(p.stat().st_uid,p.stat().st_gid)) for p in updates}
    for n,p in enumerate(updates):
        if p.is_symlink():raise ValueError('Symlinked target refused')
        (backup/str(n)).write_bytes(original[p][0])
    (backup/'manifest.json').write_text(json.dumps([{'path':str(p),'backup':str(n),'mode':original[p][1],'owner':original[p][2]} for n,p in enumerate(updates)],indent=2))
    restart=command+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
    print('Backup:',backup)
    try:
        for p,payload in updates.items():atomic(p,payload,original[p][1],original[p][2])
        run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
        ctx=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt');opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
        for attempt in range(20):
            try:
                with opener.open('https://127.0.0.1:8443/api/status',timeout=15) as r:
                    if json.load(r).get('version')!=VERSION:raise ValueError('Portal version not active')
                request=urllib.request.Request('https://127.0.0.1:8443/api/control/action',data=b'{"action":"compression-state"}',headers={'Content-Type':'application/json'})
                with opener.open(request,timeout=15) as r:
                    if not json.load(r).get('ok'):raise ValueError('Compression API unavailable')
                break
            except Exception:
                if attempt==19:raise
                time.sleep(2)
    except BaseException:
        for p,old in original.items():atomic(p,*old)
        run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
        print('Original portal and control restored; backup:',backup);raise
    print('PCGA 0.21.2 verified. Compression worker, settings and media jobs were not restarted or reset.')


if __name__=='__main__':main()
