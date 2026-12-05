(function(){
  let storageTasks=[],opticalTasks=[],busy=false,everLoaded=false,lastSuccess=0;
  const seen=new Set(),activeStates=new Set(['waiting','running']);
  const labels={'nas-sync':'NAS backup','nas-offload':'Intelligent offload','nas-archive':'NAS archive','original-offload':'Original backup / offload','original-restore':'Original restore'};
  const phases={waiting:'Waiting for storage lock',scanning:'Scanning files',copying:'Copying to NAS',verifying:'Verifying checksum',reclaiming:'Reclaiming local space'};
  const originalRender=renderRips,originalKind=ripKind;
  ripKind=function(task){return task.storage_kind?labels[task.storage_kind]||'NAS transfer':originalKind(task)};
  renderRips=function(tasks){opticalTasks=tasks||[];originalRender([...opticalTasks,...storageTasks])};
  function draw(){originalRender([...opticalTasks,...storageTasks])}
  function accept(data){
    const jobs=Array.isArray(data.jobs)?data.jobs:[];
    const active=jobs.filter(job=>activeStates.has(job.state));
    storageTasks=active.map(job=>({live:true,storage_kind:job.kind,job_id:job.id,
      title:job.current_file?.split('/').filter(Boolean).pop()||labels[job.kind]||'NAS transfer',
      operation:(job.stalled?'Waiting for storage response':phases[job.phase]||job.detail||'Working')+(job.legacy?' · detailed progress available on next job':''),
      drive:'NAS',percent:typeof job.percent==='number'?job.percent:null,
      elapsed:job.bytes_done?humanBytes(job.bytes_done)+' transferred / checked':''}));
    const status=document.getElementById('cc-nas-job-status');
    if(status){const latest=jobs[0];status.textContent=active.length?active.map(job=>(labels[job.kind]||'NAS transfer')+': '+(job.current_file?.split('/').pop()||phases[job.phase]||'Running')+(typeof job.percent==='number'?' · '+Math.round(job.percent)+'%':'')).join(' · '):latest?(labels[latest.kind]||'NAS transfer')+': '+latest.detail:'No backup or offload jobs running.';}
    for(const job of jobs){
      if(activeStates.has(job.state))continue;
      const key=job.id+':'+job.state;
      if(!seen.has(key)){
        seen.add(key);
        if(everLoaded||Date.now()/1000-(job.finished_at||0)<30){
          const ok=job.state==='complete';
          showStatus((labels[job.kind]||'NAS transfer')+(ok?' complete':' needs attention'),job.detail||(ok?'Completed':'Check NAS job logs'),ok?'good':'warn',ok?8000:15000);
        }
      }
    }
    everLoaded=true;lastSuccess=Date.now();draw();
  }
  async function poll(){
    if(busy||document.hidden)return;busy=true;
    try{
      const response=await fetch('/api/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'storage-activity'}),cache:'no-store',signal:AbortSignal.timeout(12000)});
      const data=await response.json();if(!response.ok||data.ok===false)throw Error(data.detail||data.error||'Unavailable');accept(data);
    }catch(error){
      const note=document.getElementById('cc-nas-job-status');
      if(note)note.textContent='Backup/offload status unavailable. Retrying…';
      if(lastSuccess&&Date.now()-lastSuccess>15000){storageTasks=storageTasks.map(task=>({...task,percent:null,operation:'Progress unavailable · reconnecting'}));draw();}
    }finally{busy=false;}
  }
  window.pcgaStorageActivityRefresh=poll;
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()});
  poll();setInterval(poll,3000);
})();
