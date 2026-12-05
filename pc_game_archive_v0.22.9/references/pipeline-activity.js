(function(){
  const box=document.getElementById('rip-modal');if(!box)return;
  const baseRender=renderRips,baseKind=ripKind,sources=new Map();
  sources.set('optical',typeof latestStatus!=='undefined'?latestStatus?.process?.active_ingests||[]:[]);
  sources.set('compression',[]);sources.set('storage',[]);
  const action=box.querySelector('.pipeline-actions'),queueButton=document.getElementById('pipeline-compression-queue');
  let waitingCount=0;
  ripKind=function(task){return task.activity_label||baseKind(task)};
  function draw(){
    const tasks=[...sources.values()].flat().filter(task=>task?.live);
    const count=document.getElementById('pipeline-count');
    count.hidden=tasks.length<2;count.textContent=tasks.length+' pipeline jobs';
    const showQueue=(sources.get('compression')||[]).length>0;
    if(!showQueue&&action.contains(document.activeElement))document.querySelector('.settings-open')?.focus({preventScroll:true});
    action.hidden=!showQueue;
    queueButton.textContent=waitingCount?'View queue ('+waitingCount+')':'View queue';
    queueButton.setAttribute('aria-label','View compression queue'+(waitingCount?'; '+waitingCount+' files waiting':''));
    baseRender(tasks);
  }
  window.pcgaPipelineActivity={set(source,tasks){if(!sources.has(source))return;sources.set(source,Array.isArray(tasks)?tasks:[]);draw()}};
  renderRips=function(tasks){window.pcgaPipelineActivity.set('optical',tasks)};
  queueButton.addEventListener('click',()=>{
    openSettings('ingest');
    setTimeout(()=>document.getElementById('cc-compression')?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'}),100);
  });
  const running=new Set(['checking','probing','preparing','backing_up','encoding','verifying','publishing']);
  const waiting=new Set(['queued','waiting_nas','waiting_resources']);
  const terminal=new Set(['published','encoded','error','interrupted']);
  const prior=new Map();let initialized=false,lastSuccess=0;
  const duration=value=>{const seconds=Math.max(0,Math.round(Number(value)||0));return seconds>=3600?Math.floor(seconds/3600)+'h '+Math.floor(seconds%3600/60)+'m':seconds>=60?Math.floor(seconds/60)+'m '+seconds%60+'s':seconds+'s'};
  const filename=value=>String(value||'Video').split('/').filter(Boolean).pop()||'Video';
  function accept(data){
    const jobs=Array.isArray(data.jobs)?data.jobs:[],pool=data.pool||data.worker?.pool||{};
    const stale=!!data.worker?.stale,active=jobs.filter(job=>running.has(job.state));
    const queued=jobs.filter(job=>waiting.has(job.state));waitingCount=queued.length;
    const tasks=active.sort((a,b)=>(a.worker_slot||99)-(b.worker_slot||99)).map(job=>{
      const phase=data.activityPhases?.[job.phase]||data.activityNames?.[job.state]||'Processing';
      const measured=!stale&&job.percent!==null&&job.percent!==undefined&&Number.isFinite(Number(job.percent));
      const eta=measured&&job.eta_seconds!==null&&job.eta_seconds!==undefined&&Number.isFinite(Number(job.eta_seconds))?' · ETA '+duration(job.eta_seconds):'';
      return {live:true,job_id:job.id,activity_label:String(job.settings?.codec||'Video').toUpperCase()+' compression',
        title:filename(job.source),operation:stale?'Worker status unavailable · reconnecting':phase+eta,
        drive:job.worker_slot?'Worker '+Number(job.worker_slot):'Compression',
        percent:measured?Number(job.percent):null,
        elapsed:job.elapsed_seconds?duration(job.elapsed_seconds):''};
    });
    if(!tasks.length&&queued.length){
      const waitingNas=queued.every(job=>job.state==='waiting_nas');
      tasks.push({live:true,activity_label:'Compression queue',title:queued.length+' file'+(queued.length===1?'':'s')+' waiting',
        operation:stale?'Worker status unavailable · reconnecting':pool.paused?'Queue paused':waitingNas?'Waiting for NAS':'Waiting for resources or a worker',percent:null,drive:'Queued'});
    }
    const notices=[];
    for(const job of jobs){
      if(initialized&&prior.has(job.id)&&prior.get(job.id)!==job.state&&terminal.has(job.state))notices.push(job);
      prior.set(job.id,job.state);
    }
    for(const id of prior.keys())if(!jobs.some(job=>job.id===id))prior.delete(id);
    if(notices.length){
      const problem=notices.some(job=>job.state==='error'||job.state==='interrupted');
      const title=notices.length>1?'Compression: '+notices.length+' updates':problem?'Compression needs attention':notices[0].state==='encoded'?'Compression ready for review':'Compression complete';
      const body=notices.slice(0,3).map(job=>filename(job.source)+': '+(job.detail||data.activityNames?.[job.state]||job.state)).join('\n');
      showStatus(title,body,problem?'warn':'good',problem?15000:8000);
    }
    initialized=true;lastSuccess=Date.now();window.pcgaPipelineActivity.set('compression',tasks);
  }
  document.addEventListener('pcga:compression-state',event=>accept(event.detail||{}));
  document.addEventListener('pcga:compression-unavailable',()=>{
    if(!lastSuccess||Date.now()-lastSuccess<15000)return;
    sources.set('compression',(sources.get('compression')||[]).map(task=>({...task,percent:null,operation:'Progress unavailable · reconnecting'})));draw();
  });
  if(window.pcgaCompressionActivitySnapshot)accept(window.pcgaCompressionActivitySnapshot);
  else draw();
})();
