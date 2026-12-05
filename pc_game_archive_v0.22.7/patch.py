import ast
from pathlib import Path

HERE=Path(__file__).resolve().parent
MARKER='# PCGA cold offload policy 0.22.7'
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
    source=version(source,'0.22.6','0.22.7')
    source=once(source,'        "min_age_days": 30,','        "min_age_days": 14,\n        "min_access_age_days": 60,')
    source=once(source,'    nas["min_age_days"] = clamp_int(nas.get("min_age_days"), 0, 3650, 30)',
        '    nas["min_age_days"] = clamp_int(nas.get("min_age_days"), 0, 3650, 14)\n    nas["min_access_age_days"] = clamp_int(nas.get("min_access_age_days"), 0, 3650, 60)')
    source=once(source,'for key in ("local_reserve_gib", "min_age_days"):', 'for key in ("local_reserve_gib", "min_age_days", "min_access_age_days"):')
    compile(source,'control','exec');return source+'\n'+MARKER+'\n'

def nas(source):
    if MARKER in source:return source
    source=version(source,'0.22.6','0.22.7')
    source=once(source,'"min_age_days": max(0, min(3650, int(raw.get("min_age_days") or 30))),',
        '"min_age_days": max(0, min(3650, int(raw.get("min_age_days",14)))),\n        "min_access_age_days": max(0, min(3650, int(raw.get("min_access_age_days",60)))),')
    source=once(source,'import storage_activity as _storage_activity','import storage_activity as _storage_activity\nimport nas_offload as _nas_offload')
    source=once(source,'"min_age_days":c["min_age_days"],"schedule_enabled"','"min_age_days":c["min_age_days"],"min_access_age_days":c["min_access_age_days"],"schedule_enabled"')
    source=once(source,'            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)','            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)\n            c=cfg()')
    source=function(source,'do_offload','def do_offload(c: dict, force: bool = False) -> dict:\n    return _nas_offload.offload(c,force,globals())')
    compile(source,'nas','exec');return source+'\n'+MARKER+'\n'

def tier(source):
    if MARKER in source:return source
    if '# PCGA storage activity notifications 0.22.6' not in source:raise ValueError('0.22.6 tier helper required')
    source=once(source,"with source.open('rb') as inp, tmp.open('xb') as out:","with _storage_activity.open_read(source) as inp, tmp.open('xb') as out:")
    source=once(source,"with remote.open('rb') as inp, tmp.open('xb') as out:","with _storage_activity.open_read(remote) as inp, tmp.open('xb') as out:")
    compile(source,'tier','exec');return source+'\n'+MARKER+'\n'

def portal(source):
    if MARKER in source:return source
    source=version(source,'0.22.6','0.22.7')
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets))
    html=ast.literal_eval(node.value)
    html=once(html,"PORTAL_BUILD_VERSION='0.22.6'","PORTAL_BUILD_VERSION='0.22.7'")
    html=once(html,'id="cc-system-version">0.22.6<','id="cc-system-version">0.22.7<')
    html=once(html,"min_age_days:'cc-nas-age',","min_age_days:'cc-nas-age',min_access_age_days:'cc-nas-access-age',")
    html=once(html,'min_age_days:String(config.min_age_days??30),','min_age_days:String(config.min_age_days??14),min_access_age_days:String(config.min_access_age_days??60),')
    html=once(html,'min_age_days:Number(value.min_age_days),password','min_age_days:Number(value.min_age_days),min_access_age_days:Number(value.min_access_age_days),password')
    lines=html.splitlines(keepends=True)
    indexes=[i for i,line in enumerate(lines) if '<input id="cc-nas-age"' in line]
    if len(indexes)!=1:raise ValueError('Unsupported NAS age row')
    row=indexes[0];lines[row]=lines[row].replace('Minimum local age','Protect recently modified files').replace('Files newer than this are never removed locally by Smart offload.','Smart offload skips files modified within this many days before copying or removing them.').replace('value="30"','value="14"')
    lines.insert(row+1,'<div class="settings-row"><div><div class="settings-label">Protect recently accessed files</div><div class="settings-help">Files read within this many days stay local. Offload requires both age limits. Uses filesystem access time; unknown access times stay local.</div></div><div class="settings-control"><input id="cc-nas-access-age" type="number" min="0" max="3650" value="60" class="tv-focus" aria-label="Days since last file access"></div></div>\n')
    html=''.join(lines)
    html=once(html,"['cc-nas-reserve','cc-nas-age','cc-nas-schedule']","['cc-nas-reserve','cc-nas-age','cc-nas-access-age','cc-nas-schedule']")
    rule="'cc-nas-age':['cc-nas-mode',v=>by('cc-nas-enabled').checked&&v==='offload','Enable NAS tier and select Smart offload']"
    html=once(html,rule,rule+", 'cc-nas-access-age':['cc-nas-mode',v=>by('cc-nas-enabled').checked&&v==='offload','Enable NAS tier and select Smart offload']")
    html=once(html,'<p id="cc-nas-job-status"','<p id="cc-nas-offload-detail" class="settings-note" role="status" aria-live="polite">Offload protects recently modified and accessed files.</p><p id="cc-nas-job-status"')
    html=once(html,'const connected=nas.enabled&&nas.mounted;',
        'const connected=nas.enabled&&nas.mounted;\n      const policyNote=document.getElementById("cc-nas-offload-detail");if(policyNote)policyNote.textContent="Offload protection: modified within "+(nas.min_age_days??14)+" days or accessed within "+(nas.min_access_age_days??60)+" days. "+(nas.state?.last_offload_detail||"Cold files are verified before local removal.");')
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=['INDEX_HTML = '+repr(html)+'\n'];source=''.join(lines)
    compile(source,'portal','exec');return source+'\n'+MARKER+'\n'

