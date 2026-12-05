import ast
from pathlib import Path
HERE=Path(__file__).resolve().parent
MARKER='# PCGA compact shared compression activity 0.22.8'

def once(source,old,new):
    if source.count(old)!=1:raise ValueError('Unsupported source near '+old[:70])
    return source.replace(old,new,1)

def assignment(source,name,value,expected=None):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name)
    node=nodes[0]
    if expected is not None and ast.literal_eval(node.value)!=expected:raise ValueError('This update requires '+str(expected))
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[name+' = '+repr(value)+'\n'];return ''.join(lines)

def control(source):
    if MARKER in source:return source
    return assignment(source,'VERSION','0.22.8','0.22.7')+'\n'+MARKER+'\n'

def portal(source):
    if MARKER in source:return source
    source=assignment(source,'VERSION','0.22.8','0.22.7')
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets))
    html=ast.literal_eval(node.value)
    html=once(html,"PORTAL_BUILD_VERSION='0.22.7'","PORTAL_BUILD_VERSION='0.22.8'")
    html=once(html,'id="cc-system-version">0.22.7<','id="cc-system-version">0.22.8<')
    old='<aside id="rip-modal" class="rip-modal" role="status" aria-live="polite" aria-label="Active ingest, backup and offload jobs"></aside>'
    new='<aside id="rip-modal" class="rip-modal" role="status" aria-live="polite" aria-label="Active ingest, compression, backup and offload jobs"><div id="pipeline-count" class="pipeline-count" hidden></div><div data-pipeline-tasks tabindex="0" role="region" aria-label="Pipeline job progress"></div><div class="pipeline-actions" hidden><button id="pipeline-compression-queue" class="control-button tv-focus" type="button">View queue</button></div></aside>'
    html=once(html,old,new)
    html=once(html,"box.className='rip-modal';box.innerHTML='';","box.className='rip-modal';box.querySelector('[data-pipeline-tasks]').replaceChildren();")
    html=once(html,"box.innerHTML=tasks.map(t=>", "box.querySelector('[data-pipeline-tasks]').innerHTML=tasks.map(t=>")
    html=once(html,'<div class="rip-title">${esc(t.title||\'Optical media\')}</div>', '<div class="rip-title" title="${esc(t.title||\'Optical media\')}">${esc(t.title||\'Optical media\')}</div>')
    # Publish snapshots from the existing compression poll; no extra API requests.
    start=html.index('    const live=(data.jobs||[]).filter(job=>running.includes(job.state)')
    end=html.index('\n  }\n  async function poll()',start)
    html=html[:start]+"    window.pcgaCompressionActivitySnapshot={...data,activityPhases:phases,activityNames:names};\n    document.dispatchEvent(new CustomEvent('pcga:compression-state',{detail:window.pcgaCompressionActivitySnapshot}));"+html[end:]
    html=once(html,"}catch(e){$('compression-worker').textContent='Status unavailable:","}catch(e){document.dispatchEvent(new Event('pcga:compression-unavailable'));$('compression-worker').textContent='Status unavailable:")
    html=once(html,'<section id="compression-activity" class="settings-card" hidden aria-label="Ingest compression activity"></section>','')
    html='\n'.join(line for line in html.split('\n') if not line.startswith(('#compression-activity{','#compression-activity[hidden]','.compression-activity-heading{')))
    # Restore the settings hidden rule formerly shared with the removed card.
    html=once(html,'</head>','<style>.compression-panel [hidden]{display:none!important}\n'+(HERE/'components/pipeline-activity.css').read_text(encoding='utf-8')+'\n</style></head>')
    html=once(html,',#compression-activity button:focus-visible','')
    html=once(html,'  let storageTasks=[],opticalTasks=[],busy=false,everLoaded=false,lastSuccess=0;','  let storageTasks=[],busy=false,everLoaded=false,lastSuccess=0;')
    begin=html.index('  const originalRender=renderRips,originalKind=ripKind;')
    end=html.index('\n  function accept(data)',begin)
    html=html[:begin]+"  function draw(){window.pcgaPipelineActivity.set('storage',storageTasks)}"+html[end:]
    html=once(html,'storage_kind:job.kind,job_id:job.id,','storage_kind:job.kind,activity_label:labels[job.kind]||\'NAS transfer\',job_id:job.id,')
    anchor='(function(){\n  let storageTasks=[],busy=false,everLoaded=false,lastSuccess=0;'
    html=once(html,anchor,(HERE/'components/pipeline-activity.js').read_text(encoding='utf-8')+'\n'+anchor)
    source=assignment(source,'INDEX_HTML',html)+'\n'+MARKER+'\n';compile(source,'portal','exec');return source
