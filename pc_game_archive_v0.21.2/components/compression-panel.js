(function () {
  const form=document.getElementById('compression-form'); if(!form)return;
  const $=id=>document.getElementById(id), fields=[...form.querySelectorAll('[data-compression]')];
  const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const size=n=>(Number(n||0)/1024**3).toFixed(1)+' GiB';
  const draftKey='pcga-settings-compression-0.21.1';
  let draft=null,snapshot=null,planId='',offset=0,jobLimit=20,lastPlan=null,busy=false,polling=false,starting=false;
  let previewValues='',pendingText='Saving…',previewRequest=0;
  const names={waiting_nas:'Waiting for NAS',queued:'Queued',checking:'Checking source',backing_up:'Backing up raw original',encoding:'Compressing video',verifying:'Verifying copy',publishing:'Publishing',encoded:'Ready for review',published:'Published',skipped:'Skipped',cancelled:'Cancelled',interrupted:'Interrupted',error:'Failed'};
  async function api(operation,payload={}) {
    const response=await fetch('/api/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'compression-'+operation,...payload}),cache:'no-store'});
    const result=await response.json();if(!response.ok||result.ok===false)throw Error(result.error||result.detail||'Compression request failed.');return result;
  }
  function error(message){$('compression-error').hidden=!message;$('compression-error').textContent=message||'';$('compression-reload-saved').hidden=!/changed elsewhere/i.test(message||'');}
  function readForm(){for(const field of fields)draft.set(field.dataset.compression,field.type==='checkbox'?field.checked:['min_gib','min_height','min_savings'].includes(field.dataset.compression)?Number(field.value):field.value);}
  function writeForm(){for(const field of fields){if(field.type==='checkbox')field.checked=!!draft.value[field.dataset.compression];else field.value=draft.value[field.dataset.compression];}}
  function sync(){
    if(!draft)return;
    $('compression-save').disabled=busy||!draft.dirty;$('compression-cancel').disabled=busy||!draft.dirty;
    $('compression-save-state').textContent=busy?pendingText:draft.dirty?'Unsaved changes':'Saved';
    $('compression-dirty-help').textContent=draft.dirty?'Unsaved edits stay in this browser until saved or cancelled.':'Changes apply after Save defaults.';
    for(const field of fields)field.disabled=busy;
    try{if(draft.dirty)localStorage.setItem(draftKey,JSON.stringify(draft.value));else localStorage.removeItem(draftKey);}catch{}
  }
  function invalidatePreview(){previewRequest++;planId='';lastPlan=null;$('compression-review').hidden=true;$('compression-estimate').hidden=true;$('compression-preview').disabled=false;$('compression-queue').disabled=true;$('compression-queue').textContent='Apply & start encoding';$('compression-preview-status').textContent='Filters changed. Preview & estimate again to enable Apply & start encoding.';}
  form.addEventListener('input',()=>{if(!draft)return;readForm();invalidatePreview();sync();});
  form.addEventListener('change',()=>{if(!draft)return;readForm();invalidatePreview();sync();});
  form.onsubmit=async event=>{
    event.preventDefault();if(!draft||busy||!form.reportValidity())return;readForm();busy=true;error('');sync();
    try{const result=await api('save',{settings:draft.value,revision:draft.revision});draft.accept(result.settings,result.revision);$('compression-save-state').textContent='Saved';}
    catch(e){error(e.message);}
    finally{busy=false;sync();}
  };
  async function reloadSaved(){
    if(!snapshot||busy)return;busy=true;pendingText='Loading saved settings…';sync();
    try{snapshot=await api('state');draft.cancel(snapshot.settings,snapshot.revision);writeForm();invalidatePreview();error('');}
    catch(e){error(e.message);}
    finally{busy=false;pendingText='Saving…';sync();}
  }
  $('compression-cancel').onclick=reloadSaved;$('compression-reload-saved').onclick=reloadSaved;
  $('compression-preview').onclick=async()=>{
    if(!draft||!form.reportValidity())return;readForm();error('');$('compression-preview').disabled=true;
    const request=++previewRequest,requestedSettings=structuredClone(draft.value),requestedValues=JSON.stringify(requestedSettings);
    planId='';lastPlan=null;$('compression-review').hidden=true;$('compression-estimate').hidden=true;$('compression-queue').disabled=true;
    $('compression-preview-status').textContent='Queueing library analysis…';
    try{const result=await api('preview',{settings:requestedSettings});if(request!==previewRequest||requestedValues!==JSON.stringify(draft.value))return;planId=result.plan_id;previewValues=requestedValues;offset=0;await poll();}
    catch(e){if(request===previewRequest)error(e.message);}
    finally{if(request===previewRequest)$('compression-preview').disabled=false;}
  };
  $('compression-queue').onclick=async()=>{
    if(starting||!lastPlan||lastPlan.state!=='ready'||!lastPlan.count)return;
    if(JSON.stringify(draft.value)!==previewValues){invalidatePreview();return;}
    starting=true;$('compression-queue').disabled=true;$('compression-queue').textContent='Starting…';error('');
    try{const result=await api('queue',{plan_id:planId,confirm:true});$('compression-preview-status').textContent=result.queued+' files queued for encoding. Progress is shown below; work continues after settings closes.';lastPlan=null;planId='';$('compression-review').hidden=true;$('compression-queue').textContent='Apply & start encoding';await poll();}
    catch(e){error(e.message);$('compression-queue').disabled=!(lastPlan?.state==='ready'&&lastPlan.count&&JSON.stringify(draft.value)===previewValues);$('compression-queue').textContent='Apply & start encoding';}
    finally{starting=false;}
  };
  $('compression-prev').onclick=()=>{offset=Math.max(0,offset-50);poll();};
  $('compression-next').onclick=()=>{offset+=50;poll();};
  $('compression-more-jobs').onclick=()=>{jobLimit+=20;if(snapshot)renderJobs(snapshot);};
  $('compression-jobs').onclick=async event=>{
    const button=event.target.closest('[data-compression-job]');if(!button)return;button.disabled=true;
    try{await api(button.dataset.operation,{id:button.dataset.compressionJob});error('');await poll();}
    catch(e){error(e.message);button.disabled=false;}
  };
  function renderPlan(plan){
    if(!plan)return;lastPlan=plan;
    if(plan.state==='queued'||plan.state==='analysing'){$('compression-preview-status').textContent=(plan.state==='queued'?'Analysis queued; the current conversion finishes first.':'Analysing matching files… '+(plan.examined||0)+' checked.');return;}
    if(plan.state==='error'){$('compression-queue').disabled=true;$('compression-preview-status').textContent='Analysis failed: '+plan.detail;return;}
    if(plan.state!=='ready')return;
    $('compression-review').hidden=false;
    $('compression-estimate').hidden=false;
    $('compression-preview-status').textContent=plan.count+' matching files · '+plan.skipped+' skipped or already converted.';
    const output=Math.max(0,plan.source_bytes-plan.estimated_saved);
    $('compression-estimate').textContent='Rough estimate: '+size(plan.source_bytes)+' original video → '+size(output)+' optimized copies ('+size(plan.estimated_saved)+' smaller). Actual savings vary; this is a codec-based estimate, not a trial encode. Keeping originals adds about '+size(output)+' to local storage. '+(plan.settings.backup_raw?'NAS also stores '+size(plan.source_bytes)+' of raw backups. ':'')+(plan.settings.publish?'Verified copies will be published; exact local masters retained.':'Copies will be staged for review.');
    $('compression-preview-files').innerHTML=(plan.rows||[]).map(row=>'<div class="compression-file"><strong>'+escape(row.source)+'</strong><small>'+size(row.bytes)+' · '+escape(row.codec)+' · '+Number(row.height||0)+'p · about '+size(row.estimated_saved)+' smaller</small></div>').join('')||'<p>No eligible files match. Try broader filters. HDR, unfinished files and unsupported formats are skipped.</p>';
    $('compression-page').textContent=plan.count?`${offset+1}–${Math.min(offset+50,plan.count)} of ${plan.count}`:'0 files';
    $('compression-prev').disabled=offset===0;$('compression-next').disabled=offset+50>=plan.count;
    $('compression-queue').disabled=starting||!plan.count;$('compression-queue').textContent=starting?'Starting…':'Apply & start encoding ('+plan.count+' files)';
  }
  function jobMarkup(job,compact=false){
    const percent=Math.max(0,Math.min(100,Number(job.percent)||0));
    const progress=['backing_up','encoding'].includes(job.state)?`<progress max="100" value="${percent}" aria-label="${escape(job.source)} — ${escape(names[job.state])}"></progress><small>${percent.toFixed(1)}%</small>`:'';
    const waiting=['queued','waiting_nas','error','interrupted'].includes(job.state),retry=['error','interrupted'].includes(job.state);
    return `<article class="compression-job"><strong>${escape(job.source)}</strong><span>${escape(names[job.state]||job.state)} · ${escape(job.settings.codec.toUpperCase())}${job.origin==='ingest'?' · Auto ingest':''}</span>${progress}<small class="settings-note">${escape(job.detail||'')}</small>${!compact&&waiting?`<div class="control-actions">${retry?`<button type="button" class="control-button tv-focus" data-compression-job="${job.id}" data-operation="retry">Retry</button>`:''}<button type="button" class="control-button tv-focus" data-compression-job="${job.id}" data-operation="cancel">Cancel waiting job</button></div>`:''}</article>`;
  }
  function renderJobs(data){
    const focus=document.activeElement?.closest?.('[data-compression-job]');
    const focusId=focus?.dataset.compressionJob,focusOperation=focus?.dataset.operation;
    $('compression-jobs').innerHTML=(data.jobs||[]).slice(0,jobLimit).map(job=>jobMarkup(job)).join('')||'<p>No compression jobs yet.</p>';
    if(focusId){const restored=[...$('compression-jobs').querySelectorAll('[data-compression-job]')].find(b=>b.dataset.compressionJob===focusId&&b.dataset.operation===focusOperation);restored?.focus();}
    $('compression-more-jobs').hidden=(data.jobs||[]).length<=jobLimit;
    const live=(data.jobs||[]).filter(job=>['checking','backing_up','encoding','verifying','publishing','waiting_nas','queued','error','interrupted'].includes(job.state));
    const main=$('compression-activity');
    if(main){main.hidden=!live.length;main.innerHTML=live.length?'<div class="compression-activity-heading"><strong>Ingest · Compression</strong><button type="button" class="control-button tv-focus" id="compression-open-settings">View queue</button></div>'+live.slice(0,3).map(job=>jobMarkup(job,true)).join(''):'';
      const open=$('compression-open-settings');if(open)open.onclick=()=>{if(typeof openSettings==='function')openSettings('ingest');setTimeout(()=>$('cc-compression').scrollIntoView({behavior:'smooth',block:'start'}),100);};}
  }
  async function poll(){
    if(polling||document.hidden)return;polling=true;
    try{
      const data=await api('state',{plan_id:planId,offset});snapshot=data;
      if(!draft){draft=new PcgaSettingsDraft(data.settings,data.revision);try{const stored=JSON.parse(localStorage.getItem(draftKey)||'null');if(stored&&typeof stored==='object')for(const key of Object.keys(data.settings))if(key in stored)draft.set(key,stored[key]);}catch{}writeForm();}
      else if(!busy&&!draft.dirty){draft.refresh(data.settings,data.revision);writeForm();}
      $('compression-nas').textContent=(data.nas.available?'NAS ready. ':'NAS unavailable. ')+data.nas.detail+(data.settings.backup_raw&&!data.nas.available?' Backup-enabled jobs will wait.':'');
      $('compression-worker').textContent=data.worker.stale?'Worker has not reported recently. Jobs and saved settings are retained; check the service.':'Background worker is available. Closing settings will not stop jobs.';
      if(planId&&data.plan?.id===planId&&JSON.stringify(draft.value)===previewValues)renderPlan(data.plan);
      renderJobs(data);sync();
    }catch(e){$('compression-worker').textContent='Status unavailable: '+e.message+'. Retrying automatically; your edits are preserved.';if(!draft)error(e.message);}
    finally{polling=false;}
  }
  poll();setInterval(poll,5000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});
})();
