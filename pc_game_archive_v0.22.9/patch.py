import ast
from pathlib import Path
HERE=Path(__file__).resolve().parent
MARKER='# PCGA horizontal pipeline status 0.22.9'

def once(source,old,new):
    if source.count(old)!=1:raise ValueError('Unsupported source near '+old[:60])
    return source.replace(old,new,1)

def assignment(source,name,value,expected=None):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name)
    node=nodes[0]
    if expected is not None and ast.literal_eval(node.value)!=expected:raise ValueError('This update requires '+str(expected))
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[name+' = '+repr(value)+'\n'];return ''.join(lines)

def control(source):
    if MARKER in source:return source
    return assignment(source,'VERSION','0.22.9','0.22.8')+'\n'+MARKER+'\n'

def portal(source):
    if MARKER in source:return source
    source=assignment(source,'VERSION','0.22.9','0.22.8')
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets));html=ast.literal_eval(node.value)
    html=once(html,"PORTAL_BUILD_VERSION='0.22.8'","PORTAL_BUILD_VERSION='0.22.9'")
    html=once(html,'id="cc-system-version">0.22.8<','id="cc-system-version">0.22.9<')
    html=once(html,'<div class="pipeline-actions" hidden><button id="pipeline-compression-queue" class="control-button tv-focus" type="button">View queue</button></div>','')
    html=once(html,'data-pipeline-tasks tabindex="0"','data-pipeline-tasks')
    html=once(html,'<div id="pipeline-count" class="pipeline-count" hidden></div>','<button id="pipeline-summary-toggle" class="pipeline-summary-toggle" type="button" aria-expanded="true" aria-controls="pipeline-task-list"><span id="pipeline-count" class="pipeline-count"></span><span class="pipeline-toggle-icon" aria-hidden="true">▾</span></button>')
    html=once(html,'<div data-pipeline-tasks','<div id="pipeline-task-list" data-pipeline-tasks')
    html=once(html,'<div class="rip-meta"><span>${esc(meta||\'Working\')}</span><span>${esc(t.elapsed||\'\')}</span></div>','')
    html=once(html,'<span class="rip-label">${esc(ripKind(t))}</span>','<span class="rip-label" title="${esc(t.operation||ripKind(t))}">${esc(ripKind(t))}</span>')
    html=once(html,'aria-label="${esc(t.storage_kind?ripKind(t):\'Ingest\')} progress"','aria-label="${esc(ripKind(t))} progress" aria-valuetext="${esc((t.operation||\'Working\')+\' · \'+pctText)}"')
    html=once(html,'activity_label:labels[job.kind]||\'NAS transfer\'','activity_label:job.phase===\'verifying\'?\'NAS verification\':job.phase===\'reclaiming\'?\'NAS offload\':labels[job.kind]||\'NAS transfer\'')
    for name in ('pipeline-activity.css','pipeline-activity.js'):
        html=once(html,(HERE/'references'/name).read_text(encoding='utf-8'),(HERE/'components'/name).read_text(encoding='utf-8'))
    source=assignment(source,'INDEX_HTML',html)+'\n'+MARKER+'\n';compile(source,'portal','exec');return source
