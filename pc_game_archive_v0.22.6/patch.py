import ast
from pathlib import Path

HERE=Path(__file__).resolve().parent
MARKER='# PCGA storage activity notifications 0.22.6'
IMPORT='\nimport sys as _storage_sys\n_storage_sys.path.insert(0, "/usr/local/lib/pcga")\nimport storage_activity as _storage_activity\n'

def function(source,name,new):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise ValueError('Unsupported function '+name)
    node=nodes[0];lines=source.splitlines(keepends=True)
    start=min([node.lineno]+[d.lineno for d in node.decorator_list])-1
    lines[start:node.end_lineno]=[new.rstrip()+'\n'];return ''.join(lines)

def body(source,name):
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
    return ''.join(source.splitlines(keepends=True)[node.lineno-1:node.end_lineno])

def once(source,old,new):
    if source.count(old)!=1:raise ValueError('Unsupported source near '+old[:65])
    return source.replace(old,new,1)

def version(source,old,new):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets)]
    if len(nodes)!=1 or ast.literal_eval(nodes[0].value)!=old:raise ValueError('Unsupported version')
    lines=source.splitlines(keepends=True);n=nodes[0];lines[n.lineno-1:n.end_lineno]=['VERSION = '+repr(new)+'\n'];return ''.join(lines)

def control(source):
    if MARKER in source:return source
    source=version(source,'0.22.5','0.22.6')
    # Includes the proven mirror startup repair, preserving already patched hosts.
    block=body(source,'start_nas_job')
    if '"--property=TimeoutStartSec=0"' in block:
        source=function(source,'start_nas_job',once(block,'"--property=TimeoutStartSec=0"','"--property=TimeoutStartSec=infinity"'))
    elif block.count('"--property=TimeoutStartSec=infinity"')!=1:raise ValueError('Unsupported NAS launcher')
    source=once(source,'def action(name: str, payload: dict) -> dict:\n',
        'def action(name: str, payload: dict) -> dict:\n    if name == "storage-activity":\n        result=run(["/usr/local/sbin/pcga-storage-activity"],timeout=10)\n        if result.returncode:raise RuntimeError("Storage activity unavailable")\n        return json.loads(result.stdout)\n')
    compile(source,'control','exec');return source+'\n'+MARKER+'\n'

def nas(source):
    if MARKER in source:return source
    source=version(source,'0.19.0','0.22.6')
    source=once(source,'def rsync_one(',IMPORT+'\ndef rsync_one(')
    source=function(source,'rsync_one','def rsync_one(src: Path, dest: Path) -> tuple[bool,str]:\n    return _storage_activity.rsync_one(src,dest)')
    source=function(source,'sha256','def sha256(path: Path) -> str:\n    return _storage_activity.digest(path)')
    off=body(source,'do_offload')
    off=once(off,'            src.unlink(); deleted_files += 1; deleted_bytes += size','            _storage_activity.emit(force=True,state="running",phase="reclaiming",current_file=str(src),percent=None,detail="NAS checksum verified; reclaiming local space")\n            src.unlink(); deleted_files += 1; deleted_bytes += size')
    source=function(source,'do_offload',off)
    main=body(source,'main')
    main=once(main,'    else:\n        with LOCK_FILE.open("a+") as lock:', '    else:\n        with _storage_activity.tracking("nas-archive" if args.command=="archive" else "nas-offload" if args.command=="offload" or (args.command=="scheduled" and c["mode"]=="offload") else "nas-sync") if args.command in {"sync","offload","archive","scheduled"} else __import__("contextlib").nullcontext():\n            result=_run_storage_command(args.command,c)\n            if args.command in {"sync","offload","archive","scheduled"}:_storage_activity.finish(result)\n    print(json.dumps(result,separators=(",",":"),default=str))\n    return 0 if result.get("ok") else 1\n\ndef _run_storage_command(command,c):\n        with LOCK_FILE.open("a+") as lock:')
    # Move the unchanged command dispatch under the original process-wide lock.
    start=main.index('def _run_storage_command')
    dispatch=main[start:].replace('args.command','command')
    end=dispatch.index('    print(json.dumps(result,')
    dispatch=dispatch[:end]+'        return result\n'
    main=main[:start]+dispatch
    source=function(source,'main',main)
    compile(source,'nas','exec');return source+'\n'+MARKER+'\n'

def tier(source):
    if MARKER in source:return source
    if '# PCGA verified automatic master tiering 0.22.5' not in source:raise ValueError('Verified tier hook required')
    source=once(source,'def digest(path):',IMPORT+'\ndef digest(path):')
    source=function(source,'digest','def digest(path):\n    return _storage_activity.digest(path)')
    source=source.replace('shutil.copyfileobj(inp, out, 4 << 20)','_storage_activity.copy_stream(inp, out, 4 << 20)')
    source=once(source,'def offload(root, source, *, source_lock=None, storage_lock=None, before_delete=None):','@_storage_activity.tracked("original-offload")\ndef offload(root, source, *, source_lock=None, storage_lock=None, before_delete=None):')
    source=once(source,'def restore(root, source):','@_storage_activity.tracked("original-restore")\ndef restore(root, source):')
    source=once(source,'            local.unlink()','            _storage_activity.emit(force=True,state="running",phase="reclaiming",current_file=str(local),percent=None,detail="Original verified on NAS; reclaiming local space")\n            local.unlink()')
    compile(source,'tier','exec');return source+'\n'+MARKER+'\n'

def portal(source):
    if MARKER in source:return source
    source=version(source,'0.22.5','0.22.6')
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets))
    html=ast.literal_eval(node.value)
    html=once(html,"PORTAL_BUILD_VERSION='0.22.5'","PORTAL_BUILD_VERSION='0.22.6'")
    html=once(html,'id="cc-system-version">0.22.5<','id="cc-system-version">0.22.6<')
    html=once(html,'aria-label="Active optical ingest"','aria-label="Active ingest, backup and offload jobs"')
    html=once(html,'const p=Number(t.percent),determinate=Number.isFinite(p);','const p=Number(t.percent),determinate=t.percent!==null&&t.percent!==undefined&&Number.isFinite(p);')
    html=once(html,'<div id="cc-nas-message" class="settings-note">Configure a NAS share to begin.</div>', '<div id="cc-nas-message" class="settings-note">Configure a NAS share to begin.</div><p id="cc-nas-job-status" class="settings-note" role="status" aria-live="polite">Checking backup and offload jobs…</p>')
    html=once(html,'</head>','<style>.rip-modal.show{max-height:45vh;overflow-y:auto;pointer-events:auto}.rip-meta>span{min-width:0;overflow-wrap:anywhere}.rip-progress[role="progressbar"]{outline-offset:2px}</style></head>')
    # Keep the shared renderer and global theme; expose determinate/indeterminate bars to assistive technology.
    html=once(html,'<div class="rip-progress ${determinate?\'\':\'indeterminate\'}">','<div class="rip-progress ${determinate?\'\':\'indeterminate\'}" role="progressbar" aria-label="${esc(t.storage_kind?ripKind(t):\'Ingest\')} progress" aria-valuemin="0" aria-valuemax="100" ${determinate?`aria-valuenow="${pct}"`:\'\'}>')
    html=once(html,'</body>','<script>\n'+(HERE/'components/storage-activity.js').read_text(encoding='utf-8')+'\n</script></body>')
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=['INDEX_HTML = '+repr(html)+'\n'];source=''.join(lines)
    compile(source,'portal','exec');return source+'\n'+MARKER+'\n'
