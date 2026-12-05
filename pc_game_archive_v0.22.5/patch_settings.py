"""Guard the legacy NAS bindings against polling, stale replies and forced reloads."""
import re
from pathlib import Path

HERE=Path(__file__).resolve().parent

def once(source,old,new):
    if source.count(old)!=1:raise ValueError('Unsupported NAS settings structure near '+old[:80])
    return source.replace(old,new,1)

def patch(html):
    start=html.index("checked('cc-nas-enabled',nasCfg.enabled);")
    end=html.index("const nasState=document.getElementById('cc-nas-state')",start)
    html=html[:start]+'if(c?.nas)pcgaRenderNasSettings(nasCfg);'+html[end:]
    html=once(html,'function checked(id,v){',(HERE/'components/nas-settings.js').read_text(encoding='utf-8')+'\nfunction checked(id,v){')
    html=once(html,'async function loadControlCenter(){try{', 'async function loadControlCenter(){const request=++pcgaControlRequest;try{')
    html=once(html,'controlState=d;renderControlCenter();','if(request!==pcgaControlRequest)return;controlState=d;renderControlCenter();')
    html=once(html,"catch(e){controlState=null;document.getElementById('cc-last-action')", "catch(e){if(request!==pcgaControlRequest)return;controlState=null;document.getElementById('cc-last-action')")
    html=once(html,"if(nasMsg)nasMsg.textContent=nas.detail", "if(nasMsg&&!pcgaNasHasUnsavedEdits()&&!pcgaNasBusy)nasMsg.textContent=nas.detail")
    html=once(html,"document.getElementById('cc-nas-host')?.focus();", "pcgaNasCaptureDraft();document.getElementById('cc-nas-host')?.focus();")
    lines=html.splitlines(keepends=True);indices=[i for i,line in enumerate(lines) if line.startswith('async function nasConfigure(){')]
    if len(indices)!=1:raise ValueError('Unsupported NAS save function')
    lines[indices[0]]='async function nasConfigure(){return pcgaSaveNasDraft();}\n';html=''.join(lines)
    html=once(html,"if(d.version&&String(d.version)!==PORTAL_BUILD_VERSION){", "if(d.version&&String(d.version)!==PORTAL_BUILD_VERSION&&!document.getElementById('settings-modal')?.classList.contains('show')&&!pcgaNasHasUnsavedEdits()){")
    anchor='<div id="cc-nas-message" class="settings-note">Configure a NAS share to begin.</div>'
    extra='<div class="control-actions"><button type="button" class="control-button tv-focus" id="cc-nas-cancel" disabled>Cancel NAS changes</button><button type="button" class="control-button tv-focus" id="cc-nas-reload-saved" hidden>Reload saved NAS settings</button></div><p id="cc-nas-draft-state" class="settings-note" role="status">Loading NAS preferences…</p><p class="settings-help">Drafts survive background refreshes. Passwords stay only in this open page and are never stored in browser draft storage.</p><p id="cc-nas-draft-error" class="settings-note" role="alert" hidden></p>'
    return once(html,anchor,extra+anchor)
