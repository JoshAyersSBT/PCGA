// NAS drafts are independent of status polling. Browser storage never contains a password.
const pcgaNasFields={enabled:'cc-nas-enabled',protocol:'cc-nas-protocol',host:'cc-nas-host',share:'cc-nas-share',username:'cc-nas-username',domain:'cc-nas-domain',base_dir:'cc-nas-base',mode:'cc-nas-mode',local_reserve_gib:'cc-nas-reserve',min_age_days:'cc-nas-age',schedule_enabled:'cc-nas-schedule'};
const pcgaNasDraftKey='pcga-nas-draft-0.22.5';
let pcgaNasSaved=null,pcgaNasRawSnapshot=null,pcgaNasPending=null,pcgaNasBusy=false,pcgaNasConflict=false,pcgaControlRequest=0;
function pcgaNasNormalize(config={}){return {enabled:!!config.enabled,protocol:config.protocol||'smb',host:config.host||'',share:config.share||'',username:config.username||'',domain:config.domain||'',base_dir:config.base_dir||'PCGA',mode:config.mode||'mirror',local_reserve_gib:String(config.local_reserve_gib??100),min_age_days:String(config.min_age_days??30),schedule_enabled:config.schedule_enabled!==false,libraries:[...(config.libraries||[])].sort()};}
function pcgaNasRead(){const data={};for(const [key,id] of Object.entries(pcgaNasFields)){const field=document.getElementById(id);data[key]=field?.type==='checkbox'?field.checked:field?.value||'';}data.libraries=[...document.querySelectorAll('.cc-nas-lib:checked')].map(x=>x.value).sort();return data;}
function pcgaNasWrite(data){for(const [key,id] of Object.entries(pcgaNasFields)){const field=document.getElementById(id);if(!field)continue;if(field.type==='checkbox'){if(field.checked!==!!data[key])field.checked=!!data[key];}else if(field.value!==String(data[key]??''))field.value=String(data[key]??'');}for(const field of document.querySelectorAll('.cc-nas-lib'))field.checked=(data.libraries||[]).includes(field.value);}
function pcgaNasHasUnsavedEdits(){return !!pcgaNasPending||!!document.getElementById('cc-nas-password')?.value;}
function pcgaNasStore(){try{if(pcgaNasPending)sessionStorage.setItem(pcgaNasDraftKey,JSON.stringify(pcgaNasPending));else sessionStorage.removeItem(pcgaNasDraftKey);}catch(_){}}
function pcgaNasError(message){const error=document.getElementById('cc-nas-draft-error');if(error){error.hidden=!message;error.textContent=message||'';}}
function pcgaNasSync(){
  const dirty=pcgaNasHasUnsavedEdits(),save=document.getElementById('cc-nas-save'),cancel=document.getElementById('cc-nas-cancel'),reload=document.getElementById('cc-nas-reload-saved'),note=document.getElementById('cc-nas-draft-state');
  if(save){save.disabled=pcgaNasBusy||!pcgaNasSaved||pcgaNasConflict;save.textContent=pcgaNasBusy?'Connecting…':'Save & connect';}
  if(cancel)cancel.disabled=pcgaNasBusy||!dirty;if(reload)reload.hidden=!pcgaNasConflict;
  if(note)note.textContent=pcgaNasBusy?'Saving settings and checking the NAS connection…':pcgaNasConflict?'NAS settings changed elsewhere. Your draft is preserved; reload saved settings before connecting.':dirty?'Unsaved NAS changes. Background updates will preserve this draft.':'NAS preferences are saved. Connection status is shown separately.';
  for(const field of [...Object.values(pcgaNasFields).map(id=>document.getElementById(id)),document.getElementById('cc-nas-password'),...document.querySelectorAll('.cc-nas-lib')])if(field)field.disabled=pcgaNasBusy;
}
function pcgaNasCaptureDraft(){
  if(pcgaNasBusy)return;
  const value=pcgaNasRead();pcgaNasPending=!pcgaNasSaved||JSON.stringify(value)!==JSON.stringify(pcgaNasSaved)?value:null;
  pcgaNasStore();pcgaNasSync();
}
function pcgaRenderNasSettings(config){
  if(pcgaNasBusy)return;
  const saved=pcgaNasNormalize(config);
  if(pcgaNasSaved===null){
    pcgaNasRawSnapshot=structuredClone(config);pcgaNasSaved=saved;
    if(!pcgaNasPending)try{const stored=JSON.parse(sessionStorage.getItem(pcgaNasDraftKey)||'null');if(stored&&typeof stored==='object'&&Object.keys(stored).every(key=>key in saved))pcgaNasPending=pcgaNasNormalize(stored);}catch(_){}
    if(pcgaNasPending&&JSON.stringify(pcgaNasPending)===JSON.stringify(saved))pcgaNasPending=null;
    pcgaNasWrite(pcgaNasPending||saved);
  }else if(pcgaNasHasUnsavedEdits()){
    if(JSON.stringify(saved)!==JSON.stringify(pcgaNasSaved))pcgaNasConflict=true;
    // Keep all fields together, including enabled/protocol dependencies.
  }else{
    pcgaNasSaved=saved;pcgaNasRawSnapshot=structuredClone(config);pcgaNasWrite(saved);pcgaNasConflict=false;
  }
  pcgaNasStore();pcgaNasSync();
}
async function pcgaSaveNasDraft(){
  if(controlBusy||pcgaNasBusy||!pcgaNasSaved||pcgaNasConflict)return;
  pcgaNasCaptureDraft();const value=pcgaNasRead(),password=document.getElementById('cc-nas-password')?.value||'';
  if(value.enabled&&(!value.host.trim()||!value.share.trim())){pcgaNasError('Enter the NAS host and shared folder before connecting.');document.getElementById(!value.host.trim()?'cc-nas-host':'cc-nas-share')?.focus();return;}
  pcgaNasBusy=true;controlBusy=true;++pcgaControlRequest;pcgaNasError('');pcgaNasSync();
  try{
    const nas={...value,local_reserve_gib:Number(value.local_reserve_gib),min_age_days:Number(value.min_age_days),password};
    const response=await fetch('/api/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'nas-configure',nas,expected_nas:pcgaNasRawSnapshot}),cache:'no-store'});
    const data=await response.json().catch(()=>({}));
    if(data.config?.nas){pcgaNasRawSnapshot=structuredClone(data.config.nas);pcgaNasSaved=pcgaNasNormalize(data.config.nas);if(controlState?.config)controlState.config.nas=structuredClone(data.config.nas);}
    if(!response.ok||data.ok===false)throw Error(data.detail||data.error||String(response.status));
    if(!data.config?.nas){pcgaNasSaved=pcgaNasNormalize(value);pcgaNasRawSnapshot={...pcgaNasRawSnapshot,...nas};delete pcgaNasRawSnapshot.password;}
    document.getElementById('cc-nas-password').value='';pcgaNasPending=null;pcgaNasConflict=false;nasDiscoveryDraft=null;pcgaNasStore();pcgaNasWrite(pcgaNasSaved);
    const note=document.getElementById('cc-nas-message');if(note)note.textContent=data.detail||'NAS preferences saved.';
    await loadControlCenter();showStatus('NAS storage updated',data.detail||'NAS preferences saved.','good',5500);
  }catch(error){
    pcgaNasPending=pcgaNasRead();pcgaNasConflict=/changed elsewhere/i.test(error.message||'');pcgaNasStore();pcgaNasError(String(error.message||error));
  }finally{pcgaNasBusy=false;controlBusy=false;pcgaNasSync();}
}
async function pcgaReloadNasDraft(){
  if(controlBusy||pcgaNasBusy)return;
  pcgaNasBusy=true;++pcgaControlRequest;pcgaNasSync();
  try{
    const response=await fetch('/api/control/state',{cache:'no-store'}),data=await response.json();if(!response.ok||!data.config?.nas)throw Error(data.detail||data.error||'Saved NAS settings unavailable');
    controlState=data;pcgaNasRawSnapshot=structuredClone(data.config.nas);pcgaNasSaved=pcgaNasNormalize(data.config.nas);pcgaNasPending=null;pcgaNasConflict=false;nasDiscoveryDraft=null;
    document.getElementById('cc-nas-password').value='';pcgaNasWrite(pcgaNasSaved);pcgaNasStore();pcgaNasError('');
  }catch(error){pcgaNasError(String(error.message||error));}
  finally{pcgaNasBusy=false;pcgaNasSync();}
}
document.getElementById('settings-modal')?.addEventListener('input',event=>{if(event.target?.id?.startsWith('cc-nas-')||event.target?.matches('.cc-nas-lib'))pcgaNasCaptureDraft();});
document.getElementById('settings-modal')?.addEventListener('change',event=>{if(event.target?.id?.startsWith('cc-nas-')||event.target?.matches('.cc-nas-lib'))pcgaNasCaptureDraft();});
document.getElementById('cc-nas-cancel')?.addEventListener('click',pcgaReloadNasDraft);
document.getElementById('cc-nas-reload-saved')?.addEventListener('click',pcgaReloadNasDraft);
pcgaNasSync();
